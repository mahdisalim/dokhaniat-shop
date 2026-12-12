'use client';
import { useEffect, useRef, useState } from 'react';

/** Minimal RTL inline editor: bold, italic, link. Output is sanitized again by the catalog service. */
export default function RichText({
  value,
  onChange,
  placeholder,
  rows = 3,
}: {
  value: string;
  onChange: (html: string) => void;
  placeholder?: string;
  rows?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const savedRange = useRef<Range | null>(null);
  const [linkOpen, setLinkOpen] = useState(false);
  const [linkUrl, setLinkUrl] = useState('');
  useEffect(() => {
    if (ref.current && ref.current.innerHTML !== value)
      ref.current.innerHTML = value || '';
  }, [value]);
  function cmd(name: 'bold' | 'italic' | 'link' | 'unlink') {
    ref.current?.focus();
    if (name === 'link') {
      const selection = window.getSelection();
      savedRange.current = selection?.rangeCount ? selection.getRangeAt(0).cloneRange() : null;
      setLinkUrl('');
      setLinkOpen(true);
      return;
    } else {
      document.execCommand(name);
    }
    if (ref.current) onChange(ref.current.innerHTML);
  }
  function applyLink() {
    const url = linkUrl.trim();
    if (!url || !ref.current) return;
    ref.current.focus();
    const selection = window.getSelection();
    if (selection && savedRange.current) {
      selection.removeAllRanges();
      selection.addRange(savedRange.current);
    }
    document.execCommand('createLink', false, url);
    onChange(ref.current.innerHTML);
    setLinkOpen(false);
  }
  return (
    <div className="stack" style={{ gap: 4 }}>
      <div
        className="row"
        style={{ gap: 4 }}
        role="toolbar"
        aria-label="قالب‌بندی متن"
      >
        <button
          type="button"
          className="btn sm ghost"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => cmd('bold')}
          aria-label="پررنگ"
        >
          <b>B</b>
        </button>
        <button
          type="button"
          className="btn sm ghost"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => cmd('italic')}
          aria-label="مورب"
        >
          <i>I</i>
        </button>
        <button
          type="button"
          className="btn sm ghost"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => cmd('link')}
        >
          لینک
        </button>
        <button
          type="button"
          className="btn sm ghost"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => cmd('unlink')}
        >
          حذف لینک
        </button>
      </div>
      <div
        ref={ref}
        className="input blog-rich"
        contentEditable
        suppressContentEditableWarning
        dir="rtl"
        data-placeholder={placeholder || ''}
        style={{ minHeight: `${rows * 1.6}em`, whiteSpace: 'pre-wrap' }}
        onInput={(e) => onChange((e.target as HTMLDivElement).innerHTML)}
        onPaste={(e) => {
          e.preventDefault();
          document.execCommand(
            'insertText',
            false,
            e.clipboardData.getData('text/plain'),
          );
        }}
      />
      {linkOpen && <div className="vp-link-dialog-backdrop"><section className="vp-link-dialog stack" role="dialog" aria-modal="true" aria-labelledby="creator-link-title">
        <h2 id="creator-link-title">افزودن لینک</h2>
        <label className="stack">آدرس لینک (https://… یا /مسیر-داخلی)
          <input className="input" type="url" autoFocus value={linkUrl} onChange={(event) => setLinkUrl(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); applyLink(); } if (event.key === 'Escape') setLinkOpen(false); }} />
        </label>
        <div className="row" style={{ justifyContent: 'flex-end' }}><button type="button" className="btn secondary" onClick={() => setLinkOpen(false)}>انصراف</button><button type="button" className="btn" disabled={!linkUrl.trim()} onClick={applyLink}>افزودن لینک</button></div>
      </section></div>}
    </div>
  );
}
