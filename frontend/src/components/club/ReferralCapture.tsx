'use client';

import { useEffect, useRef } from 'react';
import { usePathname } from 'next/navigation';
import { ApiError, api } from '@/lib/api';
import { useAuth } from '@/lib/useAuth';
import { useToast } from '@/context/ToastContext';
import { FEATURES } from '@/lib/features';
import { bk } from '@/lib/brand';

const STORAGE_KEY = bk('club_referral');
const LEGACY_STORAGE_KEY = 'dokhaniat.club.referral';
const LOCAL_EXPIRY_MS = 30 * 24 * 60 * 60 * 1000;
let legacyReferralMigrated = false;

type StoredReferral = { code: string; at: number };

function readStoredReferral(): string | null {
  try {
    if (!legacyReferralMigrated) {
      legacyReferralMigrated = true;
      const legacy = localStorage.getItem(LEGACY_STORAGE_KEY);
      if (legacy) {
        if (!localStorage.getItem(STORAGE_KEY)) localStorage.setItem(STORAGE_KEY, legacy);
        localStorage.removeItem(LEGACY_STORAGE_KEY);
      }
    }
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const saved = JSON.parse(raw) as Partial<StoredReferral>;
    if (typeof saved.code !== 'string' || typeof saved.at !== 'number' ||
        Date.now() - saved.at > LOCAL_EXPIRY_MS || Date.now() < saved.at) {
      localStorage.removeItem(STORAGE_KEY);
      return null;
    }
    return saved.code;
  } catch {
    return null;
  }
}

export default function ReferralCapture() {
  const pathname = usePathname();
  const auth = useAuth();
  const toast = useToast();
  const toastRef = useRef(toast);
  const busy = useRef(false);
  toastRef.current = toast;

  useEffect(() => {
    if (!FEATURES.club) return;
    try {
      const code = (new URLSearchParams(window.location.search).get('ref') || '').trim().toUpperCase();
      if (code && /^[A-Z0-9-]{3,32}$/.test(code)) {
        localStorage.setItem(STORAGE_KEY, JSON.stringify({ code, at: Date.now() } satisfies StoredReferral));
      }
    } catch { /* local storage can be disabled */ }
  }, [pathname]);

  useEffect(() => {
    if (!FEATURES.club || !auth?.access_token || ['admin', 'super_admin'].includes(auth.role) || busy.current) return;
    const code = readStoredReferral();
    if (!code) return;
    busy.current = true;
    (async () => {
      try {
        const status = await api<{ enabled: boolean }>('/club/status');
        if (!status.enabled) return;
        await api('/club/referral/claim', { method: 'POST', body: JSON.stringify({ code }) });
        localStorage.removeItem(STORAGE_KEY);
        toastRef.current.push('کد دعوت دوستتان ثبت شد؛ وضعیت آن را در بخش دعوت باشگاه ببینید.', 'ok');
      } catch (error) {
        if (error instanceof ApiError && error.status >= 400 && error.status < 500 &&
            error.status !== 401 && error.status !== 429) {
          localStorage.removeItem(STORAGE_KEY);
        }
      } finally {
        busy.current = false;
      }
    })();
  }, [auth?.access_token, auth?.role, pathname]);

  return null;
}
