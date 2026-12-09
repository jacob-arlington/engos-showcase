import React, { useState } from 'react';
import { AlertTriangle } from 'lucide-react';
import './Card.css';

interface CardProps {
  children: React.ReactNode;
  span?: 3 | 4 | 6 | 8 | 12;
  className?: string;
}

export const Card: React.FC<CardProps> = ({ children, span = 4, className = '' }) => {
  const [alerted, setAlerted] = useState(false);

  return (
    <article className={`card span-${span} ${className}`}>
      {children}
      <button
        className={`card-alert-btn ${alerted ? 'alerted' : ''}`}
        title="Raise alert"
        onClick={() => { setAlerted(true); setTimeout(() => setAlerted(false), 2000); }}
      >
        <AlertTriangle size={13} />
        {alerted && <span className="alert-tip">Alert raised ✓</span>}
      </button>
    </article>
  );
};

interface CardHeadProps {
  title: string;
  sub?: string;
  children?: React.ReactNode;
}

export const CardHead: React.FC<CardHeadProps> = ({ title, sub, children }) => (
  <div className="card-head">
    <div>
      <div className="card-title">{title}</div>
      {sub && <div className="card-sub">{sub}</div>}
    </div>
    {children}
  </div>
);

interface MetricProps {
  value: string | number;
  unit?: string;
  label?: string;
  color?: string;
}

export const Metric: React.FC<MetricProps> = ({ value, unit, label, color }) => (
  <div className="metric-row">
    <div className="metric-main" style={color ? { color } : undefined}>
      {value}{unit && <span className="unit">{unit}</span>}
    </div>
    {label && <div className="metric-fade">{label}</div>}
  </div>
);

interface LineItemProps {
  label: string;
  value: React.ReactNode;
}

export const LineItem: React.FC<LineItemProps> = ({ label, value }) => (
  <div className="line-item">
    <span>{label}</span>
    <span>{value}</span>
  </div>
);
