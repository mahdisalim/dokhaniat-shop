import assert from 'node:assert/strict';
import { test } from 'node:test';
import { shipmentSummary } from '../frontend/src/lib/order-status.ts';

test('the customer summary follows shipments even when the parent still says paid', () => {
  assert.deepEqual(shipmentSummary([{ status: 'delivered' }, { status: 'shipped' }], 'paid'), {
    customer: '۲ مرسوله: ۱ تحویل شد، ۱ ارسال شد',
    tone: 'info',
  });
  assert.equal(shipmentSummary([{ status: 'delivered' }], 'paid').tone, 'ok');
});

test('pending payment takes precedence over newly reserved shipments', () => {
  assert.equal(shipmentSummary([{ status: 'new' }], 'pending_payment').customer, 'در انتظار پرداخت');
});
