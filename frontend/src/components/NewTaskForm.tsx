"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, type Address, type Site } from "@/lib/api";
import { PhotoPicker } from "./PhotoPicker";
import { VoiceRecorder } from "./VoiceRecorder";

const input =
  "field";

type Mode = "text" | "voice" | "image";
const MODES: { key: Mode; label: string }[] = [
  { key: "text", label: "Type" },
  { key: "voice", label: "Speak" },
  { key: "image", label: "Photo" },
];

export function NewTaskForm() {
  const router = useRouter();
  const [mode, setMode] = useState<Mode>("text");
  const [addresses, setAddresses] = useState<Address[]>([]);
  const [sites, setSites] = useState<Site[]>([]);
  const [site, setSite] = useState("daraz");
  const [addressId, setAddressId] = useState("");
  const [query, setQuery] = useState("");
  const [notes, setNotes] = useState("");
  const [quantity, setQuantity] = useState(1);
  const [maxPrice, setMaxPrice] = useState("");
  const [audio, setAudio] = useState<Blob | null>(null);
  const [image, setImage] = useState<Blob | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api
      .sites()
      .then(setSites)
      .catch((e) => setError(`Backend not reachable: ${e.message}`));
    api
      .addresses()
      .then((list) => {
        setAddresses(list);
        setAddressId(list.find((a) => a.is_default)?.id ?? list[0]?.id ?? "");
      })
      .catch(() => {});
  }, []);

  const ready =
    mode === "text" ? query.trim().length >= 2 : mode === "voice" ? !!audio : !!image;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!ready) return;
    setBusy(true);
    setError(null);
    const common = {
      site,
      max_price: maxPrice ? Number(maxPrice) : null,
      address_id: addressId || null,
    };
    try {
      const task =
        mode === "text"
          ? await api.create({ ...common, query, quantity, notes: notes || null })
          : mode === "voice"
            ? // Quantity left empty on purpose: what you say ("two of…") wins.
              await api.createFromVoice(audio!, { ...common, quantity: quantity > 1 ? quantity : null })
            : await api.createFromImage(image!, { ...common, quantity, notes: notes || null });
      router.push(`/tasks/${task.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="card space-y-5 p-6">
      <div role="tablist" aria-label="How to ask" className="grid grid-cols-3 gap-1 rounded-xl bg-zinc-100/80 p-1">
        {MODES.map((m) => (
          <button
            key={m.key}
            type="button"
            role="tab"
            aria-selected={mode === m.key}
            onClick={() => {
              setMode(m.key);
              setError(null);
            }}
            className={`rounded-lg px-3 py-2 text-sm font-medium transition ${
              mode === m.key ? "bg-white text-brand-600 shadow-sm ring-1 ring-zinc-200/70" : "text-zinc-600 hover:text-zinc-900"
            }`}
          >
            {m.label}
          </button>
        ))}
      </div>

      {mode === "text" && (
        <div>
          <label htmlFor="query" className="mb-1.5 block text-sm font-medium">
            What should I buy?
          </label>
          <input
            id="query"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="e.g. Xiaomi Redmi Buds 6 Active"
            className={input}
          />
        </div>
      )}
      {mode === "voice" && <VoiceRecorder onChange={setAudio} />}
      {mode === "image" && <PhotoPicker onChange={setImage} />}

      {sites.length > 1 && (
        <div>
          <label htmlFor="store" className="mb-1.5 block text-sm font-medium">
            Store
          </label>
          <select id="store" value={site} onChange={(e) => setSite(e.target.value)} className={input}>
            {sites.map((s) => (
              <option key={s.key} value={s.key}>
                {s.name}
              </option>
            ))}
          </select>
        </div>
      )}


      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor="qty" className="mb-1.5 block text-sm font-medium">
            Quantity
          </label>
          <input
            id="qty"
            type="number"
            min={1}
            max={20}
            value={quantity}
            onChange={(e) => setQuantity(Number(e.target.value) || 1)}
            className={input}
          />
        </div>
        <div>
          <label htmlFor="max" className="mb-1.5 block text-sm font-medium">
            Max price each <span className="font-normal text-zinc-500">(optional)</span>
          </label>
          <input
            id="max"
            type="number"
            min={0}
            step="0.01"
            value={maxPrice}
            onChange={(e) => setMaxPrice(e.target.value)}
            placeholder="e.g. 2000 (৳)"
            className={input}
          />
        </div>
      </div>

      {mode !== "voice" && (
        <div>
          <label htmlFor="notes" className="mb-1.5 block text-sm font-medium">
            Details <span className="font-normal text-zinc-500">(size, color, model…)</span>
          </label>
          <input
            id="notes"
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder={mode === "image" ? "e.g. same but in blue" : "e.g. black, 128GB"}
            className={input}
          />
        </div>
      )}

      <div>
        <div className="mb-1.5 flex items-baseline justify-between">
          <label htmlFor="address" className="block text-sm font-medium">
            Ship &amp; bill to
          </label>
          <Link href="/addresses" className="text-xs font-medium text-brand-600 hover:text-brand-700">
            Manage addresses
          </Link>
        </div>
        {addresses.length ? (
          <select
            id="address"
            value={addressId}
            onChange={(e) => setAddressId(e.target.value)}
            className={input}
          >
            {addresses.map((a) => (
              <option key={a.id} value={a.id}>
                {a.label}: {a.first_name} {a.last_name}, {a.line1}, {a.city}
              </option>
            ))}
          </select>
        ) : (
          <p className="text-sm text-zinc-500">
            No saved address. <Link href="/addresses" className="font-medium text-brand-600 hover:underline">Add one</Link> so the
            agent can fill checkout for you.
          </p>
        )}
      </div>

      {error && <p className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700 ring-1 ring-rose-100">{error}</p>}

      <button
        type="submit"
        disabled={busy || !ready}
        className="btn-primary w-full py-3"
      >
        {busy
          ? mode === "voice"
            ? "Listening to your request…"
            : mode === "image"
              ? "Looking at your photo…"
              : "Starting…"
          : "Find it and get it ready to buy"}
      </button>
      <p className="text-center text-xs text-zinc-500">
        Nothing is ordered until you approve it on the next screen.
      </p>
    </form>
  );
}
