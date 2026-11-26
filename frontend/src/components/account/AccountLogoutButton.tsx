'use client';
import { useRouter } from 'next/navigation';
import { t } from '@/lib/i18n';
import { logoutNow } from '@/lib/account';

export default function AccountLogoutButton({ onDone, className = '' }: { onDone?: () => void; className?: string }) {
  const router = useRouter();
  return (
    <button
      type="button"
      className={`account-logout ${className}`.trim()}
      onClick={() => {
        logoutNow();
        onDone?.();
        router.push('/');
      }}
    >
      {t.nav.logout}
    </button>
  );
}
