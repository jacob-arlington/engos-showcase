import React, { useState } from 'react';
import { BarChart2, Users, Zap } from 'lucide-react';
import type { SeedCard } from '../ui/ApiSeedSurface';
import { ModalShell } from '../ui/ModalShell';

export type TeamVelocityTab = 'velocity' | 'sprint' | 'capacity';

export const TeamVelocityModal: React.FC<{
  initialTab: TeamVelocityTab;
  scopeName: string;
  velocity?: SeedCard;
  sprint?: SeedCard;
  progress?: SeedCard;
  capacity?: SeedCard;
  allocation?: SeedCard;
  suggestions?: SeedCard;
  loading: boolean;
  error?: string;
  onRefresh: () => void;
  onClose: () => void;
}> = ({ initialTab, scopeName, velocity, sprint, progress, capacity, allocation, suggestions, loading, error, onRefresh, onClose }) => {
  const [tab, setTab] = useState<TeamVelocityTab>(initialTab);
  const card = tab === 'velocity' ? velocity : tab === 'sprint' ? sprint : capacity;
  const evidence = suggestions?.provenance?.sprint_item_evidence;
  const total = evidence?.blocked_total ?? (evidence?.blocked_complete ? evidence.blocked_items?.length : null);
  const blockedItems = evidence?.blocked_items;
  const matchingBlockers = Number.isInteger(total) && total != null && total >= 0
    && String(total) === String(sprint?.metric.value) && Array.isArray(blockedItems)
    && blockedItems.length <= total;

  return <div data-api-live-action="true"><ModalShell
    title="Team sprint evidence"
    dialogLabel="Team sprint evidence"
    icon={<BarChart2 size={16} />}
    tabs={[
      { id: 'velocity', label: 'Velocity', icon: <BarChart2 size={13} /> },
      { id: 'sprint', label: 'Sprint Health', icon: <Zap size={13} /> },
      { id: 'capacity', label: 'Capacity', icon: <Users size={13} /> },
    ]}
    activeTab={tab}
    onTabChange={value => setTab(value as TeamVelocityTab)}
    onClose={onClose}
  >
    <p>{scopeName} · Read-only imported evidence. No provider data is changed here.</p>
    <button className="low-btn" onClick={onRefresh} disabled={loading}>Refresh evidence</button>
    {loading ? <p role="status">Loading project evidence...</p>
      : error ? <p role="alert">{error}</p>
      : !card ? <p role="status">No project evidence is available for this view.</p>
      : <>
        <h3>{card.title}: {card.metric.value} {card.metric.label}</h3>
        <p>{card.description}</p>
        {card.details?.length ? <dl>{card.details.map((detail, index) => <React.Fragment key={`${detail.label}-${index}`}>
          <dt>{detail.label}</dt><dd>{detail.value}</dd>
        </React.Fragment>)}</dl> : null}
        {tab === 'velocity' && velocity?.velocity_analysis?.history.length ? <>
          <h4>Completed sprint history</h4>
          <ul>{velocity.velocity_analysis.history.map(item => <li key={`${item.resource_id}:${item.sprint_id}`}>
            {item.source === 'jira' ? 'Jira' : 'Azure DevOps'} · {item.team} / {item.name}: {item.completed_points} {velocity.velocity_analysis?.unit}
          </li>)}</ul>
          {velocity.velocity_analysis.history_truncated && <p>Showing the latest 100 samples.</p>}
        </> : null}
        {tab === 'sprint' && <>
          <h4>Current sprint progress</h4>
          {progress?.details?.length ? <dl>{progress.details.map((detail, index) => <React.Fragment key={`${detail.label}-${index}`}>
            <dt>{detail.label}</dt><dd>{detail.value}</dd>
          </React.Fragment>)}</dl> : <p>{progress?.description ?? 'Current sprint progress is unavailable.'}</p>}
          <h4>Blocked items</h4>
          {matchingBlockers && blockedItems
            ? blockedItems.length
              ? <><ul>{blockedItems.map((item, index) => <li key={`${item.id}-${index}`}>{item.id}{item.title && item.title !== item.id ? ` · ${item.title}` : ''}</li>)}</ul>
                {total > blockedItems.length && <p>Showing {blockedItems.length} of {total} blocked items.</p>}</>
              : total === 0 ? <p>No blocked items in the selected current sprint evidence.</p>
                : <p>No item details are available for the {total} blocked items.</p>
            : <p>Blocked item details are unavailable for the selected sprint evidence.</p>}
        </>}
        {tab === 'capacity' && <>
          <h4>Engineer allocation</h4>
          {allocation ? <><p>{allocation.metric.value} {allocation.metric.label}</p><p>{allocation.description}</p>
            {allocation.details?.length ? <dl>{allocation.details.map((detail, index) => <React.Fragment key={`${detail.label}-${index}`}>
              <dt>{detail.label}</dt><dd>{detail.value}</dd>
            </React.Fragment>)}</dl> : null}</>
            : <p>Allocation evidence is unavailable for this scope.</p>}
        </>}
      </>}
  </ModalShell></div>;
};
