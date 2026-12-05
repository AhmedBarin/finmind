/** App-wide overlays: toast, side drawer and confirm dialog, via one context. */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { t } from '../lib/i18n';
import { Icon } from './ui';

interface ConfirmOptions { title: string; text: string; okLabel: string; danger?: boolean; onOk: () => void | Promise<void> }
interface Overlays {
  toast: (message: string) => void;
  openDrawer: (title: string, content: ReactNode) => void;
  closeDrawer: () => void;
  confirm: (o: ConfirmOptions) => void;
}

const Ctx = createContext<Overlays | null>(null);
export const useOverlays = () => {
  const v = useContext(Ctx);
  if (!v) throw new Error('useOverlays must be used inside <OverlayProvider>');
  return v;
};

export function OverlayProvider({ children }: { children: ReactNode }) {
  const [toastMsg, setToastMsg] = useState<string | null>(null);
  const [toastId, setToastId] = useState(0);
  const [drawer, setDrawer] = useState<{ title: string; content: ReactNode } | null>(null);
  const [modal, setModal] = useState<ConfirmOptions | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const lastFocus = useRef<HTMLElement | null>(null);
  const closeBtn = useRef<HTMLButtonElement>(null);
  const cancelBtn = useRef<HTMLButtonElement>(null);

  const toast = useCallback((m: string) => {
    setToastMsg(m);
    setToastId((n) => n + 1);
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToastMsg(null), 3600);
  }, []);
  const openDrawer = useCallback((title: string, content: ReactNode) => {
    lastFocus.current = document.activeElement as HTMLElement | null;
    setDrawer({ title, content });
  }, []);
  const closeDrawer = useCallback(() => {
    setDrawer(null);
    lastFocus.current?.focus?.();
  }, []);
  const confirm = useCallback((o: ConfirmOptions) => setModal(o), []);

  useEffect(() => { if (drawer) setTimeout(() => closeBtn.current?.focus(), 60); }, [drawer]);
  useEffect(() => { if (modal) setTimeout(() => cancelBtn.current?.focus(), 40); }, [modal]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { setModal(null); if (drawer) closeDrawer(); } };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [drawer, closeDrawer]);

  const value = useMemo(() => ({ toast, openDrawer, closeDrawer, confirm }), [toast, openDrawer, closeDrawer, confirm]);
  return (
    <Ctx.Provider value={value}>
      {children}
      <div className={`scrim${drawer || modal ? ' open' : ''}`} onClick={() => { setModal(null); closeDrawer(); }} />
      <aside className={`drawer${drawer ? ' open' : ''}`} role="dialog" aria-modal="true" aria-labelledby="drawer-title" aria-hidden={!drawer}>
        <header>
          <h2 className="h2" id="drawer-title">{drawer?.title}</h2>
          <button className="iconbtn" ref={closeBtn} onClick={closeDrawer} aria-label={t('Close panel')}><Icon name="x" /></button>
        </header>
        <div className="body">{drawer?.content}</div>
      </aside>
      <div className={`modal${modal ? ' open' : ''}`} role="alertdialog" aria-modal="true" aria-labelledby="modal-title" aria-hidden={!modal}>
        <h2 className="h2" id="modal-title">{modal?.title}</h2>
        <p className="sub">{modal?.text}</p>
        <div className="row" style={{ justifyContent: 'flex-end', marginTop: 8 }}>
          <button className="btn" ref={cancelBtn} onClick={() => setModal(null)}>{t('Cancel')}</button>
          <button className={modal?.danger === false ? 'btn primary' : 'btn danger fill'} id="modal-ok"
            onClick={() => { const m = modal; setModal(null); void m?.onOk(); }}>{modal?.okLabel}</button>
        </div>
      </div>
      <div className={`toast${toastMsg ? ' show' : ''}`} role="status" aria-live="polite">{toastMsg}{toastMsg && <i className="life" key={toastId} aria-hidden="true" />}</div>
    </Ctx.Provider>
  );
}
