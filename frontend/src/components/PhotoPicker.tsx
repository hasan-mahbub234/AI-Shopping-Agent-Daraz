"use client";

import { useEffect, useRef, useState } from "react";

const MAX_SIDE = 1280;

/** Shrink big phone photos before upload: faster, and plenty for product matching. */
export async function downscale(file: File): Promise<Blob> {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const ctx = canvas.getContext("2d");
  if (!ctx) return file;
  ctx.fillStyle = "#fff"; // transparent PNGs -> white background in JPEG
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return new Promise((resolve) =>
    canvas.toBlob((b) => resolve(b ?? file), "image/jpeg", 0.88),
  );
}

export function PhotoPicker({ onChange }: { onChange: (image: Blob | null) => void }) {
  const [preview, setPreview] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => () => void (preview && URL.revokeObjectURL(preview)), [preview]);

  async function pick(file: File | undefined) {
    setError(null);
    if (!file) return;
    if (!file.type.startsWith("image/")) {
      setError("That isn't an image.");
      return;
    }
    try {
      const blob = await downscale(file);
      setPreview(URL.createObjectURL(blob));
      onChange(blob);
    } catch {
      setError("Couldn't read that image. Try a JPEG or PNG.");
    }
  }

  function clear() {
    setPreview(null);
    onChange(null);
    if (input.current) input.current.value = "";
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        pick(e.dataTransfer.files[0]);
      }}
      className={`rounded-2xl border-2 border-dashed p-6 text-center transition ${
        dragging ? "border-brand-400 bg-brand-50" : "border-zinc-200 bg-zinc-50/60 hover:border-brand-300"
      }`}
    >
      <input
        ref={input}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={(e) => pick(e.target.files?.[0])}
        id="photo-input"
      />
      {preview ? (
        <>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={preview} alt="Your product photo" className="mx-auto max-h-56 rounded-lg object-contain" />
          <button type="button" onClick={clear} className="mt-3 text-sm text-zinc-600 underline">
            Use another photo
          </button>
        </>
      ) : (
        <label htmlFor="photo-input" className="block cursor-pointer">
          <span className="mx-auto flex size-14 items-center justify-center rounded-2xl bg-zinc-900 text-white shadow-lg shadow-zinc-900/20">
            <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="currentColor" strokeWidth={2} aria-hidden>
              <path d="M4 8h3l2-3h6l2 3h3v11H4z" strokeLinejoin="round" />
              <circle cx="12" cy="13" r="3.5" />
            </svg>
          </span>
          <span className="mt-3 block text-sm text-zinc-600">Drop a photo here or tap to choose</span>
          <span className="mt-1 block text-xs text-zinc-500">
            The agent looks for the same product, or the closest match
          </span>
        </label>
      )}
      {error && <p className="mt-3 text-sm text-rose-700">{error}</p>}
    </div>
  );
}
