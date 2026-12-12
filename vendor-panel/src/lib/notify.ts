export type NotifyGroup = { key: string; label_fa: string; hint_fa: string; in_app: boolean; sms: boolean; email: boolean };
export type NotifySettings = {
  email: string; email_verified: boolean; email_sending_available: boolean; email_message_fa: string; code_pending: boolean;
  sms_phone: string; sms_non_otp_enabled: boolean; groups: NotifyGroup[]; code_sent?: boolean;
};
export type VendorNotification = { id: number; event: string; group: string; title_fa: string; body_fa: string; link: string;
  channels: string[]; created_at: string | null; read: boolean };
export type Inbox = { unread: number; items: VendorNotification[] };
export const UNREAD_EVENT = 'vp-unread-changed';
