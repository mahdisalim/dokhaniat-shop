'use client';
/**
 * One confirm modal for every destructive admin action (#37): delete, reject, cancel,
 * role changes, bulk changes. Replaces window.confirm(), which looked different per
 * browser and could not ask for a reason.
 *
 *   const confirm = useConfirm();
 *   if (!(await confirm({ title: 'حذف محصول', message: '…', danger: true }))) return;
 *   const r = await confirm({ title: 'رد سفارش', reason: 'required' });  // r is the reason text or false
 */
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';

export type ConfirmOptions = {
  title: string;
  message?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  danger?: boolean;
  /** Ask for a reason/note: 'required' blocks confirm until filled, 'optional' shows the box. */
  reason?: 'required' | 'optional';
  reasonLabel?: string;
};

type Resolver = (v: string | boolean) => void;
type ConfirmFn = (o: ConfirmOptions) => Promise<string | boolean>;

const Ctx = createContext<ConfirmFn | null>(null);

export function ConfirmProvider({ children }: { children: ReactNode }) {
  const [opts, setOpts] = useState<ConfirmOptions | null>(null);
  const [text, setText] = useState('');
  const resolver = useRef<Resolver | null>(null);
  const okRef = useRef<HTMLButtonElement | null>(null);

  const confirm = useCallback<ConfirmFn>((o) => {
    setText('');
    setOpts(o);
    return new Promise((resolve) => { resolver.current = resolve; });
  }, []);

  const close = useCallback((v: string | boolean) => {
    resolver.current?.(v);
    resolver.current = null;
    setOpts(null);
  }, []);

  useEffect(() => {
    if (!opts) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close(false); };
    document.addEventListener('keydown', onKey);
    if (!opts.reason) okRef.current?.focus();
    return () => document.removeEventListener('keydown', onKey);
  }, [opts, close]);

  const needText = opts?.reason === 'required' && !text.trim();
  return (
    <Ctx.Provider value={confirm}>
      {children}
      {opts && (
        <div className="confirm-dialog" role="dialog" aria-modal="true" aria-labelledby="cf-title" onClick={(e) => { if (e.target === e.currentTarget) close(false); }}>
          <div className="card stack confirm-card">
            <h2 id="cf-title" style={{ margin: 0, fontSize: 18 }}>{opts.title}</h2>
            {opts.message ? <div className="muted" style={{ margin: 0 }}>{opts.message}</div> : null}
            {opts.reason && (
              <div>
                <label className="label" htmlFor="cf-reason">{opts.reasonLabel || (opts.reason === 'required' ? 'دلیل (الزامی)' : 'یادداشت (اختیاری)')}</label>
                <textarea id="cf-reason" className="input" rows={3} value={text} onChange={(e) => setText(e.target.value)} autoFocus />
              </div>
            )}
            <div className="row" style={{ justifyContent: 'flex-end', gap: 8 }}>
              <button type="button" className="btn secondary sm" onClick={() => close(false)}>{opts.cancelLabel || 'انصراف'}</button>
              <button
                ref={okRef}
                type="button"
                className={`btn sm ${opts.danger ? 'danger' : ''}`}
                disabled={needText}
                onClick={() => close(opts.reason ? (text.trim() || true) : true)}
              >
                {opts.confirmLabel || 'تأیید'}
              </button>
            </div>
          </div>
        </div>
      )}
    </Ctx.Provider>
  );
}

export function useConfirm(): ConfirmFn {
  const c = useContext(Ctx);
  if (!c) return async (o) => (typeof window !== 'undefined' && window.confirm(o.title) ? true : false);
  return c;
}
