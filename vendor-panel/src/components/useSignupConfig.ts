'use client';
import { useEffect, useState } from 'react';
import { api } from '@/lib/api';

export type SignupConfig = { phone_signup_enabled: boolean; email_enabled: boolean; phone_message_fa: string };

/** Which identifiers the core auth service accepts right now (phone needs live SMS). */
export function useSignupConfig(): SignupConfig | null {
  const [cfg, setCfg] = useState<SignupConfig | null>(null);
  useEffect(() => {
    api<SignupConfig>('/auth/signup-config', { auth: false })
      .then(setCfg)
      .catch(() => setCfg({ phone_signup_enabled: false, email_enabled: true, phone_message_fa: '' }));
  }, []);
  return cfg;
}

/** Persian/Arabic digits -> ASCII. */
export const asciiDigits = (s: string) => s.replace(/[۰-۹]/g, (d) => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d))).replace(/[٠-٩]/g, (d) => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)));
