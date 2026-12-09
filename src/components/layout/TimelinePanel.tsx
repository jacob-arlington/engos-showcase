import React, { useState } from 'react';
import {
  Clock, RefreshCw, FilePlus, Pencil, PenLine,
  GitMerge, ArrowRight, Repeat2,
} from 'lucide-react';
import { useAppStore } from '../../store';
import { useScrollbar } from '../../hooks/useScrollbar';
import './TimelinePanel.css';

type EventType = 'status_change' | 'create' | 'edit' | 'rename' | 'merge' | 'move' | 'convert';

interface TimelineEvent {
  id: string;
  type: EventType;
  actor: string;
  action: string;
  subject: string;
  connector?: string;
  target?: string;
  time: string;
}

const EVENT_ICONS: Record<EventType, React.ReactNode> = {
  status_change: <RefreshCw size={13} />,
 create:<FilePlus size={13} />,
 edit:<Pencil size={13} />,
 rename:<PenLine size={13} />,
 merge:<GitMerge size={13} />,
 move:<ArrowRight size={13} />,
 convert:<Repeat2 size={13} />,
};

const MOCK_EVENTS: TimelineEvent[] = [
 {
 id: 'e1', type: 'create',
 actor: 'You', action: 'drafted',
 subject: 'REQ-144: Multi-level approval routing',
 time: '6m ago',
 },
 {
 id: 'e2', type: 'status_change',
 actor: 'RI Chat', action: 'generated 4 ACs for',
 subject: 'REQ-143', connector: '-', target: 'Audit trail completeness',
 time: '14m ago',
 },
 {
 id: 'e3', type: 'edit',
 actor: 'You', action: 'refined acceptance criteria on',
 subject: 'REQ-142: Expense threshold override',
 time: '28m ago',
 },
 {
 id: 'e4', type: 'merge',
 actor: 'RI Chat', action: 'detected conflict between',
 subject: 'REQ-142', connector: '&', target: 'Business Rule BR-034',
 time: '32m ago',
 },
 {
 id: 'e5', type: 'convert',
 actor: 'You', action: 'promoted 3 stories from',
 subject: 'Clarify', connector: '->', target: 'Draft phase',
 time: '1h ago',
 },
 {
 id: 'e6', type: 'move',
 actor: 'You', action: 'moved',
 subject: 'JIRA-8842', connector: 'into', target: 'Sprint 25 backlog',
 time: '2h ago',
 },
 {
 id: 'e7', type: 'create',
 actor: 'RI Chat', action: 'identified 3 edge cases & 2 gaps in',
 subject: 'REQ-145: Delegation of authority matrix',
 time: '4h ago',
 },
 {
 id: 'e8', type: 'rename',
 actor: 'Sarah L.', action: 'updated business rule',
 subject: 'BR-008: PO approval threshold',
 time: '5h ago',
 },
 {
 id: 'e9', type: 'edit',
 actor: 'You', action: 'annotated stakeholder transcript for',
 subject: 'REQ-143: SAP Concur integration spec',
 time: 'Yesterday',
 },
 {
 id: 'e10', type: 'convert',
 actor: 'RI Chat', action: 'suggested splitting',
 subject: 'REQ-142', connector: 'into', target: '2 independent stories',
 time: 'Yesterday',
 },
];

export const TimelinePanel: React.FC = () => {
 const { timelineHidden } = useAppStore();
 const listRef = useScrollbar<HTMLDivElement>();
 const [events] = useState<TimelineEvent[]>(MOCK_EVENTS);

 return (
<aside className={`timeline-panel chrome${timelineHidden ? ' timeline-panel--hidden' : ''}`}>
<div className="timeline-header">
<div className="timeline-header-left">
<Clock size={14} />
<span className="lbl">Timeline</span>
</div>
<span className="timeline-count">{events.length}</span>
</div>

<div className="timeline-content scrollable" ref={listRef}>
<div className="timeline-list">
 {events.map((event, i) => (
<div key={event.id} className={`tl-event${i === events.length -1 ? ' last' : ''}`}>
<div className="tl-left">
<div className={`tl-icon tl-icon--${event.type}`}>
 {EVENT_ICONS[event.type]}
</div>
 {i< events.length -1 &&<div className="tl-connector" />}
</div>

<div className="tl-body">
<p className="tl-text">
<span className="tl-actor">{event.actor}</span>
 {' '}
<span className="tl-action">{event.action}</span>
 {' '}
<span className="tl-subject">{event.subject}</span>
 {event.connector && (
<>
 {' '}
<span className="tl-action">{event.connector}</span>
 {' '}
<span className="tl-subject">{event.target}</span>
</>
 )}
</p>
<span className="tl-time">{event.time}</span>
</div>
</div>
 ))}
</div>
</div>
</aside>
 );
};
