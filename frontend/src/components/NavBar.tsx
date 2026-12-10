"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const svg = { viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 2, "aria-hidden": true } as const;

const LINKS = [
  {
    href: "/",
    label: "Chat",
    icon: (
      <svg {...svg} className="size-4">
        <path d="M4 5h16v11H9l-5 4z" strokeLinejoin="round" />
      </svg>
    ),
  },
  {
    href: "/quick",
    label: "Quick order",
    icon: (
      <svg {...svg} className="size-4">
        <path d="M13 3 5 14h6l-1 7 8-11h-6z" strokeLinejoin="round" />
      </svg>
    ),
  },
  {
    href: "/addresses",
    label: "Addresses",
    icon: (
      <svg {...svg} className="size-4">
        <path d="M12 21s-7-6.2-7-12a7 7 0 0 1 14 0c0 5.8-7 12-7 12z" strokeLinejoin="round" />
        <circle cx="12" cy="9" r="2.5" />
      </svg>
    ),
  },
  {
    href: "/account",
    label: "Account",
    icon: (
      <svg {...svg} className="size-4">
        <circle cx="12" cy="8" r="4" />
        <path d="M4 21a8 8 0 0 1 16 0" strokeLinecap="round" />
      </svg>
    ),
  },
];

export function NavBar() {
  return <NavBarView path={usePathname()} />;
}

/** The header; `path` null (before the page address is known) highlights no link. */
export function NavBarView({ path }: { path: string | null }) {
  const active = (href: string) =>
    path !== null && (href === "/" ? path === "/" || path.startsWith("/tasks") : path.startsWith(href));
  return (
    <header className="sticky top-0 z-20 border-b border-zinc-200/60 bg-white/75 backdrop-blur-xl">
      <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-3 sm:px-6">
        <Link href="/" className="flex shrink-0 items-center gap-2.5">
          <span className="flex size-9 items-center justify-center rounded-xl bg-zinc-900 text-white shadow-md shadow-zinc-900/20">
            <svg {...svg} className="size-5">
              <path d="M6 8h12l-1 12H7z" strokeLinejoin="round" />
              <path d="M9 8V7a3 3 0 0 1 6 0v1" strokeLinecap="round" />
            </svg>
          </span>
          <span className="hidden leading-tight sm:block">
            <span className="block text-[15px] font-bold tracking-tight">AI Shopping Agent</span>
            <span className="block text-xs text-zinc-500">Shops Daraz for you · Cash on Delivery</span>
          </span>
        </Link>
        <nav className="ml-auto flex gap-1 overflow-x-auto rounded-full border border-zinc-200/70 bg-zinc-50/80 p-1">
          {LINKS.map((l) => (
            <Link
              key={l.href}
              href={l.href}
              aria-current={active(l.href) ? "page" : undefined}
              className={`flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium transition ${
                active(l.href)
                  ? "bg-white text-brand-600 shadow-sm ring-1 ring-zinc-200/70"
                  : "text-zinc-600 hover:text-zinc-900"
              }`}
            >
              {l.icon}
              <span className={active(l.href) ? "" : "hidden md:inline"}>{l.label}</span>
            </Link>
          ))}
        </nav>
      </div>
    </header>
  );
}
