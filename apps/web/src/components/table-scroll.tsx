import type { ReactNode } from "react";

/** Puts a wide table in a box that scrolls sideways on small screens. The label tells a screen reader what the box holds. */
export default function TableScroll({ label, children }: { label: string; children: ReactNode }) {
  return <div className="table-scroll" role="region" aria-label={label} tabIndex={0}>{children}</div>;
}
