# W4: Seller deposits and debt

Seller deposits are gateway payments recorded in the Wallet ledger under `vendor.deposit`. The deposit bucket is not withdrawable. The Wallet ledger uses `payment:<payment_id>` as the idempotency key, so retrying the payment sync cannot credit the same payment twice.

When a verified deposit reaches Wallet, `AUTO_OFFSET_DEBT_FROM_DEPOSIT=true` (the D6 decision) automatically transfers enough deposit balance to clear a negative `vendor.available` balance. Future seller income is credited directly to `vendor.available`, so it reduces a negative balance before any positive withdrawable balance appears. Gift funds never pay debt.

The optional debt thresholds remain empty by default. `DEBT_BLOCK_SPEND_ABOVE_TOMAN` blocks new vendor Wallet holds when debt exceeds the configured amount; `DEBT_BLOCK_NEW_LISTINGS_ABOVE_TOMAN` blocks new offers above its configured amount; `DEBT_HIDE_PRODUCTS_ABOVE_TOMAN` hides a vendor's offers from public listing and checkout reads above its configured amount; and `DEBT_REMINDER_DAYS` sets the reminder interval. Wallet debt reminders are sent only between 08:00 and 24:00 Tehran time. Existing vendor offers remain visible to the seller in their own panel.

Vendor fails open when Wallet is unavailable while accepting a new offer, and logs the service failure. During the worker sweep, an unavailable Wallet response leaves Catalog's last known visibility unchanged; the worker retries on the next sweep. Turning Wallet's vendor feature off clears the Wallet-only visibility flag without changing the seller's approval or selling status.

If the payment gateway confirms a deposit while Wallet is unavailable, Payments records `paid_wallet_sync_failed` and both a repeated callback and its reconciliation worker retry the idempotent Wallet request. Reconciliation lists seller deposits separately from club payments. The vendor finance page displays the signed payable balance, a debt warning, and a gateway deposit form when the Wallet vendor feature is enabled. Payments needs `VENDOR_SERVICE_URL` and `VENDOR_PANEL_URL` set to addresses reachable from its container; the Compose defaults use `http://vendor:8000` and `http://seller.local` on a shared core network.

## Checks

- Confirm repeated Wallet deposit calls with one payment ID create only one deposit credit.
- Confirm a deposit cannot be used to create a withdrawal hold.
- Confirm a deposit offsets negative available balance, while gift balances stay unchanged.
- Confirm Payments retries `paid_wallet_sync_failed` after Wallet becomes reachable.
