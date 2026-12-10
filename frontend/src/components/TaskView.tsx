"use client";

import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";
import {
  api,
  PAYMENT_LABEL,
  siteName,
  TERMINAL,
  type AddressFields,
  type CheckoutSummary,
  type TaskDetail,
} from "@/lib/api";
import { usePoll } from "@/lib/usePoll";
import { ConfirmDialog } from "./ConfirmDialog";
import { OrderStatusMenu } from "./OrderStatusMenu";
import { StatusBadge } from "./StatusBadge";

const isFinished = (t: TaskDetail) => TERMINAL.includes(t.status);

export function TaskView({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const fetcher = useCallback(() => api.task(id), [id]);
  const {
    data: task,
    error,
    refresh,
  } = usePoll<TaskDetail>(fetcher, 2000, isFinished);
  // Docker's viewer of the agent's browser; none when it uses your Chrome on this desktop.
  const [viewer, setViewer] = useState<string | null>(null);
  useEffect(() => {
    api.chromeAccount().then((a) => setViewer(a.viewer_url), () => {});
  }, []);

  if (error && !task)
    return (
      <p className="text-sm text-rose-700">Couldn&apos;t load task: {error}</p>
    );
  if (!task) return <p className="text-sm text-zinc-500">Loading…</p>;

  const running =
    !TERMINAL.includes(task.status) && task.status !== "placing_order";

  return (
    <div className="space-y-6">
      <Link href="/" className="inline-flex items-center gap-1 text-sm font-medium text-zinc-500 transition hover:text-brand-600">
        ← Back to chat
      </Link>

      <header className="card flex flex-wrap items-start justify-between gap-3 p-5">
        <div className="flex min-w-0 items-center gap-4">
          <span className="flex size-12 shrink-0 items-center justify-center rounded-2xl bg-zinc-900 text-xl text-white shadow-md shadow-zinc-900/20">
            {task.kind === "cancel" ? "↩️" : "🛒"}
          </span>
          <div className="min-w-0">
            <h1 className="text-2xl font-bold tracking-tight">{task.query}</h1>
            <p className="mt-1 text-sm text-zinc-500">
              {siteName(task.site)} · qty {task.quantity}
              {task.max_price ? ` · max ${task.max_price} each` : ""}
              {task.notes ? ` · ${task.notes}` : ""}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {task.can_cancel_order ? (
            <OrderStatusMenu
              taskId={task.id}
              site={task.site}
              product={task.selected_product}
              orderNumber={task.order_number}
              onDone={refresh}
            />
          ) : (
            <StatusBadge
              status={task.status}
              cancelled={task.kind === "cancel" || !!task.order_cancelled_at}
            />
          )}
          {running && (
            <ActionButton
              id={task.id}
              action="cancel"
              label="Cancel"
              onDone={refresh}
              subtle
            />
          )}
        </div>
      </header>

      {task.status_message &&
        !["awaiting_approval", "needs_user"].includes(task.status) && (
          <p
            className={`rounded-2xl px-4 py-3 text-sm ring-1 ${
              task.status === "failed"
                ? "bg-rose-50 text-rose-800 ring-rose-100"
                : "bg-sky-50/70 text-sky-900 ring-sky-100"
            }`}
          >
            {task.status_message}
          </p>
        )}

      <RequestCard task={task} />

      {task.status === "needs_user" && (
        <section className="rounded-2xl bg-linear-to-br from-amber-50 to-orange-50 p-5 ring-1 ring-amber-200">
          <h2 className="font-semibold text-amber-900">
            Your turn in the browser window
          </h2>
          <p className="mt-1 text-sm text-amber-900">{task.status_message}</p>
          <p className="mt-1 text-xs text-amber-800">
            The agent continues by itself once it sees the page is clear, or you
            can tell it now.
          </p>
          <div className="mt-4 flex flex-wrap gap-2">
            {viewer && (
              <a href={viewer} target="_blank" rel="noreferrer" className="btn-primary">
                Open the agent&apos;s browser ↗
              </a>
            )}
            <ActionButton
              id={task.id}
              action="resume"
              label="I've done it, continue"
              onDone={refresh}
              subtle={!!viewer}
            />
          </div>
        </section>
      )}

      {task.status === "awaiting_approval" && (
        <ApprovalPanel task={task} onDone={refresh} />
      )}

      {task.status === "completed" &&
        task.kind === "buy" &&
        task.order_cancelled_at && (
          <p className="rounded-2xl bg-zinc-50 px-4 py-3 text-sm text-zinc-700 ring-1 ring-zinc-200">
            The agent cancelled this order on {siteName(task.site)} on{" "}
            {new Date(task.order_cancelled_at).toLocaleString()}.
          </p>
        )}

      {task.status === "completed" && (
        <section className="rounded-2xl bg-linear-to-br from-emerald-50 to-teal-50 p-5 ring-1 ring-emerald-200">
          <h2 className="text-lg font-semibold text-emerald-900">
            {task.kind === "cancel" ? "✓ Order cancelled" : "🎉 Order placed"}
            {task.order_number && (
              <span className="ml-2 font-normal text-emerald-800">
                #{task.order_number}
              </span>
            )}
          </h2>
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
            <section className="card p-5">
              <h2 className="eyebrow">Chosen product
              </h2>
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
                      <span className="text-zinc-500">
                        {" "}
                        · {task.selected_product.rating}
                      </span>
                    )}
                  </p>
                  <OptionList options={task.selected_product.extra?.options} />
                  {task.selected_product.reason && (
                    <p className="text-xs text-zinc-500">
                      Why: {task.selected_product.reason}
                    </p>
                  )}
                </div>
              </div>
            </section>
          )}

          {task.has_screenshot && (
            <section className="card p-5">
              <h2 className="eyebrow">Latest view of the browser
              </h2>
              <a
                href={api.screenshotUrl(task.id, task.updated_at)}
                target="_blank"
                rel="noreferrer"
              >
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
            <details className="card p-5">
              <summary className="eyebrow cursor-pointer">
                Search results ({task.candidates.length})
              </summary>
              <ol className="mt-3 space-y-2">
                {task.candidates.map((c) => (
                  <li
                    key={c.id}
                    className={`flex justify-between gap-3 text-sm ${
                      c.id === task.selected_product?.id
                        ? "font-medium"
                        : "text-zinc-600"
                    }`}
                  >
                    <a
                      href={c.url}
                      target="_blank"
                      rel="noreferrer"
                      className="line-clamp-1 hover:underline"
                    >
                      {c.id === task.selected_product?.id ? "✓ " : ""}
                      {c.sponsored ? "[Ad] " : ""}
                      {c.title}
                    </a>
                    <span className="shrink-0 tabular-nums">
                      {c.price_text ?? "—"}
                    </span>
                  </li>
                ))}
              </ol>
            </details>
          )}
        </div>

        <section className="card p-5">
          <h2 className="eyebrow">Activity</h2>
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
            {!task.events.length && (
              <li className="text-sm text-zinc-500">
                Waiting for the browser…
              </li>
            )}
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
    <section className="card grid gap-4 p-5 text-sm sm:grid-cols-3">
      <div className="sm:col-span-1">
        <h2 className="eyebrow">
          {task.input_type === "voice"
            ? "You said"
            : task.input_type === "image"
              ? "Your photo"
              : task.input_type === "chat"
                ? "From your chat"
                : "You asked"}
        </h2>
        {task.input_type === "voice" && (
          <p className="mt-1.5 italic">&ldquo;{task.transcript}&rdquo;</p>
        )}
        {task.input_type === "image" && (
          <div className="mt-1.5 flex gap-3">
            {task.has_image && (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={api.imageUrl(task.id)}
                alt="Your product photo"
                className="size-16 shrink-0 rounded-lg border border-zinc-100 object-cover"
              />
            )}
            <p className="text-zinc-600">{task.image_description}</p>
          </div>
        )}
        {task.input_type === "chat" && (
          <div className="mt-1.5 flex gap-3">
            {task.has_image && (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={api.imageUrl(task.id)}
                alt="Your product photo"
                className="size-16 shrink-0 rounded-lg border border-zinc-100 object-cover"
              />
            )}
            <p className="italic text-zinc-600">
              &ldquo;{task.transcript}&rdquo;
            </p>
          </div>
        )}
        {task.input_type === "text" && <p className="mt-1.5">{task.query}</p>}
        {task.input_type !== "text" && (
          <p className="mt-1.5 text-xs text-zinc-500">
            Searching for: {task.query}
          </p>
        )}
      </div>
      <div>
        <h2 className="eyebrow">
          Ship &amp; bill to
        </h2>
        <p className="mt-1.5">
          {formatAddress(task.shipping_address) ?? "Checkout's own address"}
        </p>
      </div>
      <div>
        <h2 className="eyebrow">
          Payment
        </h2>
        {pay ? (
          <>
            <p
              className={`mt-1.5 font-medium ${pay.method ? "text-emerald-700" : "text-amber-700"}`}
            >
              {pay.method
                ? (PAYMENT_LABEL[pay.method] ?? pay.method)
                : "No Cash on Delivery"}
            </p>
            <p className="text-xs text-zinc-500">{pay.note}</p>
          </>
        ) : (
          <p className="mt-1.5 text-zinc-500">
            Cash on Delivery, chosen at {siteName(task.site)} checkout.
          </p>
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

function ApprovalPanel({
  task,
  onDone,
}: {
  task: TaskDetail;
  onDone: () => void;
}) {
  const s: CheckoutSummary = task.checkout_summary ?? {};
  const left = useCountdown(task.approval_expires_at);
  return (
    <section className="card p-6 ring-2 ring-amber-300">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-xl font-bold">Approve this order?</h2>
        {left && (
          <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-semibold text-amber-700 tabular-nums ring-1 ring-amber-200">expires in {left}</span>
        )}
      </div>
      <p className="mt-1 text-sm text-zinc-600">
        The browser is on the checkout page. Check the screenshot below:
        everything in the cart will be ordered.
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
        <Row
          label="Ship to"
          value={s.shipping_address ?? formatAddress(task.shipping_address)}
        />
        <Row
          label="Pay with"
          value={
            task.payment?.method
              ? (PAYMENT_LABEL[task.payment.method] ?? task.payment.method)
              : (s.payment_method ?? "Not found")
          }
          strong={!!task.payment?.method}
        />
      </dl>

      {(!!s.issues?.length || s.ready_to_place === false) && (
        <ul className="mt-4 space-y-1 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-900 ring-1 ring-amber-100">
          {s.ready_to_place === false && (
            <li>
              The page doesn&apos;t look ready to order. You may need to finish
              it in the browser.
            </li>
          )}
          {s.issues?.map((i) => (
            <li key={i}>• {i}</li>
          ))}
        </ul>
      )}

      <div className="mt-5 flex flex-wrap gap-2">
        <ActionButton
          id={task.id}
          action="approve"
          label="Approve and place order"
          onDone={onDone}
          primary
          ask={{
            title: "Place this order now?",
            label: "Yes, place order",
            body: (
              <>
                <span className="block rounded-xl bg-zinc-50 px-3 py-2.5 ring-1 ring-zinc-200">
                  <span className="line-clamp-2 font-semibold text-zinc-900">
                    {task.selected_product?.title ?? task.query}
                  </span>
                  <span className="mt-1 flex justify-between gap-3 text-zinc-600">
                    <span>Total</span>
                    <span className="font-bold text-zinc-900">{s.total ?? task.selected_product?.price_text ?? "see checkout"}</span>
                  </span>
                  <span className="flex justify-between gap-3 text-zinc-600">
                    <span>Pay with</span>
                    <span className="font-medium text-zinc-900">Cash on Delivery</span>
                  </span>
                </span>
                <span className="mt-3 block">
                  The agent places the order on {siteName(task.site)} right away. This is a real purchase.
                </span>
              </>
            ),
          }}
        />
        <ActionButton
          id={task.id}
          action="reject"
          label="Reject"
          onDone={onDone}
          subtle
        />
      </div>
    </section>
  );
}

function Row({
  label,
  value,
  strong,
}: {
  label: string;
  value?: string | null;
  strong?: boolean;
}) {
  if (!value) return null;
  return (
    <>
      <dt className="text-zinc-500">{label}</dt>
      <dd className={strong ? "font-semibold text-zinc-900" : ""}>{value}</dd>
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
  ask,
}: {
  id: string;
  action: "approve" | "reject" | "cancel" | "resume";
  label: string;
  onDone: () => void;
  primary?: boolean;
  subtle?: boolean;
  /** Ask first in the app's own dialog. */
  ask?: { title: string; label: string; body: React.ReactNode };
}) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);

  async function run() {
    setBusy(true);
    setErr(null);
    try {
      await api.action(id, action);
      setAsking(false);
      onDone();
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const cls = primary
    ? "btn-success"
    : subtle
      ? "btn-secondary"
      : "btn-primary";
  return (
    <span className="inline-flex flex-col">
      <button
        type="button"
        disabled={busy}
        onClick={() => (ask ? setAsking(true) : run())}
        className={cls}
      >
        {busy && !asking ? "…" : label}
      </button>
      {err && !asking && <span className="mt-1 text-xs text-rose-700">{err}</span>}
      {ask && (
        <ConfirmDialog
          open={asking}
          tone="success"
          title={ask.title}
          confirmLabel={busy ? "Placing…" : ask.label}
          cancelLabel="Not yet"
          busy={busy}
          error={err}
          onConfirm={run}
          onClose={() => setAsking(false)}
        >
          {ask.body}
        </ConfirmDialog>
      )}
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
