'use client';
import { createContext, useCallback, useContext, useMemo, useState } from 'react';

type ToastKind = 'info' | 'ok' | 'danger';
type Toast = {
  id: number;
  message: string;
  kind: ToastKind;
  actionLabel?: string;
  onAction?: () => void;
};

type PushOpts = { duration?: number; actionLabel?: string; onAction?: () => void };

const Ctx = createContext<{ push: (message: string, kind?: ToastKind, opts?: PushOpts) => void } | null>(null);

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const push = useCallback((message: string, kind: ToastKind = 'info', opts?: PushOpts) => {
    const id = Date.now() + Math.random();
    setItems((prev) => [...prev, { id, message, kind, actionLabel: opts?.actionLabel, onAction: opts?.onAction }]);
    setTimeout(() => setItems((prev) => prev.filter((t) => t.id !== id)), opts?.duration ?? 3200);
  }, []);
  const value = useMemo(() => ({ push }), [push]);
  return (
    <Ctx.Provider value={value}>
      {children}
      <div className="toast-viewport" aria-live="polite" aria-relevant="additions">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.kind === 'info' ? '' : t.kind}`} role="status">
            <span>{t.message}</span>
            {t.actionLabel && t.onAction ? (
              <button type="button" className="btn sm" style={{ marginInlineStart: 8 }}
                onClick={() => { t.onAction?.(); setItems((prev) => prev.filter((x) => x.id !== t.id)); }}>
                {t.actionLabel}
              </button>
            ) : null}
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}

export function useToast() {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error('useToast outside provider');
  return ctx;
}
