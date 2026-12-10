"use client";

import Link from "next/link";
import { useState } from "react";
import { api, siteName, TERMINAL, type TaskStatus } from "@/lib/api";
import { usePoll } from "@/lib/usePoll";
import { ConfirmDialog } from "./ConfirmDialog";
import { OrderStatusMenu } from "./OrderStatusMenu";
import { StatusBadge } from "./StatusBadge";

// Show why these are stuck: waiting for the browser, for your approval, or for you.
const WAITING: TaskStatus[] = ["queued", "awaiting_approval", "needs_user"];

function when(iso: string): string {
  const d = new Date(iso);
  const today = new Date().toDateString() === d.toDateString();
  return today
    ? d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })
    : d.toLocaleDateString([], { day: "numeric", month: "short" });
}

export function TaskList({ title, compact }: { title?: string; compact?: boolean }) {
  const { data: tasks, error, refresh } = usePoll(api.tasks, 3000);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);

  const finished = tasks?.filter((t) => TERMINAL.includes(t.status)).length ?? 0;

  async function deleteHistory() {
    setDeleting(true);
    setDeleteError(null);
    try {
      await api.deleteHistory();
      await refresh();
      setAsking(false);
    } catch (e) {
      setDeleteError(e instanceof Error ? e.message : String(e));
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="card overflow-hidden">
      {title && (
        <div className="flex items-center gap-2 border-b border-zinc-100 px-4 py-3">
          <h2 className="text-sm font-semibold">{title}</h2>
          {!!tasks?.length && (
            <span className="rounded-full bg-zinc-100 px-2 py-0.5 text-xs font-medium text-zinc-600">
              {tasks.length}
            </span>
          )}
          {finished > 0 && (
            <button
              type="button"
              onClick={() => {
                setDeleteError(null);
                setAsking(true);
              }}
              disabled={deleting}
              className="ml-auto rounded-lg px-2 py-1 text-xs font-medium text-zinc-500 transition hover:bg-rose-50 hover:text-rose-700 disabled:opacity-50"
            >
              {deleting ? "Deleting…" : "Clear history"}
            </button>
          )}
        </div>
      )}
      <ConfirmDialog
        open={asking}
        tone="danger"
        title="Clear your order history?"
        confirmLabel={deleting ? "Clearing…" : `Clear ${finished} order${finished === 1 ? "" : "s"}`}
        busy={deleting}
        error={deleteError}
        onConfirm={deleteHistory}
        onClose={() => setAsking(false)}
      >
        This removes {finished} finished order{finished === 1 ? "" : "s"} from this app. Orders in progress
        stay, and nothing changes on Daraz: placed orders are still on their way.
      </ConfirmDialog>

      {error ? (
        <p className="p-4 text-sm text-rose-700">Couldn&apos;t load your purchases: {error}</p>
      ) : !tasks ? (
        <ul className="space-y-3 p-4">
          {[0, 1, 2].map((i) => (
            <li key={i} className="flex gap-3">
              <span className="size-11 animate-pulse rounded-xl bg-zinc-100" />
              <span className="flex-1 space-y-2 py-1">
                <span className="block h-3 w-3/4 animate-pulse rounded bg-zinc-100" />
                <span className="block h-3 w-1/2 animate-pulse rounded bg-zinc-100" />
              </span>
            </li>
          ))}
        </ul>
      ) : !tasks.length ? (
        <div className="px-6 py-10 text-center">
          <span className="mx-auto flex size-12 items-center justify-center rounded-2xl bg-brand-50 text-2xl">🛍️</span>
          <p className="mt-3 text-sm font-medium">No purchases yet</p>
          <p className="mt-1 text-xs text-zinc-500">Tell the assistant what you need and your orders show up here.</p>
        </div>
      ) : (
        <ul className={`divide-y divide-zinc-100 ${compact ? "max-h-[calc(100dvh-13rem)] overflow-y-auto" : ""}`}>
          {tasks.map((t) => {
            const p = t.selected_product;
            return (
              <li key={t.id}>
                <Link href={`/tasks/${t.id}`} className="group flex items-center gap-3 px-4 py-3 transition hover:bg-brand-50/40">
                  {p?.image ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={p.image} alt="" className="size-11 shrink-0 rounded-xl border border-zinc-100 bg-white object-contain" />
                  ) : (
                    <span className="flex size-11 shrink-0 items-center justify-center rounded-xl bg-zinc-100 text-lg">
                      {t.kind === "cancel" ? "↩️" : "🛒"}
                    </span>
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium group-hover:text-brand-700">{t.query}</p>
                    <p className="truncate text-xs text-zinc-500">
                      {siteName(t.site)}
                      {t.quantity > 1 ? ` · ×${t.quantity}` : ""}
                      {p?.price_text ? ` · ${p.price_text}` : ""} · {when(t.created_at)}
                    </p>
                    {WAITING.includes(t.status) && t.status_message && (
                      <p className="mt-0.5 line-clamp-2 text-xs text-amber-700">{t.status_message}</p>
                    )}
                  </div>
                  {t.can_cancel_order ? (
                    <OrderStatusMenu
                      taskId={t.id}
                      site={t.site}
                      product={p}
                      orderNumber={t.order_number}
                      onDone={refresh}
                    />
                  ) : (
                    <StatusBadge status={t.status} cancelled={t.kind === "cancel" || !!t.order_cancelled_at} />
                  )}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
