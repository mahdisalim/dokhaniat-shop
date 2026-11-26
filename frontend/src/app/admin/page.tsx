import { redirect } from 'next/navigation';

/** Admin moved to the admin domain (ADMIN_DOMAIN) — storefront must not expose /admin UI */
export default function AdminMoved() {
  redirect('/');
}
