'use client';
import { useEffect, useRef } from 'react';

/** Accessible confirm dialog (native <dialog>: focus trap, Esc to close) with optional note field. */
export default function ActionDialog({ open, title, body, confirmLabel, danger, note, noteLabel, noteRequired, onNote, busy, confirmDisabled, onConfirm, onClose, children }: {
  open: boolean; title: string; body?: string; confirmLabel: string; danger?: boolean;
  note?: string; noteLabel?: string; noteRequired?: boolean; onNote?: (v: string) => void;
  busy?: boolean; confirmDisabled?: boolean; onConfirm: () => void; onClose: () => void; children?: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);
  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="ad-title"
      style={{ border: 0, borderRadius: 14, padding: 24, width: 'min(92vw, 460px)', background: 'var(--bg-elevated)', color: 'var(--text)', boxShadow: '0 20px 60px rgba(0,0,0,.35)' }}>
      <form method="dialog" className="stack" onSubmit={(e) => { e.preventDefault(); if (!(noteRequired && !note?.trim())) onConfirm(); }}>
        <h2 id="ad-title" style={{ margin: 0, fontSize: '1.15rem' }}>{title}</h2>
        {body && <p className="muted" style={{ margin: 0 }}>{body}</p>}
        {children}
        {onNote && (
          <div>
            <label className="label" htmlFor="ad-note">{noteLabel || 'یادداشت'}{noteRequired ? ' (الزامی)' : ' (اختیاری)'}</label>
            <textarea id="ad-note" className="input" rows={3} value={note || ''} onChange={(e) => onNote(e.target.value)} required={noteRequired} />
          </div>
        )}
        <div className="row" style={{ justifyContent: 'flex-end' }}>
          <button type="button" className="btn secondary" onClick={onClose}>انصراف</button>
          <button type="submit" className={`btn ${danger ? 'danger' : ''}`} disabled={busy || confirmDisabled || (noteRequired && !note?.trim())}>{busy ? 'در حال انجام…' : confirmLabel}</button>
        </div>
      </form>
    </dialog>
  );
}
