"""Rules for changes the copilot may PROPOSE. The AI never chooses or runs an action: a person asks for one with explicit
values, sees a preview, and confirms. Pure functions, no framework.

Only two actions exist, both reversible: change a product's stock by a number of units, and hide a product (draft or archive).
Prices, orders, money, customers and publishing are deliberately out of reach."""
import uuid
from datetime import datetime, timedelta

TTL = timedelta(minutes=15)
MAX_DELTA = 100_000

ACTIONS: dict[str, dict] = {
    "adjust_stock": {"permission": "inventory:write", "about": "Add or remove units of one product's stock"},
    "set_product_status": {"permission": "catalog:write", "about": "Hide a product from the shop (back to draft, or archive it)"},
}
HIDE_STATUSES = ("draft", "archived")


def _uuid(v: object) -> str | None:
    try:
        return str(uuid.UUID(str(v)))
    except (ValueError, AttributeError, TypeError):
        return None


def validate_action(action: str, args: object) -> tuple[dict | None, str | None]:
    """(clean_args, None) or (None, message for the person)."""
    if action not in ACTIONS:
        return None, "That action is not available."
    if not isinstance(args, dict):
        return None, "The action details are missing."
    pid = _uuid(args.get("product_id"))
    if pid is None:
        return None, "Choose a product."
    if action == "adjust_stock":
        delta = args.get("delta")
        if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0 or abs(delta) > MAX_DELTA:
            return None, f"Enter a whole number of units other than zero, up to {MAX_DELTA}."
        variant = args.get("variant_id")
        vid = _uuid(variant) if variant not in (None, "") else None
        if variant not in (None, "") and vid is None:
            return None, "Choose a valid variant."
        reason = str(args.get("reason") or "").strip()[:200]
        clean = {"product_id": pid, "delta": delta, "reason": reason or "Copilot-proposed adjustment"}
        if vid:
            clean["variant_id"] = vid
        return clean, None
    status = args.get("status")
    if status not in HIDE_STATUSES:
        return None, "Choose draft or archived. Publishing is done from the product page."
    return {"product_id": pid, "status": status}, None


def expires_at(now: datetime) -> datetime:
    return now + TTL


def confirm_block_reason(status: str, expires: datetime, now: datetime, proposer: object, confirmer: object) -> str | None:
    if status == "executed":
        return "This change was already made."
    if status == "cancelled":
        return "This change was cancelled."
    if status != "proposed":
        return "This change can no longer be confirmed."
    if proposer != confirmer:
        return "Only the person who proposed this change can confirm it."
    if now >= expires:
        return "This proposal expired. Propose the change again."
    return None


# ---------- AI-suggested actions ----------
# The model only turns a sentence into a draft ("add 20 to Tomatoes"). It never supplies product ids: the server matches the
# name against this shop's own catalogue, the same validator as a hand-made proposal runs, and a person still sees the preview
# and confirms. If the name is not an exact or unique match, nothing is proposed and the person picks the product.
SUGGEST_ACTIONS = ("adjust_stock", "set_product_status", "none")


def validate_suggestion(obj: object) -> tuple[dict | None, str | None]:
    if not isinstance(obj, dict):
        return None, "The suggestion was not an object."
    action = obj.get("action")
    if action not in SUGGEST_ACTIONS:
        return None, "Unknown action."
    if action == "none":
        return {"action": "none"}, None
    name = " ".join(str(obj.get("product_name") or "").split())[:200]
    if not name:
        return None, "No product named."
    out: dict = {"action": action, "product_name": name}
    if action == "adjust_stock":
        d = obj.get("delta")
        if isinstance(d, bool) or not isinstance(d, int) or d == 0 or abs(d) > MAX_DELTA:
            return None, "Bad quantity."
        out["delta"] = d
        out["reason"] = " ".join(str(obj.get("reason") or "").split())[:200]
    else:
        if obj.get("status") not in HIDE_STATUSES:
            return None, "Bad status."
        out["status"] = obj["status"]
    return out, None


def match_product(name: str, products: list[tuple[str, str]]) -> tuple[str | None, list[tuple[str, str]]]:
    """products: [(id, name)]. Returns (id, []) for one exact (case-insensitive) match, else one unique substring match,
    else (None, candidates) with at most 5 candidates so the person can choose."""
    needle = name.strip().lower()
    if not needle:
        return None, []
    exact = [p for p in products if p[1].strip().lower() == needle]
    if len(exact) == 1:
        return exact[0][0], []
    pool = exact or [p for p in products if needle in p[1].lower() or p[1].lower() in needle]
    if len(pool) == 1 and not exact:
        return pool[0][0], []
    return None, sorted(pool, key=lambda p: p[1].lower())[:5]
