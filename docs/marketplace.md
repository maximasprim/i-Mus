# Marketplace (slice 1)

## What exists
- A shop on a plan with the `marketplace` feature (seeded: scale) can accept seller applications at `/sell` on its storefront.
- Staff (`vendors:read` / `vendors:write`; owner, store admin and store manager) approve, reject, suspend or reactivate sellers and set each seller's commission (basis points, 0 to 5000; default 1000 = 10%).
- Products can be assigned to an approved seller. A seller's products are hidden from the storefront, from checkout and from the shopper assistant while the seller is not approved.
- Public pages: `GET /storefront/vendors`, `GET /storefront/vendors/{slug}`. Applications are rate limited per address and per shop.
- Tables: `vendors` (migration 0022, row-level security), `products.vendor_id`.

## What does not exist yet, and why
- **Parent and child orders, per-seller fulfilment, statements, settlements, disputes, seller dashboards, seller logins, document review.** The commission is recorded but nothing is charged, split or paid out.
- **Why money is last:** collecting a customer's payment does not by itself permit a platform to hold it and pay sellers. Before building settlements, decide with a lawyer and your payment provider how funds flow (for example a provider that supports split payments or sub-merchants, or each seller being paid directly). Commission, SaaS subscription charges, payment processing fees, refunds and seller settlements must stay separate ledger concepts. The existing ledger has only `sale` and `refund`; settlements and commissions need new entry kinds designed with that arrangement.
- Plan gating only. A per-shop override by a superadmin is not built.

## Open decisions
- Who owns a refund of a multi-seller order, and whether commission is returned.
- Whether sellers get their own logins (a new role and portal) or the shop's staff manage listings for them.

## Slice 2 (seller statements, payouts, logins, order problems)
The arrangement chosen: the shop collects customer payments and pays sellers itself. The platform records what is owed (statements, payouts with a payment reference) and never moves seller money. Sellers sign in with a read-mostly `vendor` role. Shopper reports are handled by seller reply then shop decision. Still open: splitting an order per seller, automatic M-Pesa B2C payouts, sellers managing their own products, vendor document review. See docs/status.md.

Slice 3 adds the parent and child order model (order_parts), seller fulfilment, seller logins that can add and edit their own draft products, shopper reports, and a seller performance report. Seller verification documents are still not built.

Seller verification documents are now built (see docs/status.md). Verification is informational and not enforced.


## Automatic payouts (M-Pesa B2C) — optional, off by default, untested against Safaricom
Switches: `MPESA_B2C_ENABLED` (platform) AND `PUT /admin/tenants/{id}/b2c {"enabled": true}` (platform superadmin, per shop). Needs `MPESA_B2C_SHORTCODE`, `MPESA_INITIATOR_NAME`, `MPESA_SECURITY_CREDENTIAL` (the initiator password encrypted with Safaricom's certificate, produced by you) and Safaricom approval for B2C.
Safeguards: the amount comes from the saved payout, the person must type it to confirm; whole shillings only; per-payout cap and per-shop daily cap; the seller must be approved (and verified, if the shop requires it) with a Kenyan mobile number; one live attempt per payout (database partial unique index) and a unique OriginatorConversationID; the attempt is saved before Safaricom is called; callbacks need a per-shop secret (derived from `MPESA_CALLBACK_SECRET` + ":b2c") and optionally an IP allowlist; a result is accepted only if amount and receipt match, otherwise it goes to `needs_review`; a timeout or unclear network failure becomes `unknown` and blocks a retry until a person checks the M-Pesa statement and settles it. Cancel and manual "mark paid" are blocked while an attempt is live. Every step is audited.
Important: STK payments settle to the platform's shortcode today, so B2C pays from the platform's B2C float. Finance and legal must decide how shop funds reach that float before switching any shop on. Compute the callback secret with `hmac_sha256(MPESA_CALLBACK_SECRET + ":b2c", "mpesa-callback:<tenant_id>")` (first 40 hex characters).
