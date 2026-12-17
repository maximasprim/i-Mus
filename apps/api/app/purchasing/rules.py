"""Pure purchase-order rules: lifecycle, line validation, receiving and totals. No database here."""

STATES = ("draft", "ordered", "partially_received", "received", "cancelled", "closed")

TRANSITIONS: dict[str, frozenset[str]] = {
    "draft": frozenset({"ordered", "cancelled"}),
    "ordered": frozenset({"cancelled"}),  # receiving moves it on; it is not a manual transition
    "partially_received": frozenset({"closed"}),  # stop waiting for the rest of a short delivery
    "received": frozenset(),
    "cancelled": frozenset(),
    "closed": frozenset(),
}
assert set(TRANSITIONS) == set(STATES)

MAX_LINES = 100
MAX_QTY = 1_000_000
MAX_COST_MINOR = 100_000_000


def can_transition(current: str, to: str) -> str | None:
    """None when allowed; otherwise a message for the user."""
    if to not in STATES:
        return f"Unknown status '{to}'."
    if to not in TRANSITIONS[current]:
        return f"A purchase order that is {current.replace('_', ' ')} cannot become {to.replace('_', ' ')}."
    return None


def line_problem(quantity: object, unit_cost_minor: object) -> str | None:
    for name, v, hi, lo in (("Quantity", quantity, MAX_QTY, 1), ("Unit cost", unit_cost_minor, MAX_COST_MINOR, 0)):
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            return f"{name} must be a whole number between {lo} and {hi:,}."
    return None


def lines_problem(lines: list[dict]) -> str | None:
    """lines: [{product_id, variant_id, quantity, unit_cost_minor}]. The same product/variant may appear only once."""
    if not lines:
        return "Add at least one product."
    if len(lines) > MAX_LINES:
        return f"A purchase order can have at most {MAX_LINES} lines."
    seen: set[tuple] = set()
    for ln in lines:
        p = line_problem(ln["quantity"], ln["unit_cost_minor"])
        if p:
            return p
        key = (ln["product_id"], ln.get("variant_id"))
        if key in seen:
            return "Each product (and size/colour) can appear only once. Combine the quantities."
        seen.add(key)
    return None


def total_cost(lines: list[dict]) -> int:
    return sum(ln["quantity"] * ln["unit_cost_minor"] for ln in lines)


def receive_problem(ordered: int, received: int, now_receiving: object) -> str | None:
    if isinstance(now_receiving, bool) or not isinstance(now_receiving, int) or now_receiving < 1:
        return "Enter how many units arrived (at least 1)."
    if received + now_receiving > ordered:
        left = ordered - received
        return f"Only {left} more {'unit is' if left == 1 else 'units are'} expected on this line."
    return None


def status_after_receipt(lines: list[dict]) -> str:
    """lines: [{quantity, received}] -> 'received' when every unit arrived, else 'partially_received'."""
    return "received" if all(ln["received"] >= ln["quantity"] for ln in lines) else "partially_received"


def can_receive(status: str) -> str | None:
    if status in ("ordered", "partially_received"):
        return None
    if status == "draft":
        return "Mark the purchase order as ordered before receiving stock."
    return f"A purchase order that is {status.replace('_', ' ')} cannot receive stock."


def can_edit(status: str) -> bool:
    return status == "draft"
