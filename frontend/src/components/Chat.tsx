"use client";

import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  TERMINAL,
  type Address,
  type Chat as ChatT,
  type ChatDraft,
  type ChatMessage,
  type Site,
  type TaskDetail,
} from "@/lib/api";
import { speak, stopSpeaking } from "@/lib/speech";
import { usePoll } from "@/lib/usePoll";
import { useVoiceInput } from "@/lib/useVoiceInput";
import { downscale } from "./PhotoPicker";
import { StatusBadge } from "./StatusBadge";

const CHAT_KEY = "shopping-chat-id";
const VOICE_KEY = "shopping-chat-voice";

// Tap-to-ask ideas on a fresh chat.
const SUGGESTIONS = [
  { emoji: "🎧", text: "Wireless earbuds under ৳2,000" },
  { emoji: "👟", text: "Running shoes for men, size 42" },
  { emoji: "🍚", text: "A rice cooker for a family of 4" },
  { emoji: "📱", text: "A phone cover for Samsung Galaxy A15" },
];

type Pending = { text: string; image: string | null; via: "text" | "voice" };

export function Chat() {
  const [chat, setChat] = useState<ChatT | null>(null);
  const [sites, setSites] = useState<Site[]>([]);
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [site, setSite] = useState("daraz");
  const [addressId, setAddressId] = useState("");
  const [input, setInput] = useState("");
  const [photo, setPhoto] = useState<{ blob: Blob; url: string } | null>(null);
  const [pending, setPending] = useState<Pending | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [voiceReplies, setVoiceReplies] = useState(false);
  const [talkMode, setTalkMode] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const talkRef = useRef(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const bottom = useRef<HTMLDivElement>(null);

  // ------------------------------------------------------------------ load
  const newChat = useCallback(async (siteKey: string, addr: string) => {
    stopSpeaking();
    const c = await api.createChat(siteKey, addr || null);
    localStorage.setItem(CHAT_KEY, c.id);
    setChat(c);
    setError(null);
  }, []);

  useEffect(() => {
    setVoiceRepliesFromStorage(setVoiceReplies);
    api.sites().then(setSites).catch((e) => setError(`Backend not reachable: ${e.message}`));
    api
      .addresses()
      .then((list) => {
        setAddresses(list);
        setAddressId(list.find((a) => a.is_default)?.id ?? list[0]?.id ?? "");
      })
      .catch(() => {});
    const saved = localStorage.getItem(CHAT_KEY);
    (saved ? api.chat(saved) : Promise.reject(new Error("none")))
      .then((c) => {
        setChat(c);
        setSite(c.draft.site ?? c.site);
      })
      .catch(() => newChat("daraz", "").catch((e) => setError(`Backend not reachable: ${e.message}`)));
  }, [newChat]);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [chat?.messages.length, pending]);

  useEffect(() => () => void (photo && URL.revokeObjectURL(photo.url)), [photo]);
  useEffect(() => () => stopSpeaking(), []);

  // ------------------------------------------------------------------ voice out
  const say = useCallback(async (text: string): Promise<boolean> => {
    setSpeaking(true);
    const finished = await speak(text);
    setSpeaking(false);
    return finished;
  }, []);

  // ------------------------------------------------------------------ send
  const sendRef = useRef<(m: { text?: string; audio?: Blob }) => Promise<void>>(async () => {});

  const voice = useVoiceInput({
    onRecording: (audio) => void sendRef.current({ audio }),
    onNoSpeech: () => {
      talkRef.current = false;
      setTalkMode(false);
    },
  });

  const startListening = voice.start;

  const send = useCallback(
    async ({ text, audio }: { text?: string; audio?: Blob }) => {
      if (!chat || pending) return;
      const clean = text?.trim();
      if (!clean && !audio && !photo) return;
      stopSpeaking();
      setError(null);
      setPending({
        text: clean || (audio ? "…" : ""),
        image: photo?.url ?? null,
        via: audio ? "voice" : "text",
      });
      try {
        const next = await api.sendChat(chat.id, {
          text: clean,
          audio,
          image: photo?.blob,
          site,
          address_id: addressId || null,
        });
        setChat(next);
        setInput("");
        setPhoto(null);
        if (fileInput.current) fileInput.current.value = "";
        if (next.draft.site) setSite(next.draft.site);
        setPending(null);
        const reply = next.messages.at(-1);
        if (reply?.role === "assistant" && (audio || voiceReplies || talkRef.current)) {
          const finished = await say(reply.text);
          if (finished && talkRef.current && reply.action !== "start") startListening();
          if (reply.action === "start") {
            talkRef.current = false;
            setTalkMode(false);
          }
        }
      } catch (e) {
        setPending(null);
        setError(e instanceof Error ? e.message : String(e));
        if (talkRef.current) {
          talkRef.current = false;
          setTalkMode(false);
        }
      }
    },
    [chat, pending, photo, site, addressId, voiceReplies, say, startListening],
  );

  useEffect(() => {
    sendRef.current = send;
  }, [send]);

  async function pickPhoto(file: File | undefined) {
    if (!file) return;
    if (!file.type.startsWith("image/")) return setError("That isn't an image.");
    try {
      const blob = await downscale(file);
      setPhoto({ blob, url: URL.createObjectURL(blob) });
      setError(null);
    } catch {
      setError("Couldn't read that image. Try a JPEG or PNG.");
    }
  }

  function toggleMic() {
    if (voice.listening) voice.stop();
    else {
      stopSpeaking();
      voice.start();
    }
  }

  function toggleTalk() {
    const on = !talkMode;
    talkRef.current = on;
    setTalkMode(on);
    if (on) {
      stopSpeaking();
      voice.start();
    } else {
      voice.cancel();
      stopSpeaking();
    }
  }

  function toggleVoiceReplies() {
    const on = !voiceReplies;
    setVoiceReplies(on);
    localStorage.setItem(VOICE_KEY, on ? "1" : "0");
    if (!on) stopSpeaking();
  }

  const announce = useCallback(
    (text: string) => {
      if (voiceReplies || talkRef.current) void say(text);
    },
    [voiceReplies, say],
  );

  // ------------------------------------------------------------------ render
  const messages = chat?.messages ?? [];
  const last = messages.at(-1);
  const busy = !!pending;
  const status = voice.listening
    ? "Listening… stop talking when you're done"
    : pending
      ? pending.via === "voice"
        ? "Listening to what you said…"
        : pending.image
          ? "Looking at your photo…"
          : "Thinking…"
      : speaking
        ? "Speaking…"
        : null;

  return (
    <div className="card flex h-[calc(100dvh-8.5rem)] min-h-[34rem] flex-col overflow-hidden">
      {/* toolbar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-zinc-100 bg-white/80 px-4 py-2.5">
        {sites.length > 1 ? (
          <select
            value={site}
            onChange={(e) => setSite(e.target.value)}
            aria-label="Store"
            title="Store to shop on (used from your next message)"
            className="rounded-full bg-brand-50 px-2.5 py-1 text-xs font-semibold text-brand-700 ring-1 ring-brand-200"
          >
            {sites.map((s) => (
              <option key={s.key} value={s.key}>
                {s.name}
              </option>
            ))}
          </select>
        ) : (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-brand-50 px-2.5 py-1 text-xs font-semibold text-brand-700 ring-1 ring-brand-200">
            <span className="size-1.5 rounded-full bg-brand-500" aria-hidden />
            {sites.find((s) => s.key === site)?.name ?? "Daraz"}
          </span>
        )}
        {addresses.length > 0 && (
          <select
            value={addressId}
            onChange={(e) => setAddressId(e.target.value)}
            aria-label="Ship to"
            className="max-w-48 truncate rounded-full border border-zinc-200 bg-white px-2.5 py-1 text-xs text-zinc-600 outline-none hover:border-zinc-300 focus:border-brand-400"
          >
            {addresses.map((a) => (
              <option key={a.id} value={a.id}>
                Ship to {a.label}
              </option>
            ))}
          </select>
        )}
        <div className="ml-auto flex items-center gap-1">
          <ToolbarToggle on={voiceReplies} onClick={toggleVoiceReplies} label="Voice replies">
            <SpeakerIcon />
          </ToolbarToggle>
          <ToolbarToggle on={talkMode} onClick={toggleTalk} label="Talk mode" disabled={!chat}>
            <WaveIcon />
          </ToolbarToggle>
          <button
            type="button"
            onClick={() => newChat(site, addressId).catch((e) => setError(e.message))}
            className="flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium text-zinc-600 transition hover:bg-brand-50 hover:text-brand-700"
          >
            <PlusIcon />
            New chat
          </button>
        </div>
      </div>

      {/* messages */}
      <div className="flex-1 space-y-4 overflow-y-auto bg-linear-to-b from-zinc-50/60 to-white px-4 py-5">
        {messages.length <= 1 && !pending && <Welcome />}
        {messages.map((m, i) => (
          <Bubble key={`${m.at}-${i}`} chatId={chat!.id} m={m} />
        ))}
        {last?.role === "assistant" && last.action === "confirm" && !busy && (
          <ConfirmCard draft={chat!.draft} sites={sites} onStart={() => send({ text: "Yes, start" })} />
        )}
        {last?.role === "assistant" && last.task_id && (
          <TaskCard key={last.task_id} taskId={last.task_id} onMilestone={announce} />
        )}
        {last?.role === "assistant" && !busy && !!last.quick_replies?.length && last.action !== "confirm" && (
          <div className="flex animate-fade-up flex-wrap gap-2 pl-11">
            {last.quick_replies.map((q) => (
              <button
                key={q}
                type="button"
                onClick={() => send({ text: q })}
                className="rounded-full border border-brand-200 bg-white px-3.5 py-1.5 text-sm font-medium text-brand-700 shadow-xs transition hover:-translate-y-px hover:border-brand-400 hover:bg-brand-50"
              >
                {q}
              </button>
            ))}
          </div>
        )}
        {messages.length <= 1 && !pending && (
          <div className="grid animate-fade-up gap-2 pl-11 sm:grid-cols-2">
            {SUGGESTIONS.map((q) => (
              <button
                key={q.text}
                type="button"
                disabled={!chat}
                onClick={() => send({ text: q.text })}
                className="group flex items-center gap-3 rounded-2xl border border-zinc-200 bg-white px-3.5 py-3 text-left text-sm shadow-xs transition hover:-translate-y-0.5 hover:border-brand-300 hover:shadow-md hover:shadow-zinc-900/20"
              >
                <span className="flex size-9 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-lg transition group-hover:scale-110">
                  {q.emoji}
                </span>
                <span className="text-zinc-700 group-hover:text-zinc-900">{q.text}</span>
              </button>
            ))}
          </div>
        )}
        {pending && (
          <Bubble
            chatId=""
            m={{ role: "user", text: pending.text, at: "", via: pending.via }}
            localImage={pending.image}
          />
        )}
        {pending && <Typing />}
        <div ref={bottom} />
      </div>

      {/* composer */}
      <div className="border-t border-zinc-100 bg-white p-3">
        {status && (
          <p className="mb-2 flex items-center gap-2 px-1 text-xs font-medium text-brand-700">
            {voice.listening && <LevelMeter level={voice.level} />}
            {status}
            {speaking && (
              <button type="button" onClick={stopSpeaking} className="underline">
                stop
              </button>
            )}
          </p>
        )}
        {(error || voice.error) && (
          <p className="mb-2 rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700 ring-1 ring-rose-100">{error || voice.error}</p>
        )}
        {photo && (
          <div className="mb-2 flex items-center gap-2 px-1">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={photo.url} alt="Photo to send" className="size-14 rounded-xl border border-zinc-200 object-cover shadow-sm" />
            <span className="text-xs text-zinc-500">Photo attached. Add a note or just send it.</span>
            <button type="button" onClick={() => setPhoto(null)} className="ml-auto text-xs text-zinc-500 underline">
              Remove
            </button>
          </div>
        )}
        <form
          onSubmit={(e) => {
            e.preventDefault();
            send({ text: input });
          }}
          className="flex items-center gap-1 rounded-2xl border border-zinc-200 bg-white p-1.5 shadow-xs transition focus-within:border-brand-400 focus-within:ring-4 focus-within:ring-brand-500/10"
        >
          <input
            ref={fileInput}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(e) => pickPhoto(e.target.files?.[0])}
          />
          <IconButton label="Attach a photo" onClick={() => fileInput.current?.click()} disabled={busy}>
            <CameraIcon />
          </IconButton>
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onPaste={(e) => {
              const file = [...e.clipboardData.files].find((f) => f.type.startsWith("image/"));
              if (file) {
                e.preventDefault();
                pickPhoto(file);
              }
            }}
            placeholder={voice.listening ? "Listening…" : "What would you like to buy?"}
            disabled={!chat || voice.listening}
            className="min-w-0 flex-1 bg-transparent px-2 py-2 text-[15px] outline-none placeholder:text-zinc-400 disabled:opacity-60"
          />
          <IconButton
            label={voice.listening ? "Stop and send" : "Speak"}
            onClick={toggleMic}
            disabled={!chat || busy}
            active={voice.listening}
          >
            <MicIcon />
          </IconButton>
          <button
            type="submit"
            disabled={!chat || busy || (!input.trim() && !photo)}
            className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-zinc-900 text-white shadow-md shadow-zinc-900/20 transition hover:bg-zinc-700 active:scale-95 disabled:opacity-30 disabled:shadow-none"
            aria-label="Send"
          >
            <SendIcon />
          </button>
        </form>
      </div>
    </div>
  );
}

function setVoiceRepliesFromStorage(set: (v: boolean) => void) {
  // Read in a callback (not during render) so server and client markup match.
  queueMicrotask(() => set(localStorage.getItem(VOICE_KEY) === "1"));
}

// ==================================================================== pieces

function Bubble({ chatId, m, localImage }: { chatId: string; m: ChatMessage; localImage?: string | null }) {
  const mine = m.role === "user";
  const img = localImage ?? (m.image && chatId ? api.chatImageUrl(chatId, m.image) : null);
  return (
    <div className={`flex animate-fade-up items-end gap-2.5 ${mine ? "justify-end" : ""}`}>
      {!mine && <Avatar />}
      <div className={`flex max-w-[80%] flex-col gap-1.5 ${mine ? "items-end" : ""}`}>
        {img && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={img} alt="Product photo" className="max-h-48 rounded-2xl border border-zinc-200 bg-white object-contain shadow-sm" />
        )}
        {m.text && (
          <p
            className={`rounded-2xl px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap ${
              mine
                ? "rounded-br-md bg-zinc-900 text-white shadow-md shadow-zinc-900/20"
                : "rounded-bl-md border border-zinc-200/80 bg-white text-zinc-800 shadow-xs"
            }`}
          >
            {m.via === "voice" && (
              <span className="mr-1.5 inline-block align-[-2px] opacity-70" aria-label="spoken">
                <MicIcon small />
              </span>
            )}
            {m.text}
          </p>
        )}
      </div>
    </div>
  );
}

function Avatar() {
  return (
    <span className="flex size-8 shrink-0 items-center justify-center rounded-full bg-zinc-900 text-white shadow-md shadow-zinc-900/20">
      <SparkleIcon />
    </span>
  );
}

function Welcome() {
  return (
    <div className="animate-fade-up px-2 pt-6 pb-2 text-center">
      <span className="mx-auto flex size-14 items-center justify-center rounded-2xl bg-zinc-900 text-white shadow-lg shadow-zinc-900/20">
        <SparkleIcon big />
      </span>
      <h2 className="mt-4 text-2xl font-bold tracking-tight">What can I buy for you today?</h2>
      <p className="mx-auto mt-1.5 max-w-md text-sm text-zinc-500">
        Type, speak or send a photo. I&apos;ll find the best deal on Daraz and order it with Cash on Delivery.
      </p>
    </div>
  );
}

function Typing() {
  return (
    <div className="flex items-end gap-2.5">
      <Avatar />
      <span className="flex gap-1 rounded-2xl rounded-bl-md border border-zinc-200/80 bg-white px-4 py-3.5 shadow-xs">
        {[0, 150, 300].map((d) => (
          <span key={d} className="size-1.5 animate-bounce rounded-full bg-brand-400" style={{ animationDelay: `${d}ms` }} />
        ))}
      </span>
    </div>
  );
}

function ConfirmCard({ draft, sites, onStart }: { draft: ChatDraft; sites: Site[]; onStart: () => void }) {
  const store = sites.find((s) => s.key === draft.site)?.name ?? draft.site;
  return (
    <div className="card ml-11 max-w-md animate-fade-up overflow-hidden text-sm">
      <div className="flex items-center gap-2 bg-zinc-100 px-4 py-2.5 text-sm font-semibold text-brand-700">
        <span aria-hidden>🛒</span> Ready to shop
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 px-4 pt-3">
        <dt className="text-zinc-500">Search</dt>
        <dd className="font-semibold">{draft.query}</dd>
        {draft.notes && (
          <>
            <dt className="text-zinc-500">Details</dt>
            <dd>{draft.notes}</dd>
          </>
        )}
        <dt className="text-zinc-500">Quantity</dt>
        <dd>{draft.quantity ?? 1}</dd>
        {draft.max_price != null && (
          <>
            <dt className="text-zinc-500">Max each</dt>
            <dd>৳{draft.max_price}</dd>
          </>
        )}
        <dt className="text-zinc-500">Store</dt>
        <dd>{store}</dd>
      </dl>
      <div className="px-4 pt-4 pb-3">
        <button type="button" onClick={onStart} className="btn-primary w-full">
          Start shopping
        </button>
        <p className="mt-2 text-center text-xs text-zinc-500">
          Or tell me what to change. The order is placed on {store} with Cash on Delivery.
        </p>
      </div>
    </div>
  );
}

const MILESTONES = ["awaiting_approval", "needs_user", "completed", "failed"] as const;

function milestoneText(t: TaskDetail): string {
  const title = t.selected_product?.title?.split(/[,|]/)[0]?.slice(0, 80);
  switch (t.status) {
    case "awaiting_approval": {
      const total = t.checkout_summary?.total;
      return `I found ${title ?? "it"}${total ? ` for ${total} in total` : ""}. It's at checkout and ready for your approval.`;
    }
    case "needs_user":
      return `I need your help in the browser window. ${t.status_message ?? ""}`;
    case "completed":
      return t.kind === "cancel" ? "Done. Your order is cancelled." : "Done. Your order is placed.";
    default:
      return `That didn't work. ${t.status_message ?? ""}`;
  }
}

function TaskCard({ taskId, onMilestone }: { taskId: string; onMilestone: (text: string) => void }) {
  const fetcher = useCallback(() => api.task(taskId), [taskId]);
  const { data: t, error } = usePoll(fetcher, 2500, (d) => TERMINAL.includes(d.status));
  const announced = useRef<string | null>(null);

  useEffect(() => {
    if (!t || !(MILESTONES as readonly string[]).includes(t.status)) return;
    if (announced.current === t.status) return;
    const first = announced.current === null && TERMINAL.includes(t.status);
    announced.current = t.status;
    if (!first) onMilestone(milestoneText(t)); // don't re-announce old results on reload
  }, [t, onMilestone]);

  if (!t && error === "Task not found")
    return <p className="ml-11 text-xs text-zinc-500">This order was deleted from the history.</p>;
  if (!t) return <div className="ml-11 h-24 max-w-md animate-pulse rounded-2xl bg-zinc-100" />;
  const p = t.selected_product;
  const waiting = t.status === "awaiting_approval" || t.status === "needs_user";
  return (
    <div className="card ml-11 max-w-md animate-fade-up p-4 text-sm">
      <div className="flex items-center justify-between gap-2">
        <StatusBadge status={t.status} cancelled={t.kind === "cancel" || !!t.order_cancelled_at} />
        <Link href={`/tasks/${t.id}`} className="text-xs font-medium text-brand-600 hover:text-brand-700">
          Details →
        </Link>
      </div>
      {t.status_message && <p className="mt-2 text-zinc-600">{t.status_message}</p>}
      {p && (
        <div className="mt-3 flex gap-3">
          {p.image && (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={p.image} alt="" className="size-16 shrink-0 rounded-xl border border-zinc-100 bg-white object-contain" />
          )}
          <div className="min-w-0">
            <p className="line-clamp-2 font-medium">{p.title}</p>
            <p className="mt-0.5 font-semibold text-brand-600">
              {p.price_text ?? (p.price != null ? `৳${p.price}` : "")}
              {t.checkout_summary?.total && ` · total ${t.checkout_summary.total}`}
            </p>
          </div>
        </div>
      )}
      {waiting && (
        <Link
          href={`/tasks/${t.id}`}
          className="mt-3 block rounded-xl bg-linear-to-r from-amber-400 to-orange-500 px-4 py-2.5 text-center font-semibold text-white shadow-md shadow-amber-500/25 transition hover:bg-zinc-700"
        >
          {t.status === "awaiting_approval" ? "Review and approve the purchase" : "See what I need"}
        </Link>
      )}
    </div>
  );
}

function LevelMeter({ level }: { level: number }) {
  return (
    <span className="flex h-3 items-end gap-0.5" aria-hidden>
      {[0.2, 0.45, 0.7, 0.45, 0.2].map((w, i) => (
        <span
          key={i}
          className="w-0.5 rounded-full bg-rose-500 transition-[height]"
          style={{ height: `${Math.max(2, Math.min(12, level * 12 * (0.6 + w)))}px` }}
        />
      ))}
    </span>
  );
}

function ToolbarToggle({
  on,
  onClick,
  label,
  disabled,
  children,
}: {
  on: boolean;
  onClick: () => void;
  label: string;
  disabled?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-pressed={on}
      title={label}
      className={`flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium transition disabled:opacity-40 ${
        on ? "bg-brand-50 text-brand-700 ring-1 ring-brand-200" : "text-zinc-600 hover:bg-zinc-100"
      }`}
    >
      {children}
      <span className="hidden sm:inline">{label}</span>
    </button>
  );
}

function IconButton({
  label,
  onClick,
  disabled,
  active,
  children,
}: {
  label: string;
  onClick: () => void;
  disabled?: boolean;
  active?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      aria-label={label}
      title={label}
      className={`flex size-10 shrink-0 items-center justify-center rounded-xl transition disabled:opacity-30 ${
        active ? "bg-rose-600 text-white ring-4 ring-rose-600/15" : "text-zinc-500 hover:bg-brand-50 hover:text-brand-600"
      }`}
    >
      {children}
    </button>
  );
}

const svg = { viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, "aria-hidden": true } as const;

function MicIcon({ small }: { small?: boolean }) {
  return (
    <svg {...svg} className={small ? "size-3.5" : "size-5"}>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" strokeLinecap="round" />
    </svg>
  );
}
function CameraIcon() {
  return (
    <svg {...svg} className="size-5">
      <path d="M4 8h3l2-3h6l2 3h3v11H4z" strokeLinejoin="round" />
      <circle cx="12" cy="13" r="3.5" />
    </svg>
  );
}
function SendIcon() {
  return (
    <svg {...svg} className="size-4">
      <path d="M5 12h14M13 6l6 6-6 6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
function SpeakerIcon() {
  return (
    <svg {...svg} className="size-4">
      <path d="M4 10v4h4l5 4V6L8 10z" strokeLinejoin="round" />
      <path d="M16.5 8.5a5 5 0 0 1 0 7" strokeLinecap="round" />
    </svg>
  );
}
function WaveIcon() {
  return (
    <svg {...svg} className="size-4">
      <path d="M4 10v4M8 7v10M12 4v16M16 7v10M20 10v4" strokeLinecap="round" />
    </svg>
  );
}
function PlusIcon() {
  return (
    <svg {...svg} className="size-3.5">
      <path d="M12 5v14M5 12h14" strokeLinecap="round" />
    </svg>
  );
}
function SparkleIcon({ big }: { big?: boolean }) {
  return (
    <svg {...svg} className={big ? "size-7" : "size-4"}>
      <path
        d="M12 3l1.8 4.9L19 9.7l-5.2 1.8L12 16.5l-1.8-5L5 9.7l5.2-1.8zM18.5 15l.8 2.1 2.2.8-2.2.8-.8 2.3-.8-2.3-2.2-.8 2.2-.8z"
        strokeLinejoin="round"
      />
    </svg>
  );
}
