// Moves `slot` to position `to` in a list of slot numbers. Returns a new list; an impossible move returns the list unchanged.
export function moveSlot(position: number[], slot: number, to: number): number[] {
  const from = position.indexOf(slot);
  if (from < 0 || to < 0 || to >= position.length || to === from) return position;
  const next = position.filter((s) => s !== slot);
  next.splice(to, 0, slot);
  return next;
}

// Display order of slots from their "Order" numbers; ties and blanks fall back to the slot number.
export function initialOrder(slots: number[], orderOf: (slot: number) => number): number[] {
  return [...slots].sort((a, b) => (orderOf(a) || a + 1) - (orderOf(b) || b + 1) || a - b);
}
