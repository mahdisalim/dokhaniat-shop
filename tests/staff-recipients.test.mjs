import assert from 'node:assert/strict';
import test from 'node:test';

import { hasActiveEmailStaffRecipient } from '../admin-frontend/src/lib/staffRecipients.mjs';

test('staff email warning is needed when no email recipient is active', () => {
  assert.equal(hasActiveEmailStaffRecipient([]), false);
  assert.equal(hasActiveEmailStaffRecipient([{ channel: 'email', enabled: false }]), false);
  assert.equal(hasActiveEmailStaffRecipient([{ channel: 'sms', enabled: true }]), false);
});

test('an active email recipient suppresses the warning', () => {
  assert.equal(hasActiveEmailStaffRecipient([{ channel: 'email', enabled: true }]), true);
  assert.equal(hasActiveEmailStaffRecipient([
    { channel: 'sms', enabled: true },
    { channel: 'email', enabled: true },
  ]), true);
});
