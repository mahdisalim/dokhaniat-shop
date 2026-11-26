import Link from 'next/link';
export default function NotFound() {
  return <div className="card stack"><h1 style={{ margin: 0 }}>صفحه پیدا نشد</h1><Link className="btn" href="/">بازگشت به داشبورد</Link></div>;
}
