"use client";

import { useEffect, useState } from "react";
import { api, BROWSER_VIEW_URL, type ChromeAccount } from "@/lib/api";

export function ChromeAccountPicker() {
  const [data, setData] = useState<ChromeAccount | null>(null);
  const [choice, setChoice] = useState("");
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    api
      .chromeAccount()
      .then((d) => {
        setData(d);
        setChoice(d.email ?? "");
      })
      .catch((e) => setMessage({ ok: false, text: `Couldn't load: ${e.message}` }));
  }, []);

  async function save() {
    setSaving(true);
    setMessage(null);
    try {
      const d = await api.setChromeAccount(choice || null);
      setData(d);
      setChoice(d.email ?? "");
      setMessage({
        ok: true,
        text: d.email
          ? `Saved. The next task shops as ${d.email}, and your addresses now use this email.`
          : "Saved. The next task uses the agent's own browser profile.",
      });
    } catch (e) {
      setMessage({ ok: false, text: e instanceof Error ? e.message : String(e) });
    } finally {
      setSaving(false);
    }
  }

  if (!data) return message ? <Note {...message} /> : <p className="text-sm text-zinc-500">Loading…</p>;

  const changed = choice !== (data.email ?? "");
  const listed = data.profiles.some((p) => p.email === data.email);

  // The agent runs its own Chrome (Docker, or no CHROME_DEBUG_PORT): you sign in inside it.
  if (!data.uses_your_chrome) return <OwnBrowser data={data} onChange={setData} />;

  return (
    <section className="card space-y-5 p-6">
      <div>
        <h2 className="eyebrow">Shop as</h2>
        <p className="mt-1 text-xl font-semibold">{data.email ?? "No account (agent's own profile)"}</p>
        <p className="mt-1 text-xs text-zinc-500">Your saved addresses use this email too.</p>
        {data.email && !listed && (
          <p className="mt-1 text-xs text-amber-700">
            This account isn&apos;t signed in to your Chrome any more. Pick another one.
          </p>
        )}
      </div>

      <fieldset className="space-y-2">
        <legend className="eyebrow mb-2">Google accounts in your Chrome</legend>
        {data.profiles.length === 0 && (
          <p className="text-sm text-zinc-500">No Chrome profile is signed in to Google.</p>
        )}
        {data.profiles.map((p) => (
          <Option key={p.email} value={p.email} choice={choice} onPick={setChoice}>
            <span className="font-medium">{p.email}</span>
            <span className="text-zinc-500"> · Chrome profile &quot;{p.name}&quot;</span>
          </Option>
        ))}
        <Option value="" choice={choice} onPick={setChoice}>
          <span className="font-medium">None</span>
          <span className="text-zinc-500"> · use the agent&apos;s own browser profile</span>
        </Option>
      </fieldset>

      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={save}
          disabled={saving || !changed}
          className="btn-primary"
        >
          {saving ? "Saving…" : "Save"}
        </button>
        <span className="text-xs text-zinc-500">Applies from the next task; a running one keeps its account.</span>
      </div>
      {message && <Note {...message} />}
    </section>
  );
}

function OwnBrowser({ data, onChange }: { data: ChromeAccount; onChange: (d: ChromeAccount) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const open = data.signin_open;

  async function run(action: () => Promise<ChromeAccount>, viewer = false) {
    setBusy(true);
    setError(null);
    // Open the viewer tab on the click itself, or the browser blocks it as a popup.
    const tab = viewer && BROWSER_VIEW_URL ? window.open(BROWSER_VIEW_URL, "_blank") : null;
    try {
      onChange(await action());
    } catch (e) {
      tab?.close();
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const steps = [
    "Click Sign in to Daraz. The agent's browser opens on Daraz's sign-in page, in a new tab.",
    "Sign in there: Continue with Google, or your phone number and password.",
    "Come back here and click Done. The agent remembers you for every order.",
  ];
  return (
    <section className="card space-y-5 p-6">
      <div>
        <h2 className="eyebrow">Shop as</h2>
        <p className="mt-1 text-xl font-semibold">The agent&apos;s own browser</p>
        <p className="mt-1 text-sm text-zinc-500">
          The agent shops in its own Chrome, with whichever Daraz account you sign in to there. You
          do that once; it remembers you.
        </p>
      </div>
      <ol className="space-y-2.5 text-sm text-zinc-700">
        {steps.map((step, i) => (
          <li key={step} className="flex gap-3">
            <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-zinc-900 text-xs font-bold text-white">
              {i + 1}
            </span>
            <span className="pt-0.5">{step}</span>
          </li>
        ))}
      </ol>
      {open ? (
        <div className="space-y-3 rounded-xl bg-emerald-50 p-4 ring-1 ring-emerald-200">
          <p className="flex items-center gap-2 text-sm font-medium text-emerald-900">
            <span className="size-2 animate-pulse rounded-full bg-emerald-500" />
            The agent&apos;s browser is open on Daraz&apos;s sign-in page.
          </p>
          <div className="flex flex-wrap items-center gap-3">
            {BROWSER_VIEW_URL && (
              <a href={BROWSER_VIEW_URL} target="_blank" rel="noreferrer" className="btn-secondary">
                Show the browser ↗
              </a>
            )}
            <button
              type="button"
              disabled={busy}
              onClick={() => run(api.closeSigninBrowser)}
              className="btn-primary"
            >
              {busy ? "Closing…" : "Done, I'm signed in"}
            </button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            disabled={busy}
            onClick={() => run(api.openSigninBrowser, true)}
            className="btn-primary"
          >
            {busy ? "Opening…" : "Sign in to Daraz ↗"}
          </button>
          <span className="text-xs text-zinc-500">
            Or skip this: the first order asks you to sign in when Daraz needs it.
          </span>
        </div>
      )}
      {error && <Note ok={false} text={error} />}
      <p className="rounded-xl bg-zinc-50 px-3 py-2 text-xs text-zinc-600 ring-1 ring-zinc-200">
        Running the app without Docker? Set <code className="font-mono">CHROME_DEBUG_PORT=9222</code> for
        the backend to pick a Google account that&apos;s already signed in to your own Chrome here
        instead.
      </p>
    </section>
  );
}

function Option({
  value,
  choice,
  onPick,
  children,
}: {
  value: string;
  choice: string;
  onPick: (v: string) => void;
  children: React.ReactNode;
}) {
  return (
    <label
      className={`flex cursor-pointer items-center gap-3 rounded-xl border px-3.5 py-3 text-sm transition ${
        choice === value ? "border-brand-400 bg-brand-50/50 ring-4 ring-brand-500/10" : "border-zinc-200 hover:border-brand-200"
      }`}
    >
      <input
        type="radio"
        name="chrome-account"
        checked={choice === value}
        onChange={() => onPick(value)}
        className="accent-brand-500"
      />
      <span className="min-w-0 truncate">{children}</span>
    </label>
  );
}

function Note({ ok, text }: { ok: boolean; text: string }) {
  return (
    <p className={`rounded-xl px-3 py-2 text-sm ${ok ? "bg-emerald-50 text-emerald-800" : "bg-rose-50 text-rose-700"}`}>
      {text}
    </p>
  );
}
