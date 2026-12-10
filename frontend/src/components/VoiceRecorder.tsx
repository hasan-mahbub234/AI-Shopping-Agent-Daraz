"use client";

import { useEffect, useRef, useState } from "react";

const MAX_SECONDS = 60;

function pickMimeType(): string | undefined {
  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  return types.find((t) => typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(t));
}

/** Record from the microphone. Calls onChange with the recording (or null when cleared). */
export function VoiceRecorder({ onChange }: { onChange: (audio: Blob | null) => void }) {
  const [state, setState] = useState<"idle" | "recording" | "done">("idle");
  const [seconds, setSeconds] = useState(0);
  const [url, setUrl] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const recorder = useRef<MediaRecorder | null>(null);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(
    () => () => {
      if (timer.current) clearInterval(timer.current);
      recorder.current?.stream.getTracks().forEach((t) => t.stop());
    },
    [],
  );

  useEffect(() => () => void (url && URL.revokeObjectURL(url)), [url]);

  async function start() {
    setError(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mimeType = pickMimeType();
      const rec = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
      const chunks: BlobPart[] = [];
      rec.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      rec.onstop = () => {
        stream.getTracks().forEach((t) => t.stop());
        if (timer.current) clearInterval(timer.current);
        const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" });
        setUrl(URL.createObjectURL(blob));
        setState("done");
        onChange(blob);
      };
      recorder.current = rec;
      rec.start();
      setSeconds(0);
      setState("recording");
      timer.current = setInterval(() => {
        setSeconds((s) => {
          if (s + 1 >= MAX_SECONDS && rec.state === "recording") rec.stop();
          return s + 1;
        });
      }, 1000);
    } catch (e) {
      setError(
        e instanceof DOMException && e.name === "NotAllowedError"
          ? "Microphone access was blocked. Allow it in the browser's address bar."
          : `Couldn't start the microphone: ${e instanceof Error ? e.message : e}`,
      );
    }
  }

  function stop() {
    if (recorder.current?.state === "recording") recorder.current.stop();
  }

  function reset() {
    setUrl(null);
    setState("idle");
    setSeconds(0);
    onChange(null);
  }

  return (
    <div className="rounded-2xl border-2 border-dashed border-zinc-200 bg-zinc-50/60 p-6 text-center">
      {state === "idle" && (
        <>
          <button
            type="button"
            onClick={start}
            className="mx-auto flex size-16 items-center justify-center rounded-full bg-zinc-900 text-white shadow-lg shadow-zinc-900/20 transition hover:scale-105"
            aria-label="Start recording"
          >
            <MicIcon />
          </button>
          <p className="mt-3 text-sm text-zinc-600">Tap and say what you want to buy</p>
          <p className="mt-1 text-xs text-zinc-500">
            e.g. &ldquo;Two black USB-C cables under five hundred taka&rdquo;
          </p>
        </>
      )}
      {state === "recording" && (
        <>
          <button
            type="button"
            onClick={stop}
            className="mx-auto flex size-16 items-center justify-center rounded-full bg-rose-600 text-white ring-8 ring-rose-600/15 transition hover:bg-rose-700"
            aria-label="Stop recording"
          >
            <span className="size-5 rounded-sm bg-white" />
          </button>
          <p className="mt-3 text-sm font-medium text-rose-700 tabular-nums">
            Listening… 0:{String(seconds).padStart(2, "0")}
          </p>
          <p className="mt-1 text-xs text-zinc-500">Tap to stop (max {MAX_SECONDS}s)</p>
        </>
      )}
      {state === "done" && url && (
        <>
          <audio src={url} controls className="mx-auto w-full max-w-xs" />
          <button type="button" onClick={reset} className="mt-3 text-sm text-zinc-600 underline">
            Record again
          </button>
        </>
      )}
      {error && <p className="mt-3 text-sm text-rose-700">{error}</p>}
    </div>
  );
}

function MicIcon() {
  return (
    <svg viewBox="0 0 24 24" className="size-7" fill="none" stroke="currentColor" strokeWidth={2} aria-hidden>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" strokeLinecap="round" />
    </svg>
  );
}
