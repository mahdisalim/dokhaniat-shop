import { api, ensureAccessToken } from './api';
import { getGuestToken, setGuestToken, guestHeaders } from './guest';

export async function addRetailItem(productId: number, offerId: number | null) {
  const body = JSON.stringify({
    product_id: productId,
    qty: 1,
    offer_id: offerId,
  });
  if (await ensureAccessToken()) {
    await api('/orders/cart/items', { method: 'POST', body });
    return true;
  }
  if (!getGuestToken()) {
    const cart = await api<{ guest_token: string }>('/orders/guest/cart', {
      method: 'POST',
      auth: false,
    });
    setGuestToken(cart.guest_token);
  }
  await api('/orders/guest/cart/items', {
    method: 'POST',
    auth: false,
    headers: guestHeaders(),
    body,
  });
  return false;
}
