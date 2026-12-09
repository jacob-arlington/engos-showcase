import React, { useLayoutEffect, useRef, useState } from 'react';

interface PreviewOnlySurfaceProps {
  className?: string;
  children: React.ReactNode;
}

/** Keeps fixture-only dashboard controls explicit without blocking Ask RI. */
export const PreviewOnlySurface: React.FC<PreviewOnlySurfaceProps> = ({ className, children }) => {
  const [notice, setNotice] = useState('');
  const surfaceRef = useRef<HTMLDivElement>(null);
  const suppressingFixtures = className?.split(/\s+/).includes('demo-content-cleared') ?? false;

  useLayoutEffect(() => {
    const surface = surfaceRef.current;
    if (!suppressingFixtures || !surface) return;

    const replaceFixtureValues = () => {
      surface.querySelectorAll<HTMLElement>('[data-demo-record]').forEach((record) => {
        if (record.textContent?.trim() !== 'N/A') record.textContent = 'N/A';
      });

      surface.querySelectorAll<HTMLElement>('.metric-main, .line-item > :last-child').forEach((value) => {
        if (value.dataset.demoValueMasked === 'true' && value.textContent?.trim() === 'N/A') return;
        value.textContent = 'N/A';
        value.dataset.demoValueMasked = 'true';
      });

      surface.querySelectorAll<HTMLElement>('.metric-fade').forEach((label) => {
        const text = label.textContent || '';
        const withoutSampleMarker = text.replace(/\bsample\b/gi, ' ').replace(/\s+/g, ' ').trim();
        if (/\d/.test(withoutSampleMarker)) {
          label.textContent = 'N/A';
          label.dataset.demoValueMasked = 'true';
        } else if (withoutSampleMarker !== text.trim()) {
          label.textContent = withoutSampleMarker || 'N/A';
        }
      });

      surface.querySelectorAll<HTMLElement>('.line-item > :first-child').forEach((label) => {
        const text = label.textContent || '';
        let safeLabel = text
          .replace(/\s*[<>≤≥]\s*\d+(?:\.\d+)?\s*%?/g, '')
          .replace(/\(\s*\d+\s*d\s*\)/gi, '')
          .replace(/\b\d+\s*d(?=\s+trend\b)/gi, '')
          .replace(/\bsample\b/gi, ' ')
          .replace(/\s+/g, ' ')
          .trim();
        const fixtureIdentifier = /\b(?:TC|SC|AC|ENG|REQ|JIRA|PR|CV|CVE|BR|SM|UR)[\s#_-]*\d+\b|\b(?:sprint|release|build|deploy)\s*(?:#|v)?\d|\bv\d+(?:\.\d+)+|\b\d+\s*\/\s*\d+\s*(?:stories|tests|acs)\b/i;
        if (fixtureIdentifier.test(safeLabel)) safeLabel = 'N/A';
        if (safeLabel !== text.trim()) label.textContent = safeLabel || 'N/A';
      });

      surface.querySelectorAll<HTMLElement>('.pl-category-head-title').forEach((label) => {
        const text = label.textContent || '';
        const safeLabel = text.replace(/\(\s*\d+\s*\)/g, '(N/A)');
        if (safeLabel !== text) label.textContent = safeLabel;
      });

      surface.querySelectorAll<HTMLButtonElement | HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>(
        'button, input, select, textarea',
      ).forEach((control) => {
        if (!control.closest('.ps-home-btn, .pl-home-btn, .ps-section-head') && !control.disabled) control.disabled = true;
      });
    };

    replaceFixtureValues();
    const observer = new MutationObserver(replaceFixtureValues);
    observer.observe(surface, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ['disabled'] });
    return () => observer.disconnect();
  }, [suppressingFixtures]);

  const handleClickCapture = (event: React.MouseEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement;
    if (target.closest('[data-api-live-action="true"]')) return;
    // The persisted RI workspace is a real API-backed workflow, not a fixture.
    if (target.closest('.ri-workflow')) return;
    if (target.closest('.ps-home-btn, .pl-home-btn, .ps-section-head')) return;
    const button = target.closest('button');
    const label = button?.getAttribute('aria-label') || button?.textContent?.trim() || '';
    if (button && !button.disabled && /\bask\s*ri\b/i.test(label)) return;

    const withinCard = target.closest('.card');
    const interactive = target.closest('button, a, [role="button"], [role="link"], input, select, textarea, .action-item, .tag, .ps-section-head, .pl-category-add-btn, .pl-item-content');
    if (!withinCard && !interactive) return;

    event.preventDefault();
    event.stopPropagation();
    setNotice(`${label || 'This card'} is preview-only; no live change was made.`);
  };

  return (
    <div ref={surfaceRef} className={className} onClickCapture={handleClickCapture}>
      {notice && <div className="tag" role="status" aria-live="polite" style={{ marginBottom: 10 }}>{notice}</div>}
      <div className={suppressingFixtures ? 'demo-content-disabled' : undefined}>{children}</div>
    </div>
  );
};
