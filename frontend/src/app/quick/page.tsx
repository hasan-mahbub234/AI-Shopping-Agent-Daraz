import { NewTaskForm } from "@/components/NewTaskForm";
import { PageHeader } from "@/components/PageHeader";
import { TaskList } from "@/components/TaskList";

export default function QuickForm() {
  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,27rem)_1fr]">
      <section>
        <PageHeader title="Quick order">
          Already know exactly what you want? Fill this in and the agent starts right away, no
          questions asked.
        </PageHeader>
        <NewTaskForm />
      </section>
      <section className="lg:pt-[5.25rem]">
        <TaskList title="Recent purchases" />
      </section>
    </div>
  );
}
