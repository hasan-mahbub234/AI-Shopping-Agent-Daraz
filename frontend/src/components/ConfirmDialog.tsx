"use client";

import { useEffect, useRef } from "react";
import { createPortal } from "react-dom";

type Tone = "danger" | "success" | "primary";

const TONES: Record<Tone, { icon: string; badge: string; button: string }> = {
  danger: {
    icon: "!",
    badge: "bg-rose-50 text-rose-600 ring-rose-100",
    button:
      "bg-rose-600 text-white shadow-md shadow-rose-600/20 hover:bg-rose-700 focus-visible:ring-rose-600/30",
  },
  success: {
    icon: "✓",
    badge: "bg-emerald-50 text-emerald-600 ring-emerald-100",
    button:
      "bg-emerald-600 text-white shadow-md shadow-emerald-600/20 hover:bg-emerald-700 focus-visible:ring-emerald-600/30",
  },
  primary: {
    icon: "?",
    badge: "bg-zinc-100 text-zinc-900 ring-zinc-200",
    button: "bg-zinc-900 text-white shadow-md shadow-zinc-900/20 hover:bg-zinc-700 focus-visible:ring-zinc-900/30",
  },
};

/** The app's own confirm dialog (instead of the browser's confirm()). */
export function ConfirmDialog({
  open,
  title,
  children,
  confirmLabel,
  cancelLabel = "Cancel",
  tone = "primary",
  busy,
  error,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  children?: React.ReactNode;
  confirmLabel: string;
  cancelLabel?: string;
  tone?: Tone;
  busy?: boolean;
  error?: string | null;
  onConfirm: () => void;
  onClose: () => void;
}) {
  const cancelRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    cancelRef.current?.focus(); // the safe choice has focus
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      previous?.focus?.();
    };
  }, [open, busy, onClose]);

  if (!open || typeof document === "undefined") return null;
  const t = TONES[tone];

  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-end justify-center p-4 sm:items-center"
      // Clicks stay inside the dialog: it may be opened from a row that is a link.
      onClick={(e) => e.stopPropagation()}
    >
      <div
        className="absolute inset-0 animate-fade-in bg-zinc-950/40 backdrop-blur-sm"
        onClick={() => !busy && onClose()}
        aria-hidden
      />
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="confirm-title"
        className="relative w-full max-w-md animate-fade-up overflow-hidden rounded-3xl bg-white shadow-2xl ring-1 ring-zinc-200"
      >
        <div className="p-6">
          <div className="flex items-start gap-4">
            <span
              className={`flex size-11 shrink-0 items-center justify-center rounded-2xl text-lg font-bold ring-1 ${t.badge}`}
              aria-hidden
            >
              {t.icon}
            </span>
            <div className="min-w-0 flex-1 pt-0.5">
              <h2 id="confirm-title" className="text-lg font-bold tracking-tight">
                {title}
              </h2>
              {children && <div className="mt-2 text-sm leading-relaxed text-zinc-600">{children}</div>}
            </div>
          </div>
          {error && (
            <p className="mt-4 rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700 ring-1 ring-rose-100">{error}</p>
          )}
        </div>
        <div className="flex flex-col-reverse gap-2 border-t border-zinc-100 bg-zinc-50/70 px-6 py-4 sm:flex-row sm:justify-end">
          <button ref={cancelRef} type="button" onClick={onClose} disabled={busy} className="btn-secondary">
            {cancelLabel}
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={busy}
            className={`inline-flex items-center justify-center gap-2 rounded-xl px-4 py-2 text-sm font-semibold transition outline-none focus-visible:ring-4 active:scale-[0.98] disabled:opacity-60 ${t.button}`}
          >
            {busy && <span className="size-3.5 animate-spin rounded-full border-2 border-white/40 border-t-white" />}
            {confirmLabel}
          </button>
        </div>
      </div>
    </div>,
    document.body,
  );
}
