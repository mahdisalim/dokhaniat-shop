import Link from 'next/link';

/** Shown under every code form: what to do when the email code does not arrive. */
export default function SpamHint() {
  return (
    <p className="muted auth-spam-hint" style={{ fontSize: 13, margin: 0 }}>
      کد نرسید؟ پوشهٔ اسپم را ببینید یا با <Link href="/support">پشتیبانی</Link> تماس بگیرید.
    </p>
  );
}
