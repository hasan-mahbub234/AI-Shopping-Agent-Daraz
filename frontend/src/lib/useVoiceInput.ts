"use client";

import { useCallback, useEffect, useRef, useState } from "react";

const SPEECH_LEVEL = 0.035; // RMS above this counts as talking
const SILENCE_MS = 1400; // stop after this much quiet once you've spoken
const NO_SPEECH_MS = 8000; // give up if you never start talking
const MAX_MS = 45000;

function pickMimeType(): string | undefined {
  const types = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"];
  return types.find((t) => typeof MediaRecorder !== "undefined" && MediaRecorder.isTypeSupported(t));
}

interface Handlers {
  onRecording: (audio: Blob) => void;
  onNoSpeech?: () => void;
}

/** Microphone input that stops by itself when you stop talking. */
export function useVoiceInput({ onRecording, onNoSpeech }: Handlers) {
  const [listening, setListening] = useState(false);
  const [level, setLevel] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const handlers = useRef({ onRecording, onNoSpeech });
  const rec = useRef<MediaRecorder | null>(null);
  const discard = useRef(false);
  const cleanup = useRef<() => void>(() => {});

  useEffect(() => {
    handlers.current = { onRecording, onNoSpeech };
  }, [onRecording, onNoSpeech]);

  const stop = useCallback(() => {
    if (rec.current?.state === "recording") rec.current.stop();
  }, []);

  const cancel = useCallback(() => {
    discard.current = true;
    stop();
  }, [stop]);

  useEffect(() => () => {
    discard.current = true;
    if (rec.current?.state === "recording") rec.current.stop();
    cleanup.current();
  }, []);

  const start = useCallback(async () => {
    if (rec.current?.state === "recording") return;
    setError(null);
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
    } catch (e) {
      setError(
        e instanceof DOMException && e.name === "NotAllowedError"
          ? "Microphone access was blocked. Allow it in the browser's address bar."
          : `Couldn't start the microphone: ${e instanceof Error ? e.message : e}`,
      );
      return;
    }
    const mimeType = pickMimeType();
    const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    const chunks: BlobPart[] = [];
    const ctx = new AudioContext();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const buf = new Uint8Array(analyser.fftSize);
    const startedAt = Date.now();
    let heard = false;
    let quietSince: number | null = null;
    let noSpeech = false;

    const timer = setInterval(() => {
      analyser.getByteTimeDomainData(buf);
      let sum = 0;
      for (const v of buf) sum += ((v - 128) / 128) ** 2;
      const rms = Math.sqrt(sum / buf.length);
      setLevel(Math.min(1, rms * 8));
      const now = Date.now();
      if (rms > SPEECH_LEVEL) {
        heard = true;
        quietSince = null;
      } else if (heard) {
        quietSince ??= now;
        if (now - quietSince > SILENCE_MS) recorder.stop();
      } else if (now - startedAt > NO_SPEECH_MS) {
        noSpeech = true;
        discard.current = true;
        recorder.stop();
      }
      if (now - startedAt > MAX_MS) recorder.stop();
    }, 100);

    cleanup.current = () => {
      clearInterval(timer);
      stream.getTracks().forEach((t) => t.stop());
      ctx.close().catch(() => {});
    };
    recorder.ondataavailable = (e) => {
      if (e.data.size) chunks.push(e.data);
    };
    recorder.onstop = () => {
      cleanup.current();
      setListening(false);
      setLevel(0);
      const skip = discard.current;
      discard.current = false;
      if (noSpeech) handlers.current.onNoSpeech?.();
      if (!skip && chunks.length)
        handlers.current.onRecording(new Blob(chunks, { type: recorder.mimeType || "audio/webm" }));
    };
    rec.current = recorder;
    discard.current = false;
    recorder.start();
    setListening(true);
  }, []);

  return { listening, level, error, start, stop, cancel };
}
