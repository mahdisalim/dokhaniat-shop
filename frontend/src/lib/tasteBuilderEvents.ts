import { api } from '@/lib/api';

type EventPayload = {
  event: 'builder_start' | 'slot_view' | 'pick' | 'warning' | 'substitute' | 'add_all' | 'save' | 'share_open'
    | 'taste_start' | 'answer' | 'result' | 'to_specialized' | 'to_builder' | 'retake' | 'delete';
  test_key?: string;
  entry_key?: 'home' | 'category' | 'product' | 'menu' | 'test_page' | 'profile' | 'direct' | 'ready_set' | 'builder';
  question_key?: string;
  slot_key?: string;
  warning_code?: string;
};

/** Send only validated event names and stable configuration keys; never answers, products, or identity. */
export function trackTasteBuilderEvent(payload: EventPayload): void {
  void api('/catalog/taste-builder/events', {
    method: 'POST', auth: false, body: JSON.stringify(payload),
  }).catch(() => undefined);
}
