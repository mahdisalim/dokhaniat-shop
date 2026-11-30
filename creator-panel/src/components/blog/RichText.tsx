'use client';
import { useEffect, useRef } from 'react';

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
  useEffect(() => {
    if (ref.current && ref.current.innerHTML !== value)
      ref.current.innerHTML = value || '';
  }, [value]);
  function cmd(name: 'bold' | 'italic' | 'link' | 'unlink') {
    ref.current?.focus();
    if (name === 'link') {
      const url = window.prompt('آدرس لینک (https://… یا /مسیر-داخلی)');
      if (!url) return;
      document.execCommand('createLink', false, url);
    } else {
      document.execCommand(name);
    }
    if (ref.current) onChange(ref.current.innerHTML);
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
    </div>
  );
}
