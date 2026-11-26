import Link from 'next/link';

/** Simple content page body (paragraphs from the content pack). */
export default function StaticPage({ title, paras }: { title: string; paras: string[] }) {
  return (
    <article className="mk-page card stack">
      <h1 className="mk-title">{title}</h1>
      {paras.filter(Boolean).map((x, i) => <p key={i}>{x}</p>)}
      <div className="row">
        <Link href="/shop" className="btn mk-gold">مشاهدهٔ فروشگاه</Link>
        <Link href="/support#contact" className="btn secondary">تماس با پشتیبانی</Link>
      </div>
    </article>
  );
}
