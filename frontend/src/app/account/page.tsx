import { ChromeAccountPicker } from "@/components/ChromeAccountPicker";

export default function AccountPage() {
  return (
    <div className="mx-auto max-w-3xl">
      <h1 className="mb-1 text-2xl font-semibold tracking-tight">Account</h1>
      <p className="mb-6 text-sm text-zinc-500">
        The agent shops as one of the Google accounts signed in to your Chrome: it uses that
        profile&apos;s store logins, and picks this account when a store offers &quot;Continue with
        Google&quot;. It never types a password.
      </p>
      <ChromeAccountPicker />
    </div>
  );
}
