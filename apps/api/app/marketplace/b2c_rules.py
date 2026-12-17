"""Rules for sending a seller payout by M-Pesa B2C. Pure functions: standard library only.

The money safety comes from these rules plus the database: the amount is always taken from the saved payout (never from the
request), only one live disbursement may exist per payout, and a result is trusted only when it matches what was requested."""
import re
import uuid
from decimal import Decimal, InvalidOperation

# Live states block another attempt. "failed" is the only state that allows a retry.
STATUSES = ("initiated", "accepted", "succeeded", "failed", "unknown", "needs_review")
BLOCKING = ("initiated", "accepted", "succeeded", "unknown", "needs_review")
PHONE_RE = re.compile(r"^(?:\+?254|0)?([71]\d{8})$")
RECEIPT_RE = re.compile(r"^[A-Z0-9]{8,12}$")


def normalize_phone(raw: object) -> str | None:
    """254712345678 form, or None when it is not a Kenyan mobile number."""
    m = PHONE_RE.match(str(raw or "").replace(" ", "").replace("-", ""))
    return "254" + m.group(1) if m else None


def amount_kes(net_minor: int) -> int | None:
    """B2C pays whole shillings only. Returns None when the payout has cents, which must then be paid by hand."""
    if net_minor <= 0 or net_minor % 100 != 0:
        return None
    return net_minor // 100


def new_originator_id() -> str:
    return str(uuid.uuid4())


def send_problem(*, enabled: bool, tenant_enabled: bool, payout_status: str, net_minor: int, confirm_minor: object, phone: str | None,
                 live_statuses: list[str], max_minor: int, sent_today_minor: int, daily_cap_minor: int) -> str | None:
    """Why this payout cannot be sent right now, in words for the shop, or None when it may go ahead."""
    if not enabled:
        return "Automatic M-Pesa payouts are not switched on for this platform."
    if not tenant_enabled:
        return "Automatic M-Pesa payouts are not switched on for this shop. Ask the platform team."
    if payout_status != "pending":
        return f"A payout that is {payout_status} cannot be sent."
    if confirm_minor != net_minor:
        return "The amount you confirmed does not match the payout."
    if amount_kes(net_minor) is None:
        return "This payout has cents, and M-Pesa sends whole shillings only. Pay it yourself and record the reference."
    if not phone:
        return "The seller needs a valid Kenyan mobile number before a payout can be sent."
    if any(s in BLOCKING for s in live_statuses):
        return "A payment for this payout is already in progress or finished. Check its status first."
    if net_minor > max_minor:
        return "This payout is above the limit for automatic sending. Pay it yourself and record the reference."
    if sent_today_minor + net_minor > daily_cap_minor:
        return "The daily limit for automatic payouts would be exceeded. Try again tomorrow or pay by hand."
    return None


def parse_result(payload: object) -> dict | None:
    """Reads Daraja's B2C result. None when it is not shaped like one."""
    res = payload.get("Result") if isinstance(payload, dict) else None
    if not isinstance(res, dict) or not res.get("OriginatorConversationID"):
        return None
    try:
        code = int(res.get("ResultCode"))
    except (TypeError, ValueError):
        return None
    params = {}
    rp = (res.get("ResultParameters") or {}).get("ResultParameter") if isinstance(res.get("ResultParameters"), dict) else None
    for item in rp if isinstance(rp, list) else []:
        if isinstance(item, dict) and "Key" in item:
            params[str(item["Key"])] = item.get("Value")
    amount_minor = None
    if params.get("TransactionAmount") is not None:
        try:
            amount_minor = int((Decimal(str(params["TransactionAmount"])) * 100).to_integral_value())
        except InvalidOperation:
            amount_minor = None
    receipt = str(params.get("TransactionReceipt") or res.get("TransactionID") or "").strip().upper()
    return {
        "originator": str(res["OriginatorConversationID"])[:64], "conversation": str(res.get("ConversationID") or "")[:64], "code": code,
        "desc": str(res.get("ResultDesc") or "")[:300], "receipt": receipt, "amount_minor": amount_minor,
    }


def result_status(requested_minor: int, parsed: dict) -> str:
    """succeeded | failed | needs_review. A success that does not match what we asked for is never accepted silently."""
    if parsed["code"] != 0:
        return "failed"
    if parsed["amount_minor"] != requested_minor or not RECEIPT_RE.match(parsed["receipt"] or ""):
        return "needs_review"
    return "succeeded"


def can_resolve(status: str) -> bool:
    """Only a payment we could not confirm either way may be settled by hand."""
    return status in ("unknown", "needs_review")
