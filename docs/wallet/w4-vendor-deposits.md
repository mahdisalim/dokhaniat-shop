# W4: Seller deposits and debt

Seller deposits are gateway payments recorded in the Wallet ledger under `vendor.deposit`. The deposit bucket is not withdrawable. The Wallet ledger uses `payment:<payment_id>` as the idempotency key, so retrying the payment sync cannot credit the same payment twice.

When a verified deposit reaches Wallet, `AUTO_OFFSET_DEBT_FROM_DEPOSIT=true` (the D6 decision) automatically transfers enough deposit balance to clear a negative `vendor.available` balance. Future seller income is credited directly to `vendor.available`, so it reduces a negative balance before any positive withdrawable balance appears. Gift funds never pay debt.

The optional debt thresholds remain empty by default. `DEBT_BLOCK_SPEND_ABOVE_TOMAN`, `DEBT_BLOCK_NEW_LISTINGS_ABOVE_TOMAN`, `DEBT_HIDE_PRODUCTS_ABOVE_TOMAN`, and `DEBT_REMINDER_DAYS` do not impose a threshold until configured. When the new-listing threshold is set, Vendor checks Wallet's internal debt-status endpoint before accepting a new offer. Existing listings are not modified by the debt-status read. Wallet returns the product-hide decision in that endpoint, but Catalog does not consume it in W4; the spend threshold becomes actionable with the order-spend integration in W7.

If the payment gateway confirms a deposit while Wallet is unavailable, Payments records `paid_wallet_sync_failed` and both a repeated callback and its reconciliation worker retry the idempotent Wallet request. Reconciliation lists seller deposits separately from club payments. The vendor finance page displays the signed payable balance, a debt warning, and a gateway deposit form when the Wallet vendor feature is enabled. Payments needs `VENDOR_SERVICE_URL` and `VENDOR_PANEL_URL` set to addresses reachable from its container; the Compose defaults use `http://vendor:8000` and `http://seller.local` on a shared core network.

## Checks

- Confirm repeated Wallet deposit calls with one payment ID create only one deposit credit.
- Confirm a deposit cannot be used to create a withdrawal hold.
- Confirm a deposit offsets negative available balance, while gift balances stay unchanged.
- Confirm Payments retries `paid_wallet_sync_failed` after Wallet becomes reachable.
