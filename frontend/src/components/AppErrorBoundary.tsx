'use client';

import { Component, type ReactNode } from 'react';

type Props = { children: ReactNode };
type State = { error: Error | null };

/** Last-resort UI so a client exception never leaves a blank English error page. */
export default class AppErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error) {
    try {
      console.error('storefront error boundary', error?.message || error);
    } catch { /* ignore */ }
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="container main-pad" dir="rtl" lang="fa">
        <div className="card stack fade-up" role="alert" style={{ maxWidth: 480, margin: '3rem auto', textAlign: 'center' }}>
          <h1 style={{ margin: 0 }}>مشکلی در نمایش صفحه پیش آمد</h1>
          <p className="muted" style={{ margin: 0 }}>
            لطفاً صفحه را تازه‌سازی کنید. اگر دوباره رخ داد، یک‌بار کش مرورگر را پاک کنید.
          </p>
          <div className="row" style={{ justifyContent: 'center', flexWrap: 'wrap', gap: 8 }}>
            <button type="button" className="btn lg" onClick={() => { this.setState({ error: null }); window.location.reload(); }}>
              تازه‌سازی صفحه
            </button>
            <a className="btn secondary" href="/">بازگشت به خانه</a>
          </div>
        </div>
      </div>
    );
  }
}
