"use client";

import { api } from "./api";

let current: HTMLAudioElement | null = null;
let token = 0;

/** Stop whatever is being read aloud. */
export function stopSpeaking() {
  token++;
  current?.pause();
  current = null;
  if (typeof window !== "undefined") window.speechSynthesis?.cancel();
}

function browserSpeak(text: string, mine: number): Promise<boolean> {
  return new Promise((resolve) => {
    const synth = typeof window !== "undefined" ? window.speechSynthesis : undefined;
    if (!synth) return resolve(false);
    const u = new SpeechSynthesisUtterance(text);
    u.onend = () => resolve(token === mine);
    u.onerror = () => resolve(false);
    synth.speak(u);
  });
}

/**
 * Read text aloud with the server voice (OpenAI TTS), or the browser's voice if that fails.
 * Resolves true when it finished, false when it was interrupted.
 */
export async function speak(text: string): Promise<boolean> {
  stopSpeaking();
  const mine = token;
  try {
    const blob = await api.speech(text);
    if (token !== mine) return false;
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    current = audio;
    const done = await new Promise<boolean>((resolve) => {
      audio.onended = () => resolve(true);
      audio.onerror = () => resolve(false);
      audio.onpause = () => resolve(false);
      audio.play().catch(() => resolve(false));
    });
    URL.revokeObjectURL(url);
    return done && token === mine;
  } catch {
    if (token !== mine) return false;
    return browserSpeak(text, mine);
  }
}
