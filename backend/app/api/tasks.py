import asyncio
import shutil
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm import LLMRequired
from app.agent.runner import TaskRunner
from app.agent.sites import ADAPTERS, base_url_for
from app.config import get_settings
from app.db import get_session
from app.models import TERMINAL_STATUSES, Address, ShoppingTask, TaskEvent, TaskStatus
from app.schemas import SiteOut, TaskCreate, TaskDetail, TaskOut

router = APIRouter()


def get_runner(request: Request) -> TaskRunner:
    return request.app.state.runner


async def _load(session: AsyncSession, task_id: uuid.UUID) -> ShoppingTask:
    task = await session.get(ShoppingTask, task_id)
    if not task:
        raise HTTPException(404, "Task not found")
    return task


def _out(task: ShoppingTask, model: type[TaskOut] = TaskOut) -> TaskOut:
    data = model.model_validate(task)
    data.has_screenshot = bool(task.screenshot_path and Path(task.screenshot_path).exists())
    data.has_image = bool(task.image_path and Path(task.image_path).exists())
    data.can_cancel_order = (
        task.kind == "buy"
        and task.status == TaskStatus.completed
        and task.order_cancelled_at is None
        and task.site in ADAPTERS
        and ADAPTERS[task.site].supports_cancel
    )
    return data


@router.get("/sites", response_model=list[SiteOut])
async def list_sites() -> list[SiteOut]:
    s = get_settings()
    return [SiteOut(key=k, name=a.name, base_url=base_url_for(k, s)) for k, a in ADAPTERS.items()]


async def _address_snapshot(session: AsyncSession, address_id: uuid.UUID | None) -> dict | None:
    if address_id:
        addr = await session.get(Address, address_id)
        if not addr:
            raise HTTPException(422, "Address not found")
        return addr.snapshot()
    addr = await session.scalar(
        select(Address).order_by(Address.is_default.desc(), Address.created_at).limit(1)
    )
    return addr.snapshot() if addr else None


def _check_site(site: str) -> str:
    site = site.strip().lower()
    if site not in ADAPTERS:
        raise HTTPException(422, f"Unknown site '{site}'. Use one of: {', '.join(ADAPTERS)}")
    return site


async def _queue_message(
    session: AsyncSession, runner: TaskRunner, task_id: uuid.UUID | None = None
) -> str:
    """Say what a task waits for: tasks share one browser and run one at a time."""
    pos = runner.queue_position(task_id) if task_id else None
    ahead = pos - 1 if pos else runner.q.qsize()
    if runner.current is None and not ahead:
        return "Waiting for the browser."
    msg = f"Waiting for the browser: {ahead + (runner.current is not None)} task(s) ahead."
    current = await session.get(ShoppingTask, runner.current) if runner.current else None
    if current is not None:
        msg += f' Now running: "{current.query[:60]}" on {current.site} ({current.status}).'
        if current.status in (TaskStatus.needs_user, TaskStatus.awaiting_approval):
            msg += " It needs you first: finish, reject or cancel it."
    return msg


_WAITING_LABEL = {
    TaskStatus.awaiting_approval: "it's waiting for your approval",
    TaskStatus.needs_user: "it's waiting for you in the browser window",
    TaskStatus.placing_order: "it's placing the order right now",
}


async def busy_message(session: AsyncSession, runner: TaskRunner) -> str | None:
    """One order at a time, no queue: say what's in progress, or None when free."""
    waiting = [t for t in list(runner.q.queue) if t is not None]
    task_id = runner.current or (waiting[0] if waiting else None)
    if task_id is None:
        return None
    task = await session.get(ShoppingTask, task_id)
    if task is None or task.status in TERMINAL_STATUSES:
        return None
    how = _WAITING_LABEL.get(task.status, "it's still in progress")
    return (
        f'I\'m still working on "{task.query[:80]}" on {task.site}, and {how}. '
        "Approve, reject or cancel it first, then ask again."
    )


async def ensure_free(session: AsyncSession, runner: TaskRunner) -> None:
    if msg := await busy_message(session, runner):
        raise HTTPException(409, msg)


async def _start(session: AsyncSession, runner: TaskRunner, task: ShoppingTask) -> TaskOut:
    await ensure_free(session, runner)
    task.status = TaskStatus.queued
    task.status_message = await _queue_message(session, runner)
    session.add(task)
    await session.commit()
    await session.refresh(task)
    runner.submit(task.id)
    return _out(task)


async def _read_upload(file: UploadFile, kinds: tuple[str, ...]) -> bytes:
    limit = get_settings().max_upload_size_bytes
    if not (file.content_type or "").startswith(kinds):
        what = "an image" if kinds == ("image/",) else "an audio recording"
        raise HTTPException(415, f"Expected {what}, got {file.content_type or 'unknown type'}")
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {limit // (1024 * 1024)} MB")
    if not data:
        raise HTTPException(422, "Empty file")
    return data


@router.post("/tasks", response_model=TaskOut, status_code=201)
async def create_task(
    body: TaskCreate,
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> TaskOut:
    task = ShoppingTask(
        query=body.query.strip(),
        site=_check_site(body.site),
        quantity=body.quantity,
        max_price=body.max_price,
        notes=(body.notes or "").strip() or None,
        shipping_address=await _address_snapshot(session, body.address_id),
    )
    return await _start(session, runner, task)


@router.post("/tasks/voice", response_model=TaskOut, status_code=201)
async def create_task_from_voice(
    audio: UploadFile = File(...),
    site: str = Form("daraz"),
    quantity: int | None = Form(None, ge=1, le=20),
    max_price: Decimal | None = Form(None, gt=0),
    address_id: uuid.UUID | None = Form(None),
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> TaskOut:
    """Speak the request ("two black USB-C cables under 500 taka")."""
    await ensure_free(session, runner)
    data = await _read_upload(audio, ("audio/", "video/webm"))
    brain = runner.brain
    try:
        transcript = await asyncio.to_thread(brain.transcribe, data, audio.filename or "voice.webm")
        if not transcript:
            raise HTTPException(422, "Couldn't hear anything in the recording.")
        parsed = await asyncio.to_thread(brain.parse_spoken_request, transcript, list(ADAPTERS))
    except LLMRequired as e:
        raise HTTPException(400, str(e)) from e
    query = (parsed.get("query") or "").strip()
    if len(query) < 2:
        raise HTTPException(422, f'That doesn\'t sound like a product to buy: "{transcript}"')
    spoken_site = parsed.get("site")
    spoken_qty = parsed.get("quantity")
    spoken_max = parsed.get("max_price")
    task = ShoppingTask(
        query=query[:500],
        site=_check_site(spoken_site if spoken_site in ADAPTERS else site),
        quantity=quantity
        or (spoken_qty if isinstance(spoken_qty, int) and 0 < spoken_qty <= 20 else 1),
        max_price=max_price
        or (
            Decimal(str(spoken_max))
            if isinstance(spoken_max, int | float) and spoken_max > 0
            else None
        ),
        notes=(parsed.get("notes") or None),
        input_type="voice",
        transcript=transcript,
        shipping_address=await _address_snapshot(session, address_id),
    )
    return await _start(session, runner, task)


_IMAGE_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "image/gif": ".gif"}


@router.post("/tasks/image", response_model=TaskOut, status_code=201)
async def create_task_from_image(
    image: UploadFile = File(...),
    site: str = Form("daraz"),
    notes: str | None = Form(None, max_length=1000),
    quantity: int = Form(1, ge=1, le=20),
    max_price: Decimal | None = Form(None, gt=0),
    address_id: uuid.UUID | None = Form(None),
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> TaskOut:
    """Upload a photo; the agent finds the same or the most similar product."""
    await ensure_free(session, runner)
    data = await _read_upload(image, ("image/",))
    ext = _IMAGE_EXT.get(image.content_type or "")
    if not ext:
        raise HTTPException(415, "Use a JPEG, PNG, WebP or GIF image.")
    site = _check_site(site)
    folder = get_settings().uploads_dir
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4()}{ext}"
    path.write_bytes(data)
    try:
        info = await asyncio.to_thread(runner.brain.describe_image, path, notes)
    except LLMRequired as e:
        path.unlink(missing_ok=True)
        raise HTTPException(400, str(e)) from e
    query = (info.get("query") or "").strip()
    if info.get("is_product") is False or len(query) < 2:
        path.unlink(missing_ok=True)
        raise HTTPException(422, "I couldn't spot a product in that photo. Try a clearer one.")
    merged_notes = "; ".join(x for x in [(notes or "").strip(), info.get("notes") or ""] if x)
    task = ShoppingTask(
        query=query[:500],
        site=site,
        quantity=quantity,
        max_price=max_price,
        notes=merged_notes[:1000] or None,
        input_type="image",
        image_path=str(path),
        image_description=info.get("description"),
        shipping_address=await _address_snapshot(session, address_id),
    )
    return await _start(session, runner, task)


async def _live(
    session: AsyncSession, runner: TaskRunner, task: ShoppingTask, out: TaskOut
) -> TaskOut:
    """Queued tasks: describe what they wait for now, not when they were queued."""
    if task.status == TaskStatus.queued and runner.queue_position(task.id):
        out.status_message = await _queue_message(session, runner, task.id)
    return out


@router.get("/tasks", response_model=list[TaskOut])
async def list_tasks(
    limit: int = 50,
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> list[TaskOut]:
    rows = await session.execute(
        select(ShoppingTask).order_by(ShoppingTask.created_at.desc()).limit(min(limit, 200))
    )
    return [await _live(session, runner, t, _out(t)) for t in rows.scalars().all()]


@router.get("/tasks/{task_id}", response_model=TaskDetail)
async def get_task(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> TaskOut:
    task = await _load(session, task_id)
    return await _live(session, runner, task, _out(task, TaskDetail))


async def _control(task_id: uuid.UUID, session: AsyncSession, ok: bool, error: str) -> TaskOut:
    if not ok:
        raise HTTPException(409, error)
    session.expire_all()
    return _out(await _load(session, task_id))


@router.post("/tasks/{task_id}/approve", response_model=TaskOut)
async def approve(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> TaskOut:
    await _load(session, task_id)
    return await _control(
        task_id, session, runner.decide(task_id, True), "Task is not waiting for approval."
    )


@router.post("/tasks/{task_id}/reject", response_model=TaskOut)
async def reject(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> TaskOut:
    await _load(session, task_id)
    return await _control(
        task_id, session, runner.decide(task_id, False), "Task is not waiting for approval."
    )


@router.post("/tasks/{task_id}/resume", response_model=TaskOut)
async def resume(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> TaskOut:
    await _load(session, task_id)
    return await _control(task_id, session, runner.resume(task_id), "Task is not waiting for you.")


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
async def cancel(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> TaskOut:
    task = await _load(session, task_id)
    if task.status in TERMINAL_STATUSES:
        raise HTTPException(409, "Task already finished.")
    if task.status == TaskStatus.placing_order:
        raise HTTPException(409, "The order is being placed right now; it can't be cancelled.")
    return await _control(task_id, session, runner.cancel(task_id), "Task is not running.")


@router.get("/tasks/{task_id}/screenshot")
async def screenshot(task_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    task = await _load(session, task_id)
    if not task.screenshot_path or not Path(task.screenshot_path).exists():
        raise HTTPException(404, "No screenshot yet")
    return FileResponse(task.screenshot_path, headers={"Cache-Control": "no-store"})


@router.get("/tasks/{task_id}/image")
async def task_image(task_id: uuid.UUID, session: AsyncSession = Depends(get_session)):
    task = await _load(session, task_id)
    if not task.image_path or not Path(task.image_path).exists():
        raise HTTPException(404, "No image for this task")
    return FileResponse(task.image_path)


@router.delete("/tasks/history")
async def delete_history(session: AsyncSession = Depends(get_session)) -> dict:
    """Delete finished tasks (ordered, rejected, cancelled, failed) and their screenshots from
    the app. Only the app's records: nothing changes on the stores. Running tasks are kept."""
    rows = (
        (
            await session.execute(
                select(ShoppingTask).where(ShoppingTask.status.in_(TERMINAL_STATUSES))
            )
        )
        .scalars()
        .all()
    )
    shots = get_settings().screenshots_dir.resolve()
    for task in rows:
        folder = (shots / str(task.id)).resolve()
        if folder.parent == shots and folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
        await session.delete(task)  # its activity log goes with it
    await session.commit()
    return {"deleted": len(rows)}


# ------------------------------------------------------------------ cancelling a placed order
@router.post("/tasks/{task_id}/mark-cancelled", response_model=TaskOut)
async def mark_cancelled(
    task_id: uuid.UUID, session: AsyncSession = Depends(get_session)
) -> TaskOut:
    """The order was cancelled outside the agent (by you on the store, or the agent's cancel
    task couldn't see the confirmation): record it. Nothing changes on the store."""
    order = await _load(session, task_id)
    if order.kind != "buy" or order.status != TaskStatus.completed:
        raise HTTPException(409, "Only placed orders can be marked as cancelled.")
    if order.order_cancelled_at is None:
        order.order_cancelled_at = datetime.now(UTC)
        session.add(
            TaskEvent(task_id=order.id, level="info", message="You marked this order as cancelled.")
        )
        await session.commit()
    session.expire_all()
    return _out(await _load(session, task_id))


@router.post("/tasks/{task_id}/cancel-order", response_model=TaskOut, status_code=201)
async def cancel_order(
    task_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
    runner: TaskRunner = Depends(get_runner),
) -> TaskOut:
    """You set a placed order to Cancel in the order history: the agent cancels it on the
    store, as a task of its own."""
    order = await _load(session, task_id)
    if order.kind != "buy" or order.status != TaskStatus.completed:
        raise HTTPException(409, "Only orders the agent placed can be cancelled.")
    if order.order_cancelled_at:
        raise HTTPException(409, "This order is already cancelled.")
    if order.site not in ADAPTERS or not ADAPTERS[order.site].supports_cancel:
        raise HTTPException(409, f"Cancelling orders on {order.site} isn't supported.")
    running = await session.scalar(
        select(ShoppingTask.id).where(
            ShoppingTask.kind == "cancel",
            ShoppingTask.order_task_id == order.id,
            ShoppingTask.status.not_in(TERMINAL_STATUSES),
        )
    )
    if running:
        raise HTTPException(409, "The agent is already cancelling this order.")
    task = ShoppingTask(
        kind="cancel",
        order_task_id=order.id,
        query=f"Cancel order: {order.query}"[:500],
        site=order.site,
        quantity=order.quantity,
        input_type=order.input_type,
        selected_product=order.selected_product,
        checkout_summary=order.checkout_summary,
        order_number=order.order_number,
        shipping_address=order.shipping_address,
    )
    return await _start(session, runner, task)
