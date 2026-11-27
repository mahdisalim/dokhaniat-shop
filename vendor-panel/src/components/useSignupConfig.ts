'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

/** Seller signup is phone-first (auth /vendor/signup-config). demo_codes = no SMS provider yet: the code is
 *  shown on screen (QA/demo only; a real SMS provider is required in production). */
export type SignupConfig = { phone_signup_enabled: boolean; email_signup_enabled: boolean; sms_live: boolean; demo_codes: boolean; message_fa: string };

export function useSignupConfig(): SignupConfig | null {
  const [cfg, setCfg] = useState<SignupConfig | null>(null);
  useEffect(() => {
    api<SignupConfig>('/auth/vendor/signup-config', { auth: false })
      .then(setCfg)
      .catch(() => setCfg({ phone_signup_enabled: false, email_signup_enabled: false, sms_live: false, demo_codes: false, message_fa: '' }));
  }, []);
  return cfg;
}

/** Persian/Arabic digits -> ASCII. */
export const asciiDigits = (s: string) => s.replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d))).replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)));

export const faDigits = (s: string) => s.replace(/[0-9]/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
