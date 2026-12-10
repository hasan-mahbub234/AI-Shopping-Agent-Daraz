/** A page's title with a short line under it. */
export function PageHeader({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="mb-6">
      <h1 className="text-3xl font-bold tracking-tight">
        {title}
      </h1>
      {children && <p className="mt-2 max-w-2xl text-sm leading-relaxed text-zinc-500">{children}</p>}
    </div>
  );
}
