import { redirect } from 'next/navigation';
import { legacyLoginPath } from '@/lib/loginRequired';

export default function LoginRequiredPage({ searchParams }: { searchParams: Parameters<typeof legacyLoginPath>[0] }) {
  redirect(legacyLoginPath(searchParams));
}
