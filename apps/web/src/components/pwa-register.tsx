"use client";

import { useEffect } from "react";

/** Registers the storefront's service worker (offline page and fast app shell). Silent if the browser does not support it. */
export default function PwaRegister() {
  useEffect(() => {
    if (!("serviceWorker" in navigator) || process.env.NODE_ENV !== "production") return;
    navigator.serviceWorker.register("/sw.js", { scope: "/" }).catch(() => {});
  }, []);
  return null;
}
