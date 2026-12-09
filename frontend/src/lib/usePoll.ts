"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** Fetch now, then every `intervalMs` until `isDone(data)` returns true. */
export function usePoll<T>(
  fetcher: () => Promise<T>,
  intervalMs: number,
  isDone: (data: T) => boolean = () => false,
) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fetcherRef = useRef(fetcher);
  const isDoneRef = useRef(isDone);

  useEffect(() => {
    fetcherRef.current = fetcher;
    isDoneRef.current = isDone;
  }, [fetcher, isDone]);

  const refresh = useCallback(async (): Promise<T | null> => {
    try {
      const next = await fetcherRef.current();
      setData(next);
      setError(null);
      return next;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return null;
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = async () => {
      const next = await refresh();
      if (cancelled || (next !== null && isDoneRef.current(next))) return;
      timer = setTimeout(tick, intervalMs);
    };
    tick();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [refresh, intervalMs]);

  return { data, error, refresh };
}
