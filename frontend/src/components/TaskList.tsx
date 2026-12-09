"use client";

import Link from "next/link";
import { useState } from "react";
import { api, TERMINAL, type TaskStatus } from "@/lib/api";
import { usePoll } from "@/lib/usePoll";
import { StatusBadge } from "./StatusBadge";

// Show why these are stuck: waiting for the browser, for your approval, or for you.
const WAITING: TaskStatus[] = ["queued", "awaiting_approval", "needs_user"];

export function TaskList() {
  const { data: tasks, error, refresh } = usePoll(api.tasks, 3000);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  if (error)
    return (
      <p className="text-sm text-rose-700">Couldn&apos;t load tasks: {error}</p>
    );
  if (!tasks) return <p className="text-sm text-zinc-500">Loading…</p>;
  if (!tasks.length)
    return (
      <p className="rounded-2xl border border-dashed border-zinc-300 p-8 text-center text-sm text-zinc-500">
        No purchases yet.
      </p>
    );

  const finished = tasks.filter((t) => TERMINAL.includes(t.status)).length;

  async function deleteHistory() {
    if (
      !confirm(
        `Delete ${finished} finished order${finished === 1 ? "" : "s"} from the history? ` +
          "This only removes them from this app; nothing changes on the stores.",
      )
    )
      return;
    setDeleting(true);
    setDeleteError(null);
    try {
      await api.deleteHistory();
      await refresh();
    } catch (e) {
      setDeleteError(e instanceof Error ? e.message : String(e));
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="space-y-2">
      {finished > 0 && (
        <div className="flex items-center justify-end gap-2">
          {deleteError && (
            <span className="text-xs text-rose-700">{deleteError}</span>
          )}
          <button
            type="button"
            onClick={deleteHistory}
            disabled={deleting}
            className="rounded-md px-2.5 py-1 text-xs font-medium text-rose-700 transition hover:bg-rose-50 disabled:opacity-50"
          >
            {deleting ? "Deleting…" : "Delete history"}
          </button>
        </div>
      )}
      <ul className="divide-y divide-zinc-100 overflow-hidden rounded-2xl border border-zinc-200 bg-white">
        {tasks.map((t) => (
          <li key={t.id}>
            <Link
              href={`/tasks/${t.id}`}
              className="flex items-center gap-3 px-4 py-3 hover:bg-zinc-50"
            >
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{t.query}</p>
                <p className="truncate text-xs text-zinc-500">
                  {t.site} · qty {t.quantity}
                  {t.selected_product?.price_text
                    ? ` · ${t.selected_product.price_text}`
                    : ""}{" "}
                  · {new Date(t.created_at).toLocaleString()}
                </p>
                {WAITING.includes(t.status) && t.status_message && (
                  <p className="mt-0.5 line-clamp-2 text-xs text-amber-700">
                    {t.status_message}
                  </p>
                )}
              </div>
              <StatusBadge status={t.status} />
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
