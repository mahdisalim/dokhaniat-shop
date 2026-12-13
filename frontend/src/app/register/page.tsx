import { redirect } from 'next/navigation';
import { legacyLoginPath } from '@/lib/loginRequired';

export default async function RegisterPage(props: { searchParams: Promise<Parameters<typeof legacyLoginPath>[0]> }) {
  const searchParams = await props.searchParams;
  redirect(legacyLoginPath(searchParams, true));
}
