import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle, ClipboardCheck, History, XCircle } from 'lucide-react';
import { apiRequest } from '../../api/client';
import { ModalShell } from '../ui/ModalShell';
import './TestReviewModal.css';

type EvidenceKind = 'pipeline_test_run' | 'junit_report';
type ReviewDecision = 'approved' | 'rejected' | 'needs_changes';

interface ReviewQueueItem {
  project_id: string;
  project_name: string;
  evidence_kind: EvidenceKind;
  evidence_id: string;
  evidence_fingerprint: string;
  title: string;
  source_name: string;
  test_count: number;
  passed_count: number;
  failed_count: number;
  error_count: number | null;
  skipped_count?: number;
  recorded_source_at: string | null;
  latest_decision: ReviewDecision | null;
  latest_reviewer: string | null;
  latest_recorded_at: string | null;
  latest_comment: string;
}

interface ReviewHistoryItem {
  id: string;
  project_id: string;
  project_name: string;
  evidence_title: string;
  source_name: string;
  test_count: number;
  passed_count: number;
  failed_count: number;
  error_count: number | null;
  skipped_count?: number;
  decision: ReviewDecision;
  comment: string;
  reviewer_name: string;
  recorded_at: string | null;
  is_current: boolean;
}

interface TestReviewResponse {
  can_review: boolean;
  can_approve: boolean;
  queue: ReviewQueueItem[];
  history: ReviewHistoryItem[];
}

interface TestReviewModalProps {
  projectId?: string;
  workspaceId?: string;
  initialTab?: 'queue' | 'history';
  onClose: () => void;
  onChanged?: () => void;
}

const formatDate = (value: string | null) => {
  if (!value) return 'N/A';
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? 'N/A' : date.toLocaleString();
};

const decisionLabel = (decision: ReviewDecision) => decision.replace('_', ' ');

export const TestReviewModal: React.FC<TestReviewModalProps> = ({
  projectId,
  workspaceId,
  initialTab = 'queue',
  onClose,
  onChanged,
}) => {
  const [tab, setTab] = useState<'queue' | 'history'>(initialTab);
  const [data, setData] = useState<TestReviewResponse | null>(null);
  const [loading, setLoading] = useState(Boolean(projectId || workspaceId));
  const [error, setError] = useState('');
  const [busyKey, setBusyKey] = useState('');
  const [comments, setComments] = useState<Record<string, string>>({});
  const [reloadRevision, setReloadRevision] = useState(0);
  const scopePath = projectId
    ? `/projects/${encodeURIComponent(projectId)}/quality/test-reviews`
    : workspaceId
      ? `/workspaces/${encodeURIComponent(workspaceId)}/quality/test-reviews`
      : '';

  const load = useCallback(async (signal?: AbortSignal) => {
    if (!scopePath) {
      setData(null);
      setLoading(false);
      setError('Select a project or workspace backed by the onboarding connection to review test evidence.');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const response = await apiRequest<TestReviewResponse>(scopePath, { signal });
      if (!signal?.aborted) setData(response);
    } catch (loadError) {
      if (!signal?.aborted) setError(loadError instanceof Error ? loadError.message : 'Test review data could not be loaded.');
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, [scopePath]);

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, [load, reloadRevision]);

  const submitDecision = async (item: ReviewQueueItem, decision: ReviewDecision) => {
    const key = `${item.project_id}:${item.evidence_kind}:${item.evidence_id}`;
    setBusyKey(key);
    setError('');
    try {
      await apiRequest(
        `/projects/${encodeURIComponent(item.project_id)}/quality/test-reviews`,
        {
          method: 'POST',
          body: JSON.stringify({
            evidence_kind: item.evidence_kind,
            evidence_id: item.evidence_id,
            evidence_fingerprint: item.evidence_fingerprint,
            decision,
            comment: comments[key] ?? '',
          }),
        },
      );
      setComments((previous) => ({ ...previous, [key]: '' }));
      setReloadRevision((revision) => revision + 1);
      onChanged?.();
    } catch (submitError) {
      setError(submitError instanceof Error ? submitError.message : 'The review decision could not be saved.');
    } finally {
      setBusyKey('');
    }
  };

  const items = tab === 'queue' ? data?.queue ?? [] : data?.history ?? [];
  const tabs = [
    { id: 'queue', label: `Review queue${data?.queue.length ? ` (${data.queue.length})` : ''}`, icon: <ClipboardCheck size={13} /> },
    { id: 'history', label: `History${data?.history.length ? ` (${data.history.length})` : ''}`, icon: <History size={13} /> },
  ];

  return (
    <ModalShell
      title="Test Result Reviews"
      dialogLabel="Test Result Reviews"
      icon={<CheckCircle size={16} />}
      tabs={tabs}
      activeTab={tab}
      onTabChange={(nextTab) => setTab(nextTab as typeof tab)}
      onClose={onClose}
    >
      {error && <div className="test-review-error" role="alert">{error}</div>}
      {loading && <div className="test-review-empty" role="status">Loading current test evidence and review history…</div>}
      {!loading && !error && tab === 'queue' && !data?.queue.length && (
        <div className="test-review-empty">No current unreviewed test evidence. Complete selected Azure Pipelines runs, GitHub Actions JUnit runs, and uploaded JUnit reports appear here. Some sources may be unavailable or syncing.</div>
      )}
      {!loading && !error && tab === 'history' && !data?.history.length && (
        <div className="test-review-empty">No persisted test review decisions yet.</div>
      )}
      {!loading && Boolean(items.length) && (
        <div className="test-review-list">
          {tab === 'queue'
            ? (data?.queue ?? []).map((item) => {
              const key = `${item.project_id}:${item.evidence_kind}:${item.evidence_id}`;
              return (
                <article className="test-review-card" key={key}>
                  <div className="test-review-card-head">
                    <div>
                      <strong>{item.title}</strong>
                      <div className="test-review-source">{item.source_name}{projectId ? '' : ` · ${item.project_name}`}</div>
                    </div>
                    <span className={`test-review-badge ${item.latest_decision === 'needs_changes' ? 'attention' : ''}`}>
                      {item.latest_decision ? decisionLabel(item.latest_decision) : 'Pending review'}
                    </span>
                  </div>
                  <div className="test-review-counts">
                    <span>{item.test_count} tests</span><span>{item.passed_count} passed</span><span>{item.failed_count} failed</span>
                    {item.error_count !== null && <span>{item.error_count} errors</span>}
                    {typeof item.skipped_count === 'number' && <span>{item.skipped_count} skipped</span>}
                  </div>
                  <div className="test-review-source">Evidence observed {formatDate(item.recorded_source_at)}</div>
                  {item.latest_reviewer && <div className="test-review-note">Last review: {decisionLabel(item.latest_decision!)} by {item.latest_reviewer} · {formatDate(item.latest_recorded_at)}</div>}
                  {item.latest_comment && <div className="test-review-note">{item.latest_comment}</div>}
                  {data?.can_review && (
                    <>
                      <label className="test-review-comment">
                        <span>Review note <small>optional</small></span>
                        <textarea
                          value={comments[key] ?? ''}
                          maxLength={2000}
                          onChange={(event) => setComments((previous) => ({ ...previous, [key]: event.target.value }))}
                          placeholder="Add a concise review note"
                        />
                      </label>
                      <div className="test-review-actions">
                        <button className="uat-action-button low-btn" disabled={busyKey === key} onClick={() => void submitDecision(item, 'needs_changes')}>
                          <XCircle size={13} /> Request changes
                        </button>
                        {data.can_approve && <>
                          <button className="uat-action-button low-btn" disabled={busyKey === key} onClick={() => void submitDecision(item, 'rejected')}>
                            Reject
                          </button>
                          <button className="uat-action-button wide-btn" disabled={busyKey === key} onClick={() => void submitDecision(item, 'approved')}>
                            <CheckCircle size={13} /> Approve
                          </button>
                        </>}
                      </div>
                    </>
                  )}
                </article>
              );
            })
            : (data?.history ?? []).map((item) => (
              <article className="test-review-card" key={item.id}>
                <div className="test-review-card-head">
                  <div>
                    <strong>{item.evidence_title}</strong>
                    <div className="test-review-source">{item.source_name}{projectId ? '' : ` · ${item.project_name}`}</div>
                  </div>
                  <span className={`test-review-badge ${item.decision === 'approved' ? 'approved' : item.decision === 'rejected' ? 'rejected' : 'attention'}`}>
                    {decisionLabel(item.decision)}
                  </span>
                </div>
                <div className="test-review-counts">
                  <span>{item.test_count} tests</span><span>{item.passed_count} passed</span><span>{item.failed_count} failed</span>
                  {item.error_count !== null && <span>{item.error_count} errors</span>}
                  {typeof item.skipped_count === 'number' && <span>{item.skipped_count} skipped</span>}
                </div>
                <div className="test-review-note">{item.reviewer_name} · {formatDate(item.recorded_at)} · {item.is_current ? 'current evidence' : 'historical or changed evidence'}</div>
                {item.comment && <div className="test-review-note">{item.comment}</div>}
              </article>
            ))}
        </div>
      )}
      {data && !data.can_review && !loading && tab === 'queue' && Boolean(data.queue.length) && (
        <div className="test-review-footnote">Read-only for your role. A QA Engineer can request changes; a QA Lead or Admin can approve or reject.</div>
      )}
    </ModalShell>
  );
};
