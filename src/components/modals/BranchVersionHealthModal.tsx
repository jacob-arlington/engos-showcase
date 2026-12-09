import React from 'react';
import { GitBranch, GitCommit, Tag } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';

type Tab = 'branches' | 'commits' | 'versions';

interface BranchEntry {
  name: string;
  commit: string;
  protected: boolean;
}

const detailValue = (card: SeedCard | undefined, label: string) =>
  card?.details?.find((detail) => detail.label === label)?.value ?? 'N/A';

const branchEntries = (card: SeedCard | undefined): BranchEntry[] => (card?.details ?? []).flatMap((detail) => {
  const match = detail.value.match(/^([0-9a-f]{12}) · (protected|unprotected)$/i);
  return match ? [{ name: detail.label, commit: match[1], protected: match[2].toLowerCase() === 'protected' }] : [];
});

const aggregateReleaseLabels = new Set(['Release records observed', 'Completed release inventory syncs']);
const requiredCheckSummaryLabel = 'Current required-check outcomes (default branch tips)';
const requiredCheckOutcomePattern = /^(passed|failed|pending|stale|missing|unknown) · [0-9a-f]{12}$/i;

export const BranchVersionHealthModal: React.FC<{
  initialTab?: Tab;
  onClose: () => void;
  branchCard?: SeedCard;
  releaseCard?: SeedCard;
}> = ({ initialTab = 'branches', onClose, branchCard, releaseCard }) => {
  const [tab, setTab] = React.useState<Tab>(initialTab);
  const branches = branchEntries(branchCard);
  const requiredCheckSummary = detailValue(branchCard, requiredCheckSummaryLabel);
  const requiredCheckDetails = (branchCard?.details ?? []).filter((detail) =>
    detail.label !== requiredCheckSummaryLabel && requiredCheckOutcomePattern.test(detail.value),
  );
  const releases = (releaseCard?.details ?? []).filter((detail) => !aggregateReleaseLabels.has(detail.label));
  const tabs = [
    { id: 'branches', label: 'Branches', icon: <GitBranch size={13} /> },
    { id: 'commits', label: 'Commits', icon: <GitCommit size={13} /> },
    { id: 'versions', label: `Versions (${releaseCard?.metric.value ?? 'N/A'})`, icon: <Tag size={13} /> },
  ];

  return (
    <ModalShell
      title="Branch & Version Health"
      dialogLabel="Branch & Version Health"
      icon={<GitBranch size={16} />}
      tabs={tabs}
      activeTab={tab}
      onTabChange={(value) => setTab(value as Tab)}
      onClose={onClose}
    >
      {tab === 'branches' && (
        <>
          <div className="dm-stats-row">
            <div className="dm-stat"><div className="dm-stat-label">Tracked branches</div><div className="dm-stat-val">{branchCard?.metric.value ?? 'N/A'}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Repositories covered</div><div className="dm-stat-val">{detailValue(branchCard, 'Repositories covered')}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Protected</div><div className="dm-stat-val">{detailValue(branchCard, 'Provider-reported protected')}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Unprotected</div><div className="dm-stat-val">{detailValue(branchCard, 'Provider-reported unprotected')}</div></div>
          </div>
          <div className="dm-section-title">Default-branch policy · provider configuration only</div>
          <div className="dm-card-list">
            {[
              ['Selected default branches', 'Selected default branches'],
              ['Active ruleset types', 'Default-branch active ruleset types'],
              ['Ruleset-required checks', 'Default-branch ruleset required checks'],
              ['Required deployment environments', 'Required deployment environments (rulesets)'],
              ['Classic protection detail', 'Classic protection detail'],
              ['Classic required checks', 'Classic required status checks'],
            ].map(([label, key]) => (
              <div className="dm-card" key={key}>
                <div className="dm-card-head">
                  <div className="dm-card-title">{label}</div>
                  <div className="dm-card-sub" style={{ marginTop: '3px' }}>{detailValue(branchCard, key)}</div>
                </div>
              </div>
            ))}
          </div>
          <div className="dm-section-title">Required check outcomes · exact default-branch tip</div>
          <div className="dm-card-list">
            <div className="dm-card">
              <div className="dm-card-title">Current provider snapshot</div>
              <div className="dm-card-sub" style={{ marginTop: '3px' }}>{requiredCheckSummary}</div>
            </div>
            {requiredCheckDetails.map((check) => (
              <div className="dm-card" key={check.label}>
                <div className="dm-card-head">
                  <div className="dm-card-title">{check.label}</div>
                  <div className="dm-card-sub" style={{ marginTop: '3px' }}>{check.value}</div>
                </div>
              </div>
            ))}
          </div>
          <div className="dm-section-title">Current branch inventory · latest eight details</div>
          {branches.length > 0 ? (
            <div className="dm-card-list">
              {branches.map((branch) => (
                <div className="dm-card" key={`${branch.name}:${branch.commit}`}>
                  <div className="dm-card-head">
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div className="dm-card-title" style={{ fontFamily: 'monospace' }}>{branch.name}</div>
                      <div className="dm-card-sub" style={{ marginTop: '3px' }}>Provider tip commit · {branch.commit}</div>
                    </div>
                    <span style={{ color: branch.protected ? 'var(--green)' : 'var(--amber)', fontSize: '0.72rem', fontWeight: 600 }}>
                      {branch.protected ? 'protected' : 'unprotected'}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <div className="dm-empty">{branchCard?.description ?? 'N/A · Connect and select a GitHub repository, then sync its branch inventory.'}</div>
          )}
          <div className="dm-empty" style={{ marginTop: '8px' }}>
            {branchCard?.metric.value !== 'N/A'
              ? 'Check outcomes apply only to the exact provider-reported default-branch tip SHA; they do not establish pull-request mergeability or release authorization. Stale-branch age and merge-base comparisons are not collected.'
              : 'Branch protection does not imply that required checks have passed.'}
          </div>
        </>
      )}

      {tab === 'commits' && (
        <div className="dm-empty">
          <GitCommit size={22} />
          <span>N/A · Commit activity, authorship, and AI-versus-human attribution are not collected by the current integrations.</span>
        </div>
      )}

      {tab === 'versions' && (
        <>
          <div className="dm-stats-row">
            <div className="dm-stat"><div className="dm-stat-label">Release records</div><div className="dm-stat-val">{releaseCard?.metric.value ?? 'N/A'}</div></div>
            <div className="dm-stat"><div className="dm-stat-label">Inventory syncs</div><div className="dm-stat-val">{detailValue(releaseCard, 'Completed release inventory syncs')}</div></div>
          </div>
          <div className="dm-section-title">Provider release inventory</div>
          {releases.length > 0 ? (
            <div className="dm-card-list">
              {releases.map((release) => (
                <div className="dm-card" key={release.label}>
                  <div className="dm-card-title">{release.label}</div>
                  <div className="dm-card-sub" style={{ marginTop: '3px' }}>{release.value}</div>
                </div>
              ))}
            </div>
          ) : (
            <div className="dm-empty">{releaseCard?.description ?? 'N/A · No current provider release inventory is available.'}</div>
          )}
          <div className="dm-empty" style={{ marginTop: '8px' }}>Provider release metadata does not prove deployment, approval, or rollout safety.</div>
        </>
      )}
    </ModalShell>
  );
};
