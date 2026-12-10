"""Chat with the shopping assistant (text, voice or photo), then start a task from it."""

import asyncio
import uuid
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.chat import GREETING, ChatBrain, _last, is_yes
from app.agent.llm import LLMRequired
from app.agent.runner import TaskRunner
from app.agent.sites import ADAPTERS, DEFAULT_SITE
from app.api.tasks import (
    _IMAGE_EXT,
    _address_snapshot,
    _check_site,
    _read_upload,
    _start,
    busy_message,
    get_runner,
)
from app.config import get_settings
from app.db import get_session
from app.models import TERMINAL_STATUSES, ChatSession, ShoppingTask

router = APIRouter()


class ChatCreate(BaseModel):
    site: str = "daraz"
    address_id: uuid.UUID | None = None


class ChatOut(BaseModel):
    id: uuid.UUID
    messages: list[dict]
    draft: dict
    site: str
    address_id: uuid.UUID | None
    task_id: uuid.UUID | None


class SpeechIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _out(chat: ChatSession) -> ChatOut:
    return ChatOut(
        id=chat.id,
        messages=chat.messages or [],
        draft=chat.draft or {},
        site=chat.site,
        address_id=chat.address_id,
        task_id=chat.task_id,
    )


async def _load(session: AsyncSession, chat_id: uuid.UUID) -> ChatSession:
    chat = await session.get(ChatSession, chat_id)
    if not chat:
        raise HTTPException(404, "Chat not found")
    if chat.site not in ADAPTERS:  # a chat from a store that was removed: shop on Daraz now
        chat.site = DEFAULT_SITE
        chat.draft = {**(chat.draft or {}), "site": DEFAULT_SITE}
    return chat


def _assistant(text: str, **extra) -> dict:
    return {"role": "assistant", "text": text, "at": _now(), **extra}


@router.post("/chats", response_model=ChatOut, status_code=201)
async def create_chat(body: ChatCreate, session: AsyncSession = Depends(get_session)) -> ChatOut:
    site = _check_site(body.site)
    chat = ChatSession(
        site=site,
        address_id=body.address_id,
        draft={"site": site, "quantity": 1},
        messages=[_assistant(GREETING, action="ask", quick_replies=[])],
    )
    session.add(chat)
    await session.commit()
    return _out(chat)


@router.get("/chats/{chat_id}", response_model=ChatOut)
async def get_chat(chat_id: uuid.UUID, session: AsyncSession = Depends(get_session)) -> ChatOut:
    return _out(await _load(session, chat_id))


async def _start_task(session: AsyncSession, runner: TaskRunner, chat: ChatSession) -> uuid.UUID:
    d = chat.draft or {}
    query = (d.get("query") or "").strip()
    if len(query) < 2:
        raise HTTPException(422, "I don't know what to buy yet.")
    said = [m["text"] for m in chat.messages if m.get("role") == "user" and m.get("text")]
    task = ShoppingTask(
        query=query[:500],
        site=_check_site(d.get("site") or chat.site),
        quantity=int(d.get("quantity") or 1),
        max_price=Decimal(str(d["max_price"])) if d.get("max_price") else None,
        notes=d.get("notes") or None,
        input_type="chat",
        transcript=" · ".join(said)[-4000:] or None,
        image_path=chat.image_path,
        image_description=chat.image_description,
        shipping_address=await _address_snapshot(session, chat.address_id),
    )
    out = await _start(session, runner, task)
    return out.id


@router.post("/chats/{chat_id}/messages", response_model=ChatOut)
async def send_message(
    chat_id: uuid.UUID,
    text: str | None = Form(None, max_length=2000),
    audio: UploadFile | None = File(None),
    image: UploadFile | None = File(None),
    site: str | None = Form(None),
    address_id: uuid.UUID | None = Form(None),
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> ChatOut:
    """Send text, a voice recording and/or a photo. Returns the chat with the assistant's reply."""
    chat = await _load(session, chat_id)
    brain = runner.brain
    if site:
        chat.site = _check_site(site)
        chat.draft = {**(chat.draft or {}), "site": chat.site}
    if address_id:
        chat.address_id = address_id

    msg: dict = {"role": "user", "text": (text or "").strip(), "via": "text", "at": _now()}
    try:
        if audio is not None:
            data = await _read_upload(audio, ("audio/", "video/webm"))
            heard = await asyncio.to_thread(brain.transcribe, data, audio.filename or "voice.webm")
            if not heard:
                raise HTTPException(422, "I couldn't hear anything. Try again a bit closer?")
            msg["text"] = f"{msg['text']} {heard}".strip()
            msg["via"] = "voice"
        if image is not None:
            data = await _read_upload(image, ("image/",))
            ext = _IMAGE_EXT.get(image.content_type or "")
            if not ext:
                raise HTTPException(415, "Use a JPEG, PNG, WebP or GIF image.")
            folder = get_settings().uploads_dir
            folder.mkdir(parents=True, exist_ok=True)
            name = f"{uuid.uuid4()}{ext}"
            path = folder / name
            path.write_bytes(data)
            info = await asyncio.to_thread(brain.describe_image, path, msg["text"] or None)
            if info.get("is_product") is False:
                path.unlink(missing_ok=True)
                raise HTTPException(
                    422, "I couldn't spot a product in that photo. Try a clearer one."
                )
            desc = "; ".join(
                x
                for x in [
                    info.get("description"),
                    f"search words: {info.get('query')}" if info.get("query") else None,
                    f"details: {info.get('notes')}" if info.get("notes") else None,
                ]
                if x
            )
            msg["image"] = name
            msg["image_description"] = desc
            chat.image_path = str(path)
            chat.image_description = info.get("description")
    except LLMRequired as e:
        raise HTTPException(400, str(e)) from e
    if not msg["text"] and "image" not in msg:
        raise HTTPException(422, "Say, type or show me something.")

    messages = [*(chat.messages or []), msg]
    active = await session.get(ShoppingTask, chat.task_id) if chat.task_id else None
    if active is not None and active.status in TERMINAL_STATUSES:
        active = None
    task_status = (
        f'"{active.query}" on {active.site}: {active.status}. {active.status_message or ""}'
        if active
        else None
    )
    answer = await asyncio.to_thread(
        ChatBrain(brain).reply,
        messages,
        chat.draft or {},
        chat.image_description,
        list(ADAPTERS),
        chat.site,
        task_status,
    )
    chat.draft = answer["draft"]
    last_task = await session.get(ShoppingTask, chat.task_id) if chat.task_id else None
    same_order = (
        last_task is not None
        and (answer["draft"].get("query") or "").strip().lower() == last_task.query.strip().lower()
    )
    # "Yes" to our own "order it again?" question is the only way to repeat an order.
    asked_again = _last(chat.messages or [], "assistant").get("action") == "confirm"
    if answer["action"] == "start" and same_order and not (asked_again and is_yes(msg["text"])):
        # Never start the same order twice by accident (e.g. "what happened?").
        if active is not None:
            answer.update(
                action="ask",
                reply=f"I'm already on it. Right now: {active.status_message or active.status}",
                quick_replies=[],
            )
        else:
            answer.update(
                action="confirm",
                reply=f"I already did that order ({last_task.status}). Want me to order it again?",
                quick_replies=["Yes, start", "No"],
            )
    reply = _assistant(
        answer["reply"], action=answer["action"], quick_replies=answer["quick_replies"]
    )
    busy = await busy_message(session, runner) if answer["action"] == "start" else None
    if busy:
        # No queue: keep the order ready and start it when the user says so later.
        reply.update(
            text=f"{busy} When it's done, tap Start and I'll go.",
            action="confirm",
            quick_replies=["Yes, start"],
        )
    elif answer["action"] == "start":
        task_id = await _start_task(session, runner, chat)
        chat.task_id = task_id
        reply["task_id"] = str(task_id)
    chat.messages = [*messages, reply]  # new list so SQLAlchemy sees the JSONB change
    session.add(chat)
    await session.commit()
    return _out(chat)


@router.get("/chats/{chat_id}/images/{name}")
async def chat_image(chat_id: uuid.UUID, name: str, session: AsyncSession = Depends(get_session)):
    chat = await _load(session, chat_id)
    if not any(m.get("image") == name for m in chat.messages or []):
        raise HTTPException(404, "No such image")
    path = get_settings().uploads_dir / name
    if not path.exists():
        raise HTTPException(404, "Image is gone")
    return FileResponse(path)


@router.post("/speech")
async def speech(body: SpeechIn, runner: TaskRunner = Depends(get_runner)) -> Response:
    """Read a reply aloud (MP3). The frontend falls back to the browser's voice on error."""
    try:
        audio = await asyncio.to_thread(runner.brain.speak, body.text)
    except LLMRequired as e:
        raise HTTPException(400, str(e)) from e
    except Exception as e:
        raise HTTPException(502, "Text to speech failed") from e
    return Response(audio, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})
