import { Suspense } from "react";
import { TaskView } from "@/components/TaskView";

export default function TaskPage({ params }: PageProps<"/tasks/[id]">) {
  return (
    <Suspense fallback={<p className="text-sm text-zinc-500">Loading…</p>}>
      <TaskView params={params} />
    </Suspense>
  );
}
