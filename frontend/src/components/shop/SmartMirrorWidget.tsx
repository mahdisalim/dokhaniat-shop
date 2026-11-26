'use client';
import { useEffect, useState } from 'react';

export default function SmartMirrorWidget() {
  // Clock starts after mount: server time/zone differs from the browser and would break hydration.
  const [now, setNow] = useState<Date | null>(null);
  const [lights, setLights] = useState(true);
  useEffect(() => {
    setNow(new Date());
    const t = setInterval(() => setNow(new Date()), 1000);
    return () => clearInterval(t);
  }, []);
  const time = now ? now.toLocaleTimeString('fa-IR', { hour: '2-digit', minute: '2-digit', second: '2-digit' }) : '—:—';
  const dateFa = now ? now.toLocaleDateString('fa-IR', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' }) : '\u00a0';
  return (
    <div className="smart-mirror card stack" style={{ background: 'linear-gradient(160deg,#20160b,#3b2c1e)', color: '#f0e9e2', minHeight: 280 }}>
      <div style={{ fontSize: 42, fontWeight: 700, letterSpacing: 1 }}>{time}</div>
      <div className="muted" style={{ color: '#b4a698' }}>{dateFa}</div>
      <div className="row" style={{ gap: 12, flexWrap: 'wrap' }}>
        <div className="card" style={{ background: 'rgba(255,255,255,.06)', color: 'inherit', flex: '1 1 120px' }}>
          <div className="muted" style={{ color: '#b4a698' }}>هوا</div>
          <strong>۲۲° · صاف</strong>
        </div>
        <div className="card" style={{ background: 'rgba(255,255,255,.06)', color: 'inherit', flex: '1 1 120px' }}>
          <div className="muted" style={{ color: '#b4a698' }}>تقویم</div>
          <strong>جلسه تیم · ۱۷:۳۰</strong>
        </div>
      </div>
      <div className="row" style={{ justifyContent: 'space-between', alignItems: 'center' }}>
        <span>سناریو نور پذیرایی</span>
        <button type="button" className="btn sm" onClick={() => setLights((v) => !v)}>{lights ? 'روشن' : 'خاموش'}</button>
      </div>
      <div style={{ height: 8, borderRadius: 999, background: lights ? '#d1a35f' : '#524436', transition: 'background .3s' }} />
      <p style={{ margin: 0, fontSize: 13, color: '#b4a698' }}>دموی تعاملی آینه هوشمند — بدون سخت‌افزار</p>
    </div>
  );
}
