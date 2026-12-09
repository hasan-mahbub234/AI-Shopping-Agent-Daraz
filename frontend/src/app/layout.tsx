import type { Metadata } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import Link from "next/link";
import "./globals.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "AI Shopping Agent",
  description: "Find and buy products on Amazon, Etsy, ClearLidz and Daraz with an AI agent",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en"
      className={`${geistSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <body className="flex min-h-full flex-col font-sans">
        <header className="border-b border-zinc-200 bg-white">
          <div className="mx-auto flex max-w-6xl items-center gap-2 px-6 py-3">
            <Link href="/" className="font-semibold tracking-tight">
              AI Shopping Agent
            </Link>
            <nav className="ml-auto flex gap-5 text-sm text-zinc-600">
              <Link href="/" className="hover:text-zinc-900">
                Chat
              </Link>
              <Link href="/quick" className="hover:text-zinc-900">
                Quick form
              </Link>
              <Link href="/addresses" className="hover:text-zinc-900">
                Addresses
              </Link>
              <Link href="/account" className="hover:text-zinc-900">
                Account
              </Link>
            </nav>
          </div>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-6 py-8">{children}</main>
      </body>
    </html>
  );
}
