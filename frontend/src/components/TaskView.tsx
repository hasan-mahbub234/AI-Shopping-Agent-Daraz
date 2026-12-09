"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import {
  api,
  PAYMENT_LABEL,
  TERMINAL,
  type AddressFields,
  type CheckoutSummary,
  type TaskDetail,
} from "@/lib/api";
import { usePoll } from "@/lib/usePoll";
import { StatusBadge } from "./StatusBadge";

const isFinished = (t: TaskDetail) => TERMINAL.includes(t.status);

export function TaskView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const fetcher = useCallback(() => api.task(id), [id]);
  const { data: task, error, refresh } = usePoll<TaskDetail>(fetcher, 2000, isFinished);

  if (error && !task) return <p className="text-sm text-rose-700">Couldn&apos;t load task: {error}</p>;
  if (!task) return <p className="text-sm text-zinc-500">Loading…</p>;

  const running = !TERMINAL.includes(task.status) && task.status !== "placing_order";

  return (
    <div className="space-y-6">
      <Link href="/" className="text-sm text-zinc-500 hover:text-zinc-900">
        ← All purchases
      </Link>

      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-xl font-semibold tracking-tight">{task.query}</h1>
          <p className="mt-1 text-sm text-zinc-500">
            {task.site} · qty {task.quantity}
            {task.max_price ? ` · max ${task.max_price} each` : ""}
            {task.notes ? ` · ${task.notes}` : ""}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={task.status} />
          {running && <ActionButton id={task.id} action="cancel" label="Cancel" onDone={refresh} subtle />}
        </div>
      </header>

      {task.status_message && !["awaiting_approval", "needs_user"].includes(task.status) && (
        <p
          className={`rounded-xl px-4 py-3 text-sm ${
            task.status === "failed" ? "bg-rose-50 text-rose-800" : "bg-zinc-100 text-zinc-700"
          }`}
        >
          {task.status_message}
        </p>
      )}

      <RequestCard task={task} />

      {task.status === "needs_user" && (
        <section className="rounded-2xl border border-amber-300 bg-amber-50 p-5">
          <h2 className="font-semibold text-amber-900">Your turn in the browser window</h2>
          <p className="mt-1 text-sm text-amber-900">{task.status_message}</p>
          <p className="mt-1 text-xs text-amber-800">
            The agent continues by itself once it sees the page is clear, or you can tell it now.
          </p>
          <div className="mt-4">
            <ActionButton id={task.id} action="resume" label="I've done it, continue" onDone={refresh} />
          </div>
        </section>
      )}

      {task.status === "awaiting_approval" && (
        <ApprovalPanel task={task} onDone={refresh} />
      )}

      {task.status === "completed" && (
        <section className="rounded-2xl border border-emerald-200 bg-emerald-50 p-5">
          <h2 className="font-semibold text-emerald-900">Order placed</h2>
          {task.order_confirmation && (
            <pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap text-xs text-emerald-900">
              {task.order_confirmation}
            </pre>
          )}
        </section>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="space-y-6">
          {task.selected_product && (
            <section className="rounded-2xl border border-zinc-200 bg-white p-5">
              <h2 className="text-sm font-medium text-zinc-500">Chosen product</h2>
              <div className="mt-3 flex gap-4">
                {task.selected_product.image && (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img
                    src={task.selected_product.image}
                    alt=""
                    className="size-20 shrink-0 rounded-lg border border-zinc-100 object-contain"
                  />
                )}
                <div className="min-w-0 space-y-1">
                  <a
                    href={task.selected_product.url}
                    target="_blank"
                    rel="noreferrer"
                    className="line-clamp-3 text-sm font-medium hover:underline"
                  >
                    {task.selected_product.title}
                  </a>
                  <p className="text-sm">
                    {task.selected_product.price != null
                      ? task.selected_product.price.toFixed(2)
                      : (task.selected_product.price_text ?? "price n/a")}
                    {task.selected_product.rating && (
                      <span className="text-zinc-500"> · {task.selected_product.rating}</span>
                    )}
                  </p>
                  <OptionList options={task.selected_product.extra?.options} />
                  {task.selected_product.reason && (
                    <p className="text-xs text-zinc-500">Why: {task.selected_product.reason}</p>
                  )}
                </div>
              </div>
            </section>
          )}

          {task.has_screenshot && (
            <section className="rounded-2xl border border-zinc-200 bg-white p-5">
              <h2 className="text-sm font-medium text-zinc-500">Latest view of the browser</h2>
              <a href={api.screenshotUrl(task.id, task.updated_at)} target="_blank" rel="noreferrer">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={api.screenshotUrl(task.id, task.updated_at)}
                  alt="Browser screenshot"
                  className="mt-3 w-full rounded-lg border border-zinc-100"
                />
              </a>
            </section>
          )}

          {!!task.candidates?.length && (
            <details className="rounded-2xl border border-zinc-200 bg-white p-5">
              <summary className="cursor-pointer text-sm font-medium text-zinc-500">
                Search results ({task.candidates.length})
              </summary>
              <ol className="mt-3 space-y-2">
                {task.candidates.map((c) => (
                  <li
                    key={c.id}
                    className={`flex justify-between gap-3 text-sm ${
                      c.id === task.selected_product?.id ? "font-medium" : "text-zinc-600"
                    }`}
                  >
                    <a href={c.url} target="_blank" rel="noreferrer" className="line-clamp-1 hover:underline">
                      {c.id === task.selected_product?.id ? "✓ " : ""}
                      {c.sponsored ? "[Ad] " : ""}
                      {c.title}
                    </a>
                    <span className="shrink-0 tabular-nums">{c.price_text ?? "—"}</span>
                  </li>
                ))}
              </ol>
            </details>
          )}
        </div>

        <section className="rounded-2xl border border-zinc-200 bg-white p-5">
          <h2 className="text-sm font-medium text-zinc-500">Activity</h2>
          <ol className="mt-3 space-y-2.5">
            {task.events.map((e) => (
              <li key={e.id} className="flex gap-3 text-sm">
                <time className="shrink-0 tabular-nums text-xs leading-5 text-zinc-400">
                  {new Date(e.created_at).toLocaleTimeString()}
                </time>
                <span
                  className={`whitespace-pre-wrap break-words ${
                    e.level === "error"
                      ? "font-mono text-xs text-rose-700"
                      : e.level === "warning"
                        ? "text-amber-700"
                        : ""
                  }`}
                >
                  {e.message}
                </span>
              </li>
            ))}
            {!task.events.length && <li className="text-sm text-zinc-500">Waiting for the browser…</li>}
          </ol>
        </section>
      </div>
    </div>
  );
}

function formatAddress(a: AddressFields | null): string | null {
  if (!a) return null;
  return `${a.first_name} ${a.last_name}, ${a.line1}${a.line2 ? `, ${a.line2}` : ""}, ${a.city}, ${a.state} ${a.postal_code}, ${a.country}`;
}

function RequestCard({ task }: { task: TaskDetail }) {
  const pay = task.payment;
  if (task.input_type === "text" && !task.shipping_address && !pay) return null;
  return (
    <section className="grid gap-4 rounded-2xl border border-zinc-200 bg-white p-5 text-sm sm:grid-cols-3">
      <div className="sm:col-span-1">
        <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-500">
          {task.input_type === "voice"
            ? "You said"
            : task.input_type === "image"
              ? "Your photo"
              : task.input_type === "chat"
                ? "From your chat"
                : "You asked"}
        </h2>
        {task.input_type === "voice" && <p className="mt-1.5 italic">&ldquo;{task.transcript}&rdquo;</p>}
        {task.input_type === "image" && (
          <div className="mt-1.5 flex gap-3">
            {task.has_image && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={api.imageUrl(task.id)} alt="Your product photo" className="size-16 shrink-0 rounded-lg border border-zinc-100 object-cover" />
            )}
            <p className="text-zinc-600">{task.image_description}</p>
          </div>
        )}
        {task.input_type === "chat" && (
          <div className="mt-1.5 flex gap-3">
            {task.has_image && (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={api.imageUrl(task.id)} alt="Your product photo" className="size-16 shrink-0 rounded-lg border border-zinc-100 object-cover" />
            )}
            <p className="italic text-zinc-600">&ldquo;{task.transcript}&rdquo;</p>
          </div>
        )}
        {task.input_type === "text" && <p className="mt-1.5">{task.query}</p>}
        {task.input_type !== "text" && (
          <p className="mt-1.5 text-xs text-zinc-500">Searching for: {task.query}</p>
        )}
      </div>
      <div>
        <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-500">Ship &amp; bill to</h2>
        <p className="mt-1.5">{formatAddress(task.shipping_address) ?? "Checkout's own address"}</p>
      </div>
      <div>
        <h2 className="text-xs font-medium uppercase tracking-wide text-zinc-500">Payment</h2>
        {pay ? (
          <>
            <p className={`mt-1.5 font-medium ${pay.method ? "text-emerald-700" : "text-amber-700"}`}>
              {pay.method ? PAYMENT_LABEL[pay.method] : "No Google Pay or Stripe"}
            </p>
            <p className="text-xs text-zinc-500">{pay.note}</p>
          </>
        ) : (
          <p className="mt-1.5 text-zinc-500">Checked at checkout: Google Pay first, then Stripe.</p>
        )}
      </div>
    </section>
  );
}

function OptionList({ options }: { options: unknown }) {
  if (!options || typeof options !== "object") return null;
  const entries = Object.entries(options as Record<string, string>);
  if (!entries.length) return null;
  return (
    <p className="text-xs text-zinc-600">
      {entries.map(([k, v]) => `${k}: ${v}`).join(" · ")}
    </p>
  );
}

function ApprovalPanel({ task, onDone }: { task: TaskDetail; onDone: () => void }) {
  const s: CheckoutSummary = task.checkout_summary ?? {};
  const left = useCountdown(task.approval_expires_at);
  return (
    <section className="rounded-2xl border-2 border-amber-300 bg-white p-5 shadow-sm">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-lg font-semibold">Approve this order?</h2>
        {left && <span className="text-xs text-zinc-500">expires in {left}</span>}
      </div>
      <p className="mt-1 text-sm text-zinc-600">
        The browser is on the checkout page. Check the screenshot below: everything in the cart
        will be ordered.
      </p>

      <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm">
        {s.items?.map((it, i) => (
          <div key={i} className="contents">
            <dt className="text-zinc-500">Item {i + 1}</dt>
            <dd>
              {it.title}
              {it.quantity ? ` × ${it.quantity}` : ""}
              {it.price ? ` · ${it.price}` : ""}
            </dd>
          </div>
        ))}
        <Row label="Subtotal" value={s.subtotal} />
        <Row label="Shipping" value={s.shipping} />
        <Row label="Tax" value={s.tax} />
        <Row label="Total" value={s.total} strong />
        <Row label="Ship to" value={s.shipping_address ?? formatAddress(task.shipping_address)} />
        <Row
          label="Pay with"
          value={
            task.payment?.method
              ? `${PAYMENT_LABEL[task.payment.method]}${
                  task.payment.method === "google_pay" || task.payment.method === "stripe"
                    ? " (you confirm in its window)"
                    : ""
                }`
              : (s.payment_method ?? "Not found")
          }
          strong={!!task.payment?.method}
        />
      </dl>

      {(!!s.issues?.length || s.ready_to_place === false) && (
        <ul className="mt-4 space-y-1 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900">
          {s.ready_to_place === false && (
            <li>The page doesn&apos;t look ready to order. You may need to finish it in the browser.</li>
          )}
          {s.issues?.map((i) => (
            <li key={i}>• {i}</li>
          ))}
        </ul>
      )}

      <div className="mt-5 flex flex-wrap gap-2">
        <ActionButton id={task.id} action="approve" label="Approve and place order" onDone={onDone} primary />
        <ActionButton id={task.id} action="reject" label="Reject" onDone={onDone} subtle />
      </div>
    </section>
  );
}

function Row({ label, value, strong }: { label: string; value?: string | null; strong?: boolean }) {
  if (!value) return null;
  return (
    <>
      <dt className="text-zinc-500">{label}</dt>
      <dd className={strong ? "font-semibold" : ""}>{value}</dd>
    </>
  );
}

function ActionButton({
  id,
  action,
  label,
  onDone,
  primary,
  subtle,
}: {
  id: string;
  action: "approve" | "reject" | "cancel" | "resume";
  label: string;
  onDone: () => void;
  primary?: boolean;
  subtle?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const cls = primary
    ? "bg-emerald-600 text-white hover:bg-emerald-700"
    : subtle
      ? "border border-zinc-300 bg-white hover:border-zinc-500"
      : "bg-zinc-900 text-white hover:bg-zinc-700";
  return (
    <span className="inline-flex flex-col">
      <button
        type="button"
        disabled={busy}
        onClick={async () => {
          if (action === "approve" && !confirm("Place this order now? This spends real money.")) return;
          setBusy(true);
          setErr(null);
          try {
            await api.action(id, action);
            onDone();
          } catch (e) {
            setErr(e instanceof Error ? e.message : String(e));
          } finally {
            setBusy(false);
          }
        }}
        className={`rounded-lg px-4 py-2 text-sm font-medium transition disabled:opacity-50 ${cls}`}
      >
        {busy ? "…" : label}
      </button>
      {err && <span className="mt-1 text-xs text-rose-700">{err}</span>}
    </span>
  );
}

function useCountdown(iso: string | null): string | null {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);
  if (!iso) return null;
  const ms = new Date(iso).getTime() - now;
  if (ms <= 0) return "0:00";
  const m = Math.floor(ms / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  return `${m}:${String(s).padStart(2, "0")}`;
}
