'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

type Cfg = { phone_signup_enabled: boolean; phone_message_fa?: string };
let cached: Cfg | null = null;

/** Phone (SMS) sign-in/sign-up availability. Defaults to OFF until /auth/signup-config answers. */
export function usePhoneConfig(): { phoneOk: boolean; phoneMsg: string } {
  const [cfg, setCfg] = useState<Cfg | null>(cached);
  useEffect(() => {
    if (cached) return;
    api<Cfg>('/auth/signup-config', { auth: false })
      .then((c) => { cached = c; setCfg(c); })
      .catch(() => {});
  }, []);
  return { phoneOk: !!cfg?.phone_signup_enabled, phoneMsg: cfg?.phone_message_fa || '' };
}
