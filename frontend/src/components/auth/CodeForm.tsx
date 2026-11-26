'use client';
import SpamHint from './SpamHint';

export default function CodeForm({
  code, setCode, devCode, left, onResend, onSubmit, busy, submitLabel,
}: {
  code: string;
  setCode: (v: string) => void;
  devCode?: string;
  left: number;
  onResend: () => void;
  onSubmit: (e: React.FormEvent) => void;
  busy: boolean;
  submitLabel: string;
}) {
  return (
    <form className="stack" onSubmit={onSubmit}>
      <label className="label" htmlFor="otp-code">کد تأیید</label>
      <input id="otp-code" className="input" dir="ltr" inputMode="numeric" autoComplete="one-time-code"
        value={code} onChange={(e) => setCode(e.target.value)} required />
      {devCode ? <p className="muted" style={{ fontSize: 12 }}>کد آزمایشی (DevLog): {devCode}</p> : null}
      <button className="btn lg block" type="submit" disabled={busy}>{submitLabel}</button>
      <button type="button" className="btn ghost sm" disabled={left > 0 || busy} onClick={onResend}>
        {left > 0 ? `ارسال مجدد (${left})` : 'ارسال مجدد'}
      </button>
      <SpamHint />
    </form>
  );
}
