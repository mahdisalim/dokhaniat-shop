'use client';
import { faDigits } from './useSignupConfig';

/** Shown only when the auth service echoes the code (demo/QA mode without an SMS provider). */
export default function DemoCode({ code }: { code?: string }) {
  if (!code) return null;
  return (
    <div className="vp-demo-code" role="status">
      <strong>محیط نمایشی:</strong> پیامک واقعی ارسال نمی‌شود. کد شما <bdi dir="ltr" className="vp-demo-code-val">{faDigits(code)}</bdi> است و در کادر زیر قرار گرفت.
    </div>
  );
}
