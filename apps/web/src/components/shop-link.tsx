import Link from "next/link";
import type { ReactNode } from "react";

// Links inside the shop use the router; https links open as ordinary external links. The API only ever stores those two kinds.
export default function ShopLink({ href, children, style }: { href: string; children: ReactNode; style?: React.CSSProperties }) {
  return href.startsWith("https://")
    ? <a href={href} rel="noopener noreferrer" style={style}>{children}</a>
    : <Link href={href} style={style}>{children}</Link>;
}
