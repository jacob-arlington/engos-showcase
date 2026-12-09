import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle, CircleAlert, ClipboardCheck, LoaderCircle, RefreshCw, XCircle } from 'lucide-react';
import { apiRequest } from '../../api/client';
import { AutomationArtifactsPanel } from './AutomationArtifactsPanel';
import { ModalShell } from '../ui/ModalShell';
import './GeneratedTestCaseReviewModal.css';

interface GeneratedCaseReview {
  id: string;
  decision: 'approved' | 'rejected' | 'needs_changes' | string;
  comment: string;
  reviewer_name: string;
  reviewed_at: string | null;
  is_current: boolean;
  stale: boolean;
}

interface GeneratedCaseAssignment {
  id: string;
  action: 'assigned' | 'unassigned' | string;
  assigned_user_id: string | null;
  assigned_user_name: string;
  assigned_by_name: string;
  assigned_at: string | null;
  is_current: boolean;
}

interface GeneratedCase {
  id: string;
  title: string;
  test_type: string;
  steps: string[];
  expected_result: string;
  requirement_title: string;
  acceptance_criterion_text: string;
  project_name: string;
  status: string;
  stale: boolean;
  review: GeneratedCaseReview | null;
  assignment: GeneratedCaseAssignment | null;
}

interface AssignableReviewer {
  id: string;
  name: string;
  role: string;
}

interface GeneratedCaseQueue {
  can_review_generated_test_cases: boolean;
  can_approve_generated_test_cases: boolean;
  can_assign_generated_test_cases: boolean;
  assignable_reviewers: AssignableReviewer[];
  generated_test_cases: GeneratedCase[];
  truncated: boolean;
}

interface GeneratedTestCaseReviewModalProps {
  onClose: () => void;
  projectId: string | null;
  workspaceId: string | null;
  onChanged: () => void;
  initialTab?: 'queue' | 'automation';
}

export const GeneratedTestCaseReviewModal: React.FC<GeneratedTestCaseReviewModalProps> = ({
  onClose,
  projectId,
  workspaceId,
  onChanged,
  initialTab = 'queue',
}) => {
  const [queue, setQueue] = useState<GeneratedCaseQueue | null>(null);
  const [comments, setComments] = useState<Record<string, string>>({});
  const [assigneeTargets, setAssigneeTargets] = useState<Record<string, string>>({});
  const [busyCaseId, setBusyCaseId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<string>(initialTab);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const loadQueue = useCallback(async () => {
    const scope = projectId
      ? `/projects/${encodeURIComponent(projectId)}/ri/test-cases`
      : workspaceId
        ? `/workspaces/${encodeURIComponent(workspaceId)}/ri/test-cases`
        : null;
    if (!scope) {
      setError('Select an API-backed project or workspace to load generated test cases.');
      setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      setQueue(await apiRequest<GeneratedCaseQueue>(scope));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load generated test cases.');
    } finally {
      setLoading(false);
    }
  }, [projectId, workspaceId]);

  useEffect(() => { void loadQueue(); }, [loadQueue]);

  const submitReview = async (testCaseId: string, decision: 'approved' | 'rejected' | 'needs_changes') => {
    setBusyCaseId(testCaseId);
    setError('');
    try {
      await apiRequest(`/ri/test-cases/${encodeURIComponent(testCaseId)}/reviews`, {
        method: 'POST',
        body: JSON.stringify({ decision, comment: comments[testCaseId] ?? '' }),
      });
      onChanged();
      await loadQueue();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save this review.');
    } finally {
      setBusyCaseId(null);
    }
  };

  const submitAssignment = async (testCaseId: string, assignedUserId: string | null) => {
    setBusyCaseId(testCaseId);
    setError('');
    try {
      await apiRequest(`/ri/test-cases/${encodeURIComponent(testCaseId)}/assignments`, {
        method: 'POST',
        body: JSON.stringify({ assigned_user_id: assignedUserId }),
      });
      onChanged();
      await loadQueue();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not update reviewer assignment.');
    } finally {
      setBusyCaseId(null);
    }
  };

  const cases = queue?.generated_test_cases ?? [];
  const pending = cases.filter(item => !item.stale && !(item.review?.is_current && ['approved', 'rejected'].includes(item.review.decision))).length;
  const approved = cases.filter(item => item.review?.is_current && item.review.decision === 'approved').length;
  const returned = cases.filter(item => item.review?.is_current && item.review.decision === 'needs_changes').length;

  return (
    <ModalShell
      title="Generated test & automation review"
      dialogLabel="Generated test & automation review"
      icon={<ClipboardCheck size={16} />}
      tabs={[{ id: 'queue', label: 'RI review queue' }, { id: 'automation', label: 'Automation scripts' }]}
      activeTab={activeTab}
      onTabChange={setActiveTab}
      onClose={onClose}
    >
      {activeTab === 'queue' ? <div className="generated-case-review">
        {queue && <div className="generated-case-review-stats">
          <div><span>Pending decision</span><strong>{pending}</strong></div>
          <div><span>QA approved</span><strong>{approved}</strong></div>
          <div><span>Returned for changes</span><strong>{returned}</strong></div>
        </div>}
        {error && <div className="generated-case-review-error"><CircleAlert size={14} />{error}</div>}
        {loading && <div className="generated-case-review-empty"><LoaderCircle size={15} className="generated-case-review-spin" /> Loading persisted RI test cases…</div>}
        {!loading && cases.length === 0 && <div className="generated-case-review-empty">No persisted generated test-case drafts are in this scope.</div>}
        {!loading && cases.map(item => {
          const isFinal = Boolean(item.review?.is_current && ['approved', 'rejected'].includes(item.review.decision));
          const canRequestChanges = Boolean(queue?.can_review_generated_test_cases && !item.stale && !isFinal && !(item.review?.is_current && item.review.decision === 'needs_changes'));
          const canFinalize = Boolean(queue?.can_approve_generated_test_cases && !item.stale && !isFinal);
          const comment = comments[item.id] ?? '';
          const selectedAssignee = assigneeTargets[item.id] ?? (item.assignment?.is_current ? item.assignment.assigned_user_id ?? '' : '');
          const currentAssignee = item.assignment?.is_current && item.assignment.action === 'assigned' ? item.assignment.assigned_user_id ?? '' : '';
          const canSaveAssignment = Boolean(selectedAssignee ? selectedAssignee !== currentAssignee : currentAssignee);
          return (
            <article className="generated-case-review-card" key={item.id}>
              <div className="generated-case-review-card-head">
                <div>
                  <strong>{item.title}</strong>
                  <div className="generated-case-review-source">{item.project_name} · {item.requirement_title} · {item.test_type}</div>
                </div>
                <span className={`generated-case-review-badge ${item.stale ? 'stale' : item.review?.is_current ? item.review.decision : 'pending'}`}>
                  {item.stale ? 'Stale · regenerate' : item.review?.is_current ? item.review.decision.replace('_', ' ') : 'Pending review'}
                </span>
              </div>
              <div className="generated-case-review-ac"><b>Acceptance criterion:</b> {item.acceptance_criterion_text}</div>
              <div className={`generated-case-review-assignment${item.assignment && !item.assignment.is_current ? ' stale' : ''}`}>
                {item.assignment?.is_current && item.assignment.action === 'assigned'
                  ? `Assigned to ${item.assignment.assigned_user_name} by ${item.assignment.assigned_by_name}`
                  : item.assignment && !item.assignment.is_current
                    ? 'Previous reviewer assignment no longer matches the current test case'
                    : 'No reviewer assigned'}
              </div>
              {queue?.can_assign_generated_test_cases && !item.stale && !isFinal && <div className="generated-case-review-assignment-controls">
                <label>
                  Assign reviewer
                  <select
                    aria-label={`Reviewer assignment for ${item.title}`}
                    value={selectedAssignee}
                    onChange={event => setAssigneeTargets(current => ({ ...current, [item.id]: event.target.value }))}
                  >
                    <option value="">Unassigned</option>
                    {queue.assignable_reviewers.map(reviewer => <option key={reviewer.id} value={reviewer.id}>{reviewer.name} · {reviewer.role}</option>)}
                  </select>
                </label>
                <button
                  className="low-btn"
                  disabled={busyCaseId === item.id || !canSaveAssignment}
                  onClick={() => void submitAssignment(item.id, selectedAssignee || null)}
                >
                  {selectedAssignee ? 'Assign reviewer' : 'Unassign reviewer'}
                </button>
                {busyCaseId === item.id && <LoaderCircle size={14} className="generated-case-review-spin" aria-label="Saving assignment" />}
              </div>}
              <ol>{item.steps.map((step, index) => <li key={`${item.id}-step-${index}`}>{step}</li>)}</ol>
              <div className="generated-case-review-expected"><b>Expected result:</b> {item.expected_result}</div>
              {item.review && <div className={`generated-case-review-history${item.review.is_current ? '' : ' stale'}`}>
                {item.review.is_current ? `${item.review.decision.replace('_', ' ')} by ${item.review.reviewer_name}` : `Previous ${item.review.decision.replace('_', ' ')} decision by ${item.review.reviewer_name} no longer matches the current source`}
                {item.review.comment && <p>{item.review.comment}</p>}
              </div>}
              {(canRequestChanges || canFinalize) && <>
                <label className="generated-case-review-comment">
                  Review comment {canRequestChanges && <small>required for rejection or requested changes</small>}
                  <textarea
                    aria-label={`Review comment for ${item.title}`}
                    value={comment}
                    onChange={event => setComments(current => ({ ...current, [item.id]: event.target.value }))}
                    rows={2}
                    maxLength={2000}
                  />
                </label>
                <div className="generated-case-review-actions">
                  {canRequestChanges && <button className="low-btn" disabled={busyCaseId === item.id || !comment.trim()} onClick={() => void submitReview(item.id, 'needs_changes')}><RefreshCw size={13} /> Request changes</button>}
                  {canFinalize && <>
                    <button className="low-btn" disabled={busyCaseId === item.id} onClick={() => void submitReview(item.id, 'approved')}><CheckCircle size={13} /> Approve</button>
                    <button className="low-btn" disabled={busyCaseId === item.id || !comment.trim()} onClick={() => void submitReview(item.id, 'rejected')}><XCircle size={13} /> Reject</button>
                  </>}
                  {busyCaseId === item.id && <LoaderCircle size={14} className="generated-case-review-spin" aria-label="Saving review" />}
                </div>
              </>}
            </article>
          );
        })}
        {queue?.truncated && <div className="generated-case-review-footnote">Showing the newest 500 drafts. Narrow the project scope to see older cases.</div>}
        {!loading && queue && !queue.can_review_generated_test_cases && <div className="generated-case-review-footnote">Your workspace role can view this queue but cannot record QA decisions.</div>}
      </div> : <AutomationArtifactsPanel projectId={projectId} workspaceId={workspaceId} onChanged={onChanged} />}
    </ModalShell>
  );
};
