import type { Metadata } from 'next';
import { redirect } from 'next/navigation';

export const metadata: Metadata = {
  title: 'راهنمای انتخاب قلیان',
  description: 'راهنمای انتخاب قلیان و تنباکو.',
};

export default function HookahGuideAliasPage() {
  redirect('/taste-test/hookah');
}
