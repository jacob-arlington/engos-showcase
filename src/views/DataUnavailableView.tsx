import React from 'react';
import { useAppStore } from '../store';
import './views.css';
import './components.css';

interface DataUnavailableViewProps {
  title: string;
  detail: string;
}

export const DataUnavailableView: React.FC<DataUnavailableViewProps> = ({ title, detail }) => {
  const { canAccessView, setView } = useAppStore();
  const canOpenRI = canAccessView('intelligence');

  return (
    <section className="view">
      <div className="top-actions">
        <span className="tag">Live data unavailable</span>
      </div>
      <article className="card" style={{ maxWidth: 760, margin: '48px auto' }}>
        <div className="card-head">
          <div>
            <h1 className="card-title" style={{ fontSize: '1.25rem' }}>{title}</h1>
            <div className="card-sub">This area has no live data API yet.</div>
          </div>
        </div>
        <p className="tiny" style={{ lineHeight: 1.7, marginTop: 12 }}>{detail}</p>
        {canOpenRI && (
          <button className="primary" style={{ marginTop: 16 }} onClick={() => setView('intelligence')}>
            Open Requirements Intelligence
          </button>
        )}
      </article>
    </section>
  );
};
