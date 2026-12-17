"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

/** Re-reads the order every few seconds while we wait for M-Pesa, and stops after a few minutes. */
export default function AutoRefresh({ everyMs = 4000, maxMs = 180000 }: { everyMs?: number; maxMs?: number }) {
  const router = useRouter();
  useEffect(() => {
    const started = Date.now();
    const id = setInterval(() => {
      if (Date.now() - started > maxMs) clearInterval(id);
      else router.refresh();
    }, everyMs);
    return () => clearInterval(id);
  }, [router, everyMs, maxMs]);
  return null;
}
