import { NewTaskForm } from "@/components/NewTaskForm";
import { TaskList } from "@/components/TaskList";

export default function QuickForm() {
  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,26rem)_1fr]">
      <section>
        <h1 className="mb-1 text-2xl font-semibold tracking-tight">Quick form</h1>
        <p className="mb-5 text-sm text-zinc-500">
          Already know exactly what you want? Fill this in and the agent starts right away, no
          questions asked.
        </p>
        <NewTaskForm />
      </section>
      <section>
        <h2 className="mb-3 text-sm font-medium text-zinc-500">Recent purchases</h2>
        <TaskList />
      </section>
    </div>
  );
}
