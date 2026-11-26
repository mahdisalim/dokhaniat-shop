export default function Msg({ kind = '', text }: { kind?: '' | 'ok' | 'err'; text: string }) {
  if (!text) return null;
  return <div className={`vp-msg ${kind}`} role={kind === 'err' ? 'alert' : 'status'}>{text}</div>;
}
