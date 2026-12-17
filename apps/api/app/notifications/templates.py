def password_reset(link: str) -> tuple[str, str]:
    return (
        "Reset your password",
        f"Someone asked to reset the password for this account.\n\nTo choose a new password, open this link within 1 hour:\n{link}\n\n"
        "If you did not ask for this, ignore this email; your password has not changed.",
    )


def verify_email(link: str) -> tuple[str, str]:
    return (
        "Confirm your email address",
        f"Welcome. Please confirm your email address by opening this link within 3 days:\n{link}\n\nIf you did not create an account, ignore this email.",
    )


def subscription_reminder(store: str, plan: str, offset_days: int, status: str, link: str) -> tuple[str, str]:
    if offset_days == 0 and status == "past_due":
        head = f"The {plan} subscription for {store} has lapsed. The store keeps working for a short grace period, then it is cancelled."
        subject = f"Payment overdue for {store}"
    elif offset_days == 0:
        head = f"The {plan} subscription for {store} falls due today."
        subject = f"Subscription due today for {store}"
    else:
        head = f"The {plan} subscription for {store} falls due in {offset_days} day{'s' if offset_days != 1 else ''}."
        subject = f"Subscription due in {offset_days} day{'s' if offset_days != 1 else ''} for {store}"
    return subject, f"{head}\n\nPay by M-Pesa here:\n{link}\n"


def subscription_cancelled(store: str, plan: str, link: str) -> tuple[str, str]:
    return (
        f"Subscription cancelled for {store}",
        f"The {plan} subscription for {store} was cancelled because it was not paid. Your data is kept. To reactivate, pay here:\n{link}\n",
    )


def order_received(store: str, number: int, total: str, track_link: str) -> tuple[str, str]:
    return (
        f"Your order #{number} at {store}",
        f"Thank you. {store} received your order #{number} (total {total}).\n\nYou can follow it here:\n{track_link}\n\nThe shop will contact you about payment and delivery if anything is needed.",
    )


def sales_inquiry(name: str, email: str, message: str) -> tuple[str, str]:
    return ("New website inquiry", f"From: {name} <{email}>\n\n{message}\n")


def vendor_decision(store: str, status: str, note: str) -> tuple[str, str]:
    head = {"approved": "was approved. You can now list products.", "rejected": "was not approved.", "suspended": "has been suspended."}.get(status, f"is now {status}.")
    return (f"Your seller application at {store}", f"Your seller account at {store} {head}" + (f"\n\nNote from the shop: {note}" if note else "") + "\n")


def payout_paid(store: str, amount: str, reference: str, period: str) -> tuple[str, str]:
    return (f"Payout from {store}", f"{store} paid you {amount} for sales in {period}.\nPayment reference: {reference}\n")


def dispute_opened(store: str, number: int, reason: str) -> tuple[str, str]:
    return (f"A shopper reported a problem with order #{number}", f"A shopper at {store} reported a problem with order #{number}: {reason}.\nSign in to your seller page to read it and reply.\n")


def dispute_resolved(store: str, number: int, refund: bool, note: str) -> tuple[str, str]:
    head = "The shop decided to refund you. It will contact you about the refund." if refund else "The shop reviewed your report and decided no refund is due."
    return (f"Your report about order #{number} at {store}", f"{head}\n\nNote from the shop: {note}\n")


def shopper_password_reset(shop: str, link: str) -> tuple[str, str]:
    return (
        f"Reset your {shop} password",
        f"Someone asked to reset the password for your {shop} account.\n\nTo choose a new password, open this link within 1 hour:\n{link}\n\n"
        "If you did not ask for this, ignore this email; your password has not changed.",
    )


def order_shipped(store: str, number: int, carrier: str, tracking_number: str | None, tracking_url: str | None) -> tuple[str, str]:
    lines = [f"Good news: {store} has sent your order #{number} with {carrier}."]
    if tracking_number:
        lines.append(f"Tracking number: {tracking_number}")
    if tracking_url:
        lines.append(f"Follow the parcel: {tracking_url}")
    return (f"Your order #{number} from {store} is on its way", "\n".join(lines) + "\n")


def payment_reminder(store: str, number: int, total: str, hold_left: str, link: str) -> tuple[str, str]:
    return (
        f"Your order #{number} at {store} is waiting for payment",
        f"Hello,\n\nYou started order #{number} at {store} (total {total}) but it has not been paid yet. "
        f"We are keeping your items for about {hold_left}; after that the order is cancelled and the items go back on sale.\n\n"
        f"Open your order to pay:\n{link}\n\nUse the tracking code from your first email about this order. "
        "If you already paid, or no longer want it, you can ignore this message.",
    )
