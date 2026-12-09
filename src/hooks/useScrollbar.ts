import { useRef, useEffect } from 'react';

let globalScrollListeners = 0;

const scrollTimers = new WeakMap<HTMLElement, ReturnType<typeof setTimeout>>();

const globalHandleScroll = (e: Event) => {
  const el = e.target as HTMLElement;
  if (!el || el.nodeType !== 1 || typeof el.matches !== 'function') return;

  if (el.matches('.main-panel, .chat-panel, .sidebar, .notif-panel-list, .ws-dropdown, .role-dropdown, .dashboard-grid, .view, .ob-body, .view-content, .scrollable, .panel-list, .afm-body, .ggm-body, .cdm-body, .hdm-body, .dsm-body, .ghm-body')) {
    el.classList.add('show-scroll');
    const existingTimer = scrollTimers.get(el);
    if (existingTimer) clearTimeout(existingTimer);

    scrollTimers.set(el, setTimeout(() => {
      if (el && el.classList) el.classList.remove('show-scroll');
    }, 3000));
  }
};

export function useScrollbar<T extends HTMLElement>() {
  const ref = useRef<T>(null);

  useEffect(() => {
    globalScrollListeners++;
    
    if (globalScrollListeners === 1) {
      document.addEventListener('scroll', globalHandleScroll, { capture: true, passive: true });
    }

    return () => {
      globalScrollListeners--;
      if (globalScrollListeners === 0) {
        document.removeEventListener('scroll', globalHandleScroll, { capture: true });
      }
    };
  }, []);

  return ref;
}
