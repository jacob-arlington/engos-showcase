import React, { useState, useRef, useEffect, useCallback } from 'react';
import { createPortal } from 'react-dom';
import './CustomSelect.css';

type OptionItem = { value: string; label: string };

function parseOptions(children: React.ReactNode): OptionItem[] {
  const items: OptionItem[] = [];
  React.Children.forEach(children, (child) => {
    if (!React.isValidElement(child)) return;
    if (child.type === 'option') {
      const p = child.props as { value?: unknown; children?: React.ReactNode };
      items.push({ value: String(p.value ?? ''), label: String(p.children ?? p.value ?? '') });
    }
  });
  return items;
}

interface Props {
  value?: string;
  defaultValue?: string;
  onChange?: (e: React.ChangeEvent<HTMLSelectElement>) => void;
  children: React.ReactNode;
  className?: string;
  ariaLabel?: string;
  style?: React.CSSProperties;
  disabled?: boolean;
  portal?: boolean;
}

const CustomSelect: React.FC<Props> = ({
  value: valueProp,
  defaultValue,
  onChange,
  children,
  className = '',
  ariaLabel,
  style,
  disabled,
  portal,
}) => {
  const options = parseOptions(children);
  const controlled = valueProp !== undefined;
  const [local, setLocal] = useState(String(defaultValue ?? options[0]?.value ?? ''));
  const [open, setOpen] = useState(false);
  const [ddStyle, setDdStyle] = useState<React.CSSProperties>({});
  const ref = useRef<HTMLDivElement>(null);

  const current = controlled ? String(valueProp) : local;

  const recalc = useCallback(() => {
    if (!ref.current) return;
    const r = ref.current.getBoundingClientRect();
    setDdStyle({ position: 'fixed', top: r.bottom + 6, left: r.left, width: r.width });
  }, []);

  const label = options.find((o) => o.value === current)?.label ?? current;

  const toggle = useCallback(() => {
    if (disabled) return;
    const next = !open;
    if (next) recalc();
    setOpen(next);
  }, [disabled, open, recalc]);

  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const scrollHandler = () => { if (open) recalc(); };
    document.addEventListener('mousedown', handler);
    window.addEventListener('scroll', scrollHandler, true);
    window.addEventListener('resize', scrollHandler);
    return () => {
      document.removeEventListener('mousedown', handler);
      window.removeEventListener('scroll', scrollHandler, true);
      window.removeEventListener('resize', scrollHandler);
    };
  }, [open, recalc]);

  const pick = (val: string) => {
    if (!controlled) setLocal(val);
    setOpen(false);
    onChange?.({ target: { value: val } } as React.ChangeEvent<HTMLSelectElement>);
  };

 const dropdown = open ? (
<ul className="cs-dropdown" role="listbox" style={portal ? ddStyle : undefined}>
 {options.map((opt) => (
<li
 key={opt.value}
 role="option"
 aria-selected={opt.value === current}
 className={`cs-option${opt.value === current ? ' cs-option--active' : ''}`}
 onMouseDown={() => pick(opt.value)}
 >
 {opt.label}
</li>
 ))}
</ul>
 ) : null;

 const dd = portal && dropdown ? createPortal(dropdown, document.body) : dropdown;

 return (
<div
 ref={ref}
 className={`cs-wrap${className ? ' ' + className : ''}${open ? ' cs-open' : ''}${disabled ? ' cs-disabled' : ''}`}
 style={style}
 >
<button
  type="button"
  className="cs-trigger"
  aria-label={ariaLabel}
  aria-haspopup="listbox"
  aria-expanded={open}
  onClick={toggle}
>
<span className="cs-label">{label}</span>
<span className="cs-chevron" aria-hidden="true">▾</span>
</button>
 {dd}
</div>
 );
};

export default CustomSelect;
