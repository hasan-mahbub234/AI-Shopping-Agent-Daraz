import type { TaskStatus } from "@/lib/api";

const STYLES: Record<TaskStatus, { label: string; cls: string }> = {
  queued: { label: "Queued", cls: "bg-zinc-100 text-zinc-700" },
  searching: { label: "Searching", cls: "bg-sky-50 text-sky-700" },
  selecting: { label: "Choosing", cls: "bg-sky-50 text-sky-700" },
  adding_to_cart: { label: "Adding to cart", cls: "bg-sky-50 text-sky-700" },
  checkout: { label: "At checkout", cls: "bg-sky-50 text-sky-700" },
  filling_details: { label: "Filling details", cls: "bg-sky-50 text-sky-700" },
  awaiting_approval: { label: "Needs approval", cls: "bg-amber-100 text-amber-800" },
  placing_order: { label: "Placing order", cls: "bg-violet-50 text-violet-700" },
  needs_user: { label: "Needs you", cls: "bg-amber-100 text-amber-800" },
  completed: { label: "Ordered", cls: "bg-emerald-50 text-emerald-700" },
  rejected: { label: "Rejected", cls: "bg-zinc-100 text-zinc-600" },
  cancelled: { label: "Cancelled", cls: "bg-zinc-100 text-zinc-600" },
  failed: { label: "Failed", cls: "bg-rose-50 text-rose-700" },
};

const ACTIVE: TaskStatus[] = [
  "searching",
  "selecting",
  "adding_to_cart",
  "checkout",
  "filling_details",
  "placing_order",
];

export function StatusBadge({ status }: { status: TaskStatus }) {
  const s = STYLES[status];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${s.cls}`}
    >
      {ACTIVE.includes(status) && (
        <span className="size-1.5 animate-pulse rounded-full bg-current" aria-hidden />
      )}
      {s.label}
    </span>
  );
}
