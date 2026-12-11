# W7: Pay orders with the wallet

## Enablement

Wallet order payment is disabled by default. Set `FEATURE_WALLET=true` and `FEATURE_WALLET_PAY_ORDERS=true` in the payments and wallet environments to expose it. The customer checkout shows the full-wallet option only when the wallet API responds and the spendable customer balance covers the entire order. Otherwise, the existing gateway flow remains available as before. Mixed wallet and gateway payment is outside W7.

The wallet hold expires at the order's existing `payment_expires_at`; no new expiry value is invented. Orders without a payment expiry cannot start wallet payment and keep the gateway option.

## Payment lifecycle

The customer starts through the existing authenticated `POST /pay` route with `gateway_code="wallet"`. Payments verifies the order owner and amount, writes a `Payment` row with `gateway_code="wallet"`, and requests an idempotent customer hold. It then uses the existing Orders `mark-paid` route. A 200 captures the hold; a 409 releases it. A timeout keeps the hold and marks the payment for reconciliation.

The internal payments route `POST /internal/wallet/pay-order` follows the same lifecycle and is protected by `X-Internal-Token`. The gateway callback and verification code are unchanged. The payments reconciliation worker checks pending wallet rows against Orders. If Orders confirms the order is already paid but the hold expired, it re-holds and captures the same amount; if the funds are no longer available, it records a balanced temporary recovery debt and alerts the operator.

## Refunds

Wallet-paid order refunds use the captured hold's saved allocation. Refunds are idempotent by the Orders ledger `ref_key`, cannot exceed the captured payment, and return partial amounts in reverse spend order. Gift value returns to its original lot if it is still live. If the lot expired, `GIFT_REFUND_GRACE_DAYS` controls a new gift lot; with that setting blank, the amount is recorded in the system's expired-gift bucket rather than becoming withdrawable.

For gateway-paid orders, the existing payments ledger feed sends `refund_due` amounts to `customer.refund` when wallet is enabled. That balance remains spendable. A refund marked for card return continues through the existing manual admin process.

## Internal wallet routes

- `POST /internal/holders/customer/{holder_id}/order-holds`
- `POST /internal/holders/customer/{holder_id}/order-holds/{payment_id}/capture`
- `POST /internal/holders/customer/{holder_id}/order-holds/{payment_id}/recover-capture`
- `POST /internal/holders/customer/{holder_id}/order-holds/{payment_id}/release`
- `POST /internal/holders/customer/{holder_id}/order-refunds`

All routes require the shared internal token. Holds and order-payment transitions also require both wallet feature flags; refund processing remains available for existing wallet payments while the global wallet is on.
