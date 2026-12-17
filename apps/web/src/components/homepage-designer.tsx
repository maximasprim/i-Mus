"use client";

import { useEffect, useState } from "react";
import { initialOrder, moveSlot } from "@/lib/reorder";

// Adds drag-and-drop (and up/down buttons) to the homepage section slots, and a live preview of what the form currently says.
// Progressive enhancement: the form works without this. It only rewrites the "Order" numbers and CSS order; it never moves DOM nodes
// that React owns, and the preview is built from plain text (no HTML is ever inserted).

type Sec = { slot: number; type: string; title: string; body: string; slugs: string; label: string };
type Preview = { headline: string; subline: string; button: string; sections: Sec[] };

const TYPE_LABEL: Record<string, string> = { all_products: "All products", featured_products: "Chosen products", banner: "Message bar", text: "Heading and text" };

function val(form: HTMLFormElement, name: string): string {
  const el = form.elements.namedItem(name);
  return el && "value" in el ? String((el as unknown as HTMLInputElement).value ?? "") : "";
}

function read(form: HTMLFormElement, n: number): Preview {
  const sections: Sec[] = [];
  for (let i = 0; i < n; i++) {
    const type = val(form, `sec_type_${i}`);
    if (!type) continue;
    sections.push({ slot: i, type, title: val(form, `sec_title_${i}`), body: val(form, `sec_body_${i}`), slugs: val(form, `sec_slugs_${i}`), label: val(form, `sec_label_${i}`) });
  }
  sections.sort((a, b) => (Number(val(form, `sec_order_${a.slot}`)) || a.slot + 1) - (Number(val(form, `sec_order_${b.slot}`)) || b.slot + 1) || a.slot - b.slot);
  return { headline: val(form, "hero_headline"), subline: val(form, "hero_subline"), button: val(form, "hero_button_label"), sections };
}

export default function HomepageDesigner({ formId, slots, accent, shopName }: { formId: string; slots: number; accent: string; shopName: string }) {
  const [pv, setPv] = useState<Preview | null>(null);

  useEffect(() => {
    const form = document.getElementById(formId) as HTMLFormElement | null;
    if (!form) return;
    const box = form.querySelector<HTMLElement>("[data-sections]");
    const fieldsets = Array.from(form.querySelectorAll<HTMLElement>("fieldset[data-slot]"));
    const refresh = () => setPv(read(form, slots));

    // position[k] = slot index shown at position k
    let position = initialOrder(fieldsets.map((f) => Number(f.dataset.slot)), (slot) => Number(val(form, `sec_order_${slot}`)));
    const apply = () => {
      position.forEach((slot, k) => {
        const input = form.elements.namedItem(`sec_order_${slot}`) as HTMLInputElement | null;
        if (input) input.value = String(k + 1);
        const fs = fieldsets.find((f) => Number(f.dataset.slot) === slot);
        if (fs) fs.style.order = String(k);
      });
      refresh();
    };
    const move = (slot: number, to: number) => {
      const next = moveSlot(position, slot, to);
      if (next === position) return;
      position = next;
      apply();
    };

    const cleanups: (() => void)[] = [];
    if (box) box.style.cssText += ";display:flex;flex-direction:column";
    for (const fs of fieldsets) {
      const slot = Number(fs.dataset.slot);
      const bar = fs.querySelector<HTMLElement>("[data-handle-bar]");
      if (!bar) continue;
      bar.hidden = false; // hidden when scripts are off
      const handle = bar.querySelector<HTMLElement>("[data-drag]");
      const up = bar.querySelector<HTMLButtonElement>("[data-up]");
      const down = bar.querySelector<HTMLButtonElement>("[data-down]");
      const onUp = () => move(slot, position.indexOf(slot) - 1);
      const onDown = () => move(slot, position.indexOf(slot) + 1);
      up?.addEventListener("click", onUp);
      down?.addEventListener("click", onDown);
      const onStart = (e: DragEvent) => { e.dataTransfer?.setData("text/plain", String(slot)); e.dataTransfer?.setDragImage(fs, 0, 0); };
      const onOver = (e: DragEvent) => e.preventDefault();
      const onDrop = (e: DragEvent) => {
        e.preventDefault();
        const from = Number(e.dataTransfer?.getData("text/plain"));
        if (Number.isInteger(from) && from !== slot) move(from, position.indexOf(slot));
      };
      handle?.addEventListener("dragstart", onStart as EventListener);
      fs.addEventListener("dragover", onOver as EventListener);
      fs.addEventListener("drop", onDrop as EventListener);
      cleanups.push(() => {
        up?.removeEventListener("click", onUp); down?.removeEventListener("click", onDown);
        handle?.removeEventListener("dragstart", onStart as EventListener);
        fs.removeEventListener("dragover", onOver as EventListener); fs.removeEventListener("drop", onDrop as EventListener);
      });
    }
    form.addEventListener("input", refresh);
    form.addEventListener("change", refresh);
    apply();
    return () => { cleanups.forEach((c) => c()); form.removeEventListener("input", refresh); form.removeEventListener("change", refresh); };
  }, [formId, slots]);

  if (!pv) return null;
  return (
    <aside aria-label="Live preview" style={{ border: "1px solid #d9d9d9", borderRadius: 8, padding: "1rem", margin: "1rem 0", background: "#fff" }}>
      <h2 style={{ fontSize: "1.1rem", marginTop: 0 }}>Preview (updates as you type; save to publish)</h2>
      <p style={{ fontWeight: 700, margin: "0 0 .5rem" }}>{shopName}</p>
      {pv.headline ? (
        <div style={{ background: accent, color: "#fff", textAlign: "center", padding: "1.5rem 1rem", borderRadius: 6, marginBottom: ".75rem" }}>
          <strong style={{ fontSize: "1.3rem" }}>{pv.headline}</strong>
          {pv.subline ? <div>{pv.subline}</div> : null}
          {pv.button ? <div style={{ display: "inline-block", background: "#fff", color: "#111", padding: ".3rem .8rem", borderRadius: 4, marginTop: ".5rem" }}>{pv.button}</div> : null}
        </div>
      ) : null}
      {pv.sections.length === 0 ? <p style={{ color: "#555" }}>No sections: the homepage will show all your products.</p> : null}
      {pv.sections.map((s) => (
        <div key={s.slot} style={{ marginBottom: ".75rem" }}>
          {s.type === "banner" ? (
            <div style={{ background: "#f3f4f6", borderRadius: 6, padding: ".6rem", textAlign: "center" }}>{s.body || "(message)"} {s.label ? <u>{s.label}</u> : null}</div>
          ) : (
            <>
              {s.title ? <strong>{s.title}</strong> : <em style={{ color: "#777" }}>({TYPE_LABEL[s.type]})</em>}
              {s.type === "text" ? <p style={{ margin: ".25rem 0", whiteSpace: "pre-line" }}>{s.body}</p> : (
                <div style={{ display: "flex", gap: ".4rem", marginTop: ".3rem" }}>
                  {Array.from({ length: s.type === "featured_products" ? Math.min(4, s.slugs.split(",").filter((x) => x.trim()).length || 1) : 4 }, (_, k) => (
                    <div key={k} style={{ flex: 1, height: 44, background: "#eceff1", borderRadius: 4 }} aria-hidden="true" />
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      ))}
    </aside>
  );
}
