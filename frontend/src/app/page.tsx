import { Chat } from "@/components/Chat";
import { TaskList } from "@/components/TaskList";

export default function Home() {
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_21rem]">
      <section>
        <Chat />
      </section>
      <aside className="hidden lg:block">
        <TaskList title="Recent purchases" compact />
      </aside>
    </div>
  );
}
