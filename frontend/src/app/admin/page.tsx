import { redirect } from 'next/navigation';

/** Admin moved to admin.shop.isense.lan — storefront must not expose /admin UI */
export default function AdminMoved() {
  redirect('/');
}
