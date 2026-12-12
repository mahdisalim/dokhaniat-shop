/**
 * @param {Array<{ channel: string, enabled: boolean }>} recipients
 * @returns {boolean}
 */
export function hasActiveEmailStaffRecipient(recipients) {
  return recipients.some((recipient) => recipient.channel === 'email' && recipient.enabled);
}
