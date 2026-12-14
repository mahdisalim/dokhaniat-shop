'use client';
import { useEffect, useRef, useState } from 'react';
import { api } from '@/lib/api';

export type UserName = { full_name: string; email: string; phone?: string; role?: string; realm?: string };
const cache = new Map<number, UserName | null>();

/** Resolve user ids to name/email via /auth/admin/users/lookup (#36), cached per session. */
export function useUserNames(ids: (number | null | undefined)[]): Record<number, UserName | undefined> {
  const [, bump] = useState(0);
  const inflight = useRef(false);
  const key = Array.from(new Set(ids.filter((x): x is number => typeof x === 'number' && x > 0))).sort((a, b) => a - b).join(',');
  useEffect(() => {
    const missing = key ? key.split(',').map(Number).filter((id) => !cache.has(id)) : [];
    if (!missing.length || inflight.current) return;
    inflight.current = true;
    const chunks: number[][] = [];
    for (let i = 0; i < missing.length; i += 200) chunks.push(missing.slice(i, i + 200));
    Promise.all(chunks.map((c) => api<Record<string, UserName>>(`/auth/admin/users/lookup?realm=customer&ids=${c.join(',')}`).catch(() => ({}) as Record<string, UserName>)))
      .then((parts) => {
        for (const id of missing) cache.set(id, null);
        for (const part of parts) for (const [id, v] of Object.entries(part)) cache.set(Number(id), v);
        bump((n) => n + 1);
      })
      .finally(() => { inflight.current = false; });
  }, [key]);
  const out: Record<number, UserName | undefined> = {};
  for (const id of key ? key.split(',').map(Number) : []) out[id] = cache.get(id) || undefined;
  return out;
}
