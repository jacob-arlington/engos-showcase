import React from 'react';
import { Clock } from 'lucide-react';
import { useAppStore } from '../../store';
import './TimelinePanel.css';

export const UnavailableTimelinePanel: React.FC = () => {
  const { timelineHidden } = useAppStore();
  return (
    <aside className={`timeline-panel chrome${timelineHidden ? ' timeline-panel--hidden' : ''}`}>
      <div className="timeline-header">
        <div className="timeline-header-left"><Clock size={14} /><span className="lbl">Activity</span></div>
        <span className="timeline-count">—</span>
      </div>
      <div className="timeline-content scrollable">
        <div className="timeline-list">
          <p className="tl-text">Activity history is not connected to a live feed yet.</p>
        </div>
      </div>
    </aside>
  );
};
