import { Chat } from "@/components/Chat";
import { TaskList } from "@/components/TaskList";

export default function Home() {
  return (
    <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <section>
        <Chat />
      </section>
      <section className="hidden lg:block">
        <h2 className="mb-3 text-sm font-medium text-zinc-500">Recent purchases</h2>
        <TaskList />
      </section>
    </div>
  );
}
