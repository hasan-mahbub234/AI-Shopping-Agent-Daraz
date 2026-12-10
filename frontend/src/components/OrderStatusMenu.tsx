"use client";

import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { api, siteName, type Product } from "@/lib/api";
import { ConfirmDialog } from "./ConfirmDialog";

/** Status of a placed order: switch it to "Cancel order" and the agent cancels it on the store. */
export function OrderStatusMenu({
  taskId,
  site,
  product,
  orderNumber,
  onDone,
}: {
  taskId: string;
  site: string;
  product?: Product | null;
  orderNumber?: string | null;
  onDone?: () => void;
}) {
  const store = siteName(site);
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [marking, setMarking] = useState(false);

  async function cancelOrder() {
    setBusy(true);
    setError(null);
    try {
      const job = await api.cancelOrder(taskId);
      setOpen(false);
      onDone?.();
      router.push(`/tasks/${job.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  async function markCancelled() {
    setBusy(true);
    setError(null);
    try {
      await api.markCancelled(taskId);
      setMarking(false);
      onDone?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <span
      className="inline-flex"
      onClick={(e) => {
        // Inside a list row link: change the status without opening the order.
        e.preventDefault();
        e.stopPropagation();
      }}
    >
      <StatusMenu
        store={store}
        busy={busy}
        onCancel={() => {
          setError(null);
          setOpen(true);
        }}
        onMarkCancelled={() => {
          setError(null);
          setMarking(true);
        }}
      />

      <ConfirmDialog
        open={marking}
        title="Already cancelled?"
        confirmLabel={busy ? "Saving…" : "Mark as cancelled"}
        cancelLabel="Go back"
        busy={busy}
        error={error}
        onConfirm={markCancelled}
        onClose={() => setMarking(false)}
      >
        Use this when the order is already cancelled on {store}, for example you cancelled it
        yourself, or the agent submitted the cancellation but couldn&apos;t see {store}&apos;s
        confirmation. The app just records it; nothing is sent to {store}.
      </ConfirmDialog>

      <ConfirmDialog
        open={open}
        tone="danger"
        title="Cancel this order?"
        confirmLabel={busy ? "Starting…" : "Yes, cancel order"}
        cancelLabel="Keep order"
        busy={busy}
        error={error}
        onConfirm={cancelOrder}
        onClose={() => setOpen(false)}
      >
        {product && (
          <div className="mb-4 flex items-center gap-3 rounded-2xl border border-zinc-200 bg-white p-3">
            {product.image ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={product.image} alt="" className="size-14 shrink-0 rounded-xl border border-zinc-100 object-contain" />
            ) : (
              <span className="flex size-14 shrink-0 items-center justify-center rounded-xl bg-zinc-100 text-xl">🛒</span>
            )}
            <div className="min-w-0">
              <p className="line-clamp-2 text-sm font-semibold text-zinc-900">{product.title}</p>
              <p className="mt-0.5 text-xs text-zinc-500">
                {product.price_text ?? ""}
                {orderNumber ? `${product.price_text ? " · " : ""}Order #${orderNumber}` : ""}
              </p>
            </div>
          </div>
        )}
        <p className="font-medium text-zinc-700">The agent will do it for you on {store}:</p>
        <ol className="mt-2 space-y-1.5">
          {[
            `Opens your ${store} orders and finds this one`,
            "Clicks Cancel, picks a reason and submits",
            "You can watch every step live",
          ].map((step, i) => (
            <li key={step} className="flex items-center gap-2.5">
              <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-zinc-900 text-[11px] font-bold text-white">
                {i + 1}
              </span>
              {step}
            </li>
          ))}
        </ol>
        <p className="mt-3 text-xs text-zinc-500">
          Orders that are already shipped can&apos;t be cancelled; refuse the parcel at the door instead.
        </p>
      </ConfirmDialog>
    </span>
  );
}

/** The "Ordered" pill and its menu. The menu floats above the page (a list may scroll or clip). */
function StatusMenu({
  store,
  busy,
  onCancel,
  onMarkCancelled,
}: {
  store: string;
  busy: boolean;
  onCancel: () => void;
  onMarkCancelled: () => void;
}) {
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const [pos, setPos] = useState<{ top: number; right: number } | null>(null);

  useEffect(() => {
    if (!pos) return;
    menu.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    const close = () => setPos(null);
    const onDown = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!menu.current?.contains(t) && !button.current?.contains(t)) close();
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        close();
        button.current?.focus();
      }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const items = [...(menu.current?.querySelectorAll<HTMLElement>("[role=menuitem]") ?? [])];
        const i = items.indexOf(document.activeElement as HTMLElement);
        items[(i + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length]?.focus();
      }
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [pos]);

  function toggle() {
    if (pos) return setPos(null);
    const r = button.current?.getBoundingClientRect();
    if (r) setPos({ top: r.bottom + 6, right: window.innerWidth - r.right });
  }

  return (
    <>
      <button
        ref={button}
        type="button"
        onClick={toggle}
        disabled={busy}
        aria-haspopup="menu"
        aria-expanded={!!pos}
        aria-label="Order status"
        className={`inline-flex shrink-0 items-center gap-1.5 rounded-full py-0.5 pr-1.5 pl-2.5 text-xs font-semibold whitespace-nowrap ring-1 ring-inset transition disabled:opacity-60 ${
          pos
            ? "bg-emerald-100 text-emerald-800 ring-emerald-600/30"
            : "bg-emerald-50 text-emerald-700 ring-emerald-600/15 hover:bg-emerald-100"
        }`}
      >
        {busy ? (
          <span className="size-2.5 animate-spin rounded-full border-[1.5px] border-emerald-600/30 border-t-emerald-600" />
        ) : (
          <span className="size-1.5 rounded-full bg-emerald-500" aria-hidden />
        )}
        {busy ? "Starting…" : "Ordered"}
        <svg viewBox="0 0 24 24" className={`size-3.5 transition ${pos ? "rotate-180" : ""}`} fill="none" stroke="currentColor" strokeWidth={2.5} aria-hidden>
          <path d="m6 9 6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>

      {pos &&
        createPortal(
          <div
            ref={menu}
            role="menu"
            aria-label="Order status"
            style={{ top: pos.top, right: pos.right }}
            className="fixed z-40 w-64 animate-fade-up rounded-2xl bg-white p-1.5 shadow-xl ring-1 shadow-zinc-900/10 ring-zinc-200"
            onClick={(e) => e.stopPropagation()}
          >
            <p className="px-2.5 pt-1.5 pb-1 text-[11px] font-semibold tracking-wide text-zinc-400 uppercase">Order status</p>
            <button
              type="button"
              role="menuitem"
              onClick={() => setPos(null)}
              className="flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left outline-none hover:bg-zinc-50 focus-visible:bg-zinc-50"
            >
              <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600">
                <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.5} aria-hidden>
                  <path d="m5 12 5 5 9-10" strokeLinecap="round" strokeLinejoin="round" />
                </svg>
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-zinc-900">Ordered</span>
                <span className="block text-xs text-zinc-500">Placed on {store}</span>
              </span>
              <span className="text-xs font-medium text-emerald-600">Current</span>
            </button>
            <div className="mx-2.5 my-1 h-px bg-zinc-100" />
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setPos(null);
                onCancel();
              }}
              className="group flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left outline-none hover:bg-rose-50 focus-visible:bg-rose-50"
            >
              <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-rose-50 text-rose-600 group-hover:bg-white">
                <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.5} aria-hidden>
                  <path d="M6 6l12 12M18 6 6 18" strokeLinecap="round" />
                </svg>
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-rose-700">Cancel order</span>
                <span className="block text-xs text-zinc-500">The agent cancels it on {store}</span>
              </span>
            </button>
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setPos(null);
                onMarkCancelled();
              }}
              className="group flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left outline-none hover:bg-zinc-50 focus-visible:bg-zinc-50"
            >
              <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-zinc-100 text-zinc-600 group-hover:bg-white">
                <svg viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={2.5} aria-hidden>
                  <path d="M5 12h14" strokeLinecap="round" />
                </svg>
              </span>
              <span className="min-w-0 flex-1">
                <span className="block text-sm font-semibold text-zinc-900">Already cancelled</span>
                <span className="block text-xs text-zinc-500">Cancelled on {store}: just update it here</span>
              </span>
            </button>
          </div>,
          document.body,
        )}
    </>
  );
}
