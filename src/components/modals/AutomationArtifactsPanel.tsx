import React, { useCallback, useEffect, useState } from 'react';
import { CheckCircle, CircleAlert, LoaderCircle, RefreshCw, WandSparkles, XCircle } from 'lucide-react';
import { apiRequest } from '../../api/client';
import './AutomationArtifactsPanel.css';

interface CaseReview {
  decision: string;
  comment: string;
  reviewer_name: string;
  is_current: boolean;
}

interface FrameworkPair {
  framework: string;
  language: string;
}

interface GeneratedCase {
  id: string;
  title: string;
  requirement_title: string;
  project_name: string;
  project_id: string;
  status: string;
  stale: boolean;
  review: CaseReview | null;
  automation_frameworks: FrameworkPair[];
}

interface AutomationReview {
  decision: string;
  comment: string;
  reviewer_name: string;
  is_current: boolean;
}

interface AutomationAssignment {
  action: 'assigned' | 'unassigned' | 'stale';
  assigned_to_user_id: string | null;
  assigned_to_name: string;
  assigned_by_name: string;
  assigned_at: string | null;
  is_current: boolean;
}

interface ExecutionLink {
  evidence_artifact_id: string;
  evidence_file_name: string;
  outcome: string;
  link_reason: string;
  linked_by_name: string;
  is_current: boolean;
}

interface AutomationArtifact {
  id: string;
  test_case_id: string;
  project_id: string;
  framework: string;
  language: string;
  file_name: string;
  source_code: string;
  missing_context: string[];
  status: string;
  stale: boolean;
  error_message: string | null;
  created_at: string | null;
  review: AutomationReview | null;
  assignment: AutomationAssignment | null;
  execution_links: ExecutionLink[];
}

interface AutomationReviewer {
  id: string;
  display_name: string;
  role: string;
}

interface AutomationQueue {
  can_generate: boolean;
  can_review: boolean;
  can_approve: boolean;
  can_assign: boolean;
  viewer_user_id: string;
  reviewers: AutomationReviewer[];
  reviewers_truncated: boolean;
  automation_artifacts: AutomationArtifact[];
  truncated: boolean;
}

interface JUnitCase {
  case_key: string;
  classname: string;
  name: string;
  outcome: string;
}

interface JUnitReport {
  id: string;
  project_id: string;
  project_name: string;
  file_name: string;
  test_cases: JUnitCase[];
  ambiguous_case_count: number;
}

interface ProviderTestCaseResult {
  source_record_id: string;
  project_id: string;
  project_name: string;
  provider: string;
  case_key: string;
  name: string;
  outcome: string;
  provider_outcome: string;
  completed_at: string | null;
}

interface AutomationArtifactsPanelProps {
  projectId: string | null;
  workspaceId: string | null;
  onChanged: () => void;
}

export const AutomationArtifactsPanel: React.FC<AutomationArtifactsPanelProps> = ({
  projectId,
  workspaceId,
  onChanged,
}) => {
  const [cases, setCases] = useState<GeneratedCase[]>([]);
  const [queue, setQueue] = useState<AutomationQueue | null>(null);
  const [reports, setReports] = useState<JUnitReport[]>([]);
  const [providerResults, setProviderResults] = useState<ProviderTestCaseResult[]>([]);
  const [evidenceTruncated, setEvidenceTruncated] = useState(false);
  const [frameworkTargets, setFrameworkTargets] = useState<Record<string, string>>({});
  const [reportTargets, setReportTargets] = useState<Record<string, string>>({});
  const [caseTargets, setCaseTargets] = useState<Record<string, string>>({});
  const [providerTargets, setProviderTargets] = useState<Record<string, string>>({});
  const [sourceKindTargets, setSourceKindTargets] = useState<Record<string, 'junit' | 'provider'>>({});
  const [reviewComments, setReviewComments] = useState<Record<string, string>>({});
  const [reviewerTargets, setReviewerTargets] = useState<Record<string, string>>({});
  const [linkReasons, setLinkReasons] = useState<Record<string, string>>({});
  const [busyId, setBusyId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    const casePath = projectId
      ? `/projects/${encodeURIComponent(projectId)}/ri/test-cases`
      : workspaceId ? `/workspaces/${encodeURIComponent(workspaceId)}/ri/test-cases` : null;
    const automationPath = projectId
      ? `/projects/${encodeURIComponent(projectId)}/automation-artifacts`
      : workspaceId ? `/workspaces/${encodeURIComponent(workspaceId)}/automation-artifacts` : null;
    const evidencePath = projectId
      ? `/projects/${encodeURIComponent(projectId)}/automation-evidence`
      : workspaceId ? `/workspaces/${encodeURIComponent(workspaceId)}/automation-evidence` : null;
    if (!casePath || !automationPath || !evidencePath) {
      setError('Select an API-backed project or workspace to load automation artifacts.');
      setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const [caseQueue, artifactQueue, evidenceQueue] = await Promise.all([
        apiRequest<{ generated_test_cases: GeneratedCase[] }>(casePath),
        apiRequest<AutomationQueue>(automationPath),
        apiRequest<{
          junit_reports: JUnitReport[];
          provider_results: ProviderTestCaseResult[];
          truncated: boolean;
        }>(evidencePath),
      ]);
      setCases(caseQueue.generated_test_cases);
      setQueue(artifactQueue);
      setReports(evidenceQueue.junit_reports);
      setProviderResults(evidenceQueue.provider_results);
      setEvidenceTruncated(evidenceQueue.truncated);
      setFrameworkTargets(current => {
        const next = { ...current };
        for (const item of caseQueue.generated_test_cases) {
          if (!next[item.id] && item.automation_frameworks.length) {
            const first = item.automation_frameworks[0];
            next[item.id] = `${first.framework}::${first.language}`;
          }
        }
        return next;
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not load automation artifacts.');
    } finally {
      setLoading(false);
    }
  }, [projectId, workspaceId]);

  useEffect(() => { void load(); }, [load]);

  const runAction = async (id: string, action: () => Promise<unknown>, fallback: string) => {
    setBusyId(id);
    setError('');
    try {
      await action();
      onChanged();
      await load();
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : fallback);
    } finally {
      setBusyId(null);
    }
  };

  const generate = (item: GeneratedCase) => {
    const selected = frameworkTargets[item.id] ?? '';
    const [framework, language] = selected.split('::');
    if (!framework || !language) return;
    void runAction(item.id, () => apiRequest(`/ri/test-cases/${encodeURIComponent(item.id)}/automation-artifacts`, {
      method: 'POST',
      body: JSON.stringify({ framework, language }),
    }), 'Could not queue automation generation.');
  };

  const reviewArtifact = (artifact: AutomationArtifact, decision: 'approved' | 'rejected' | 'needs_changes') => {
    void runAction(artifact.id, () => apiRequest(`/automation-artifacts/${encodeURIComponent(artifact.id)}/reviews`, {
      method: 'POST',
      body: JSON.stringify({ decision, comment: reviewComments[artifact.id] ?? '' }),
    }), 'Could not save the automation review.');
  };

  const assignReviewer = (artifact: AutomationArtifact) => {
    const selectedReviewerId = reviewerTargets[artifact.id] ?? (
      artifact.assignment?.is_current && artifact.assignment.action === 'assigned'
        ? artifact.assignment.assigned_to_user_id ?? ''
        : ''
    );
    void runAction(artifact.id, async () => {
      await apiRequest(`/automation-artifacts/${encodeURIComponent(artifact.id)}/assignments`, {
        method: 'POST',
        body: JSON.stringify({ assigned_user_id: selectedReviewerId || null }),
      });
      setReviewerTargets(current => {
        const next = { ...current };
        delete next[artifact.id];
        return next;
      });
    }, 'Could not assign the automation reviewer.');
  };

  const linkExecution = (artifact: AutomationArtifact) => {
    const projectHasJunit = reports.some(item => item.project_id === artifact.project_id);
    const projectHasProviderResults = providerResults.some(item => item.project_id === artifact.project_id);
    const sourceKind = sourceKindTargets[artifact.id] ?? (projectHasJunit || !projectHasProviderResults ? 'junit' : 'provider');
    const linkReason = linkReasons[artifact.id] ?? '';
    if (sourceKind === 'provider') {
      const providerResultId = providerTargets[artifact.id] ?? '';
      const providerResult = providerResults.find(item =>
        item.source_record_id === providerResultId && item.project_id === artifact.project_id,
      );
      if (!providerResult) return;
      void runAction(artifact.id, () => apiRequest(`/automation-artifacts/${encodeURIComponent(artifact.id)}/execution-links`, {
        method: 'POST',
        body: JSON.stringify({
          source_record_id: providerResult.source_record_id,
          case_key: providerResult.case_key,
          link_reason: linkReason,
        }),
      }), 'Could not link the provider test result.');
      return;
    }

    const reportId = reportTargets[artifact.id] ?? '';
    const caseKey = caseTargets[artifact.id] ?? '';
    const report = reports.find(item => item.id === reportId && item.project_id === artifact.project_id);
    if (!report || !caseKey) return;
    void runAction(artifact.id, () => apiRequest(`/automation-artifacts/${encodeURIComponent(artifact.id)}/execution-links`, {
      method: 'POST',
      body: JSON.stringify({
        evidence_artifact_id: report.id,
        case_key: caseKey,
        link_reason: linkReason,
      }),
    }), 'Could not link the JUnit case.');
  };

  const artifacts = queue?.automation_artifacts ?? [];
  const queuedCount = artifacts.filter(item => ['queued', 'running', 'failed'].includes(item.status) && !item.stale).length;
  const reviewCount = artifacts.filter(item => item.status === 'draft' && !item.stale && !(['approved', 'rejected'].includes(item.review?.decision ?? '') && item.review?.is_current)).length;
  const approvedCount = artifacts.filter(item => item.review?.decision === 'approved' && item.review.is_current && !item.stale).length;

  return (
    <div className="automation-artifacts-panel">
      <div className="automation-artifacts-notice">
        <WandSparkles size={15} />
        <span>Generated scripts are reviewable drafts only. EngOS does not run this code; a QA Lead/Admin must explicitly link a JUnit upload or current connected-provider test result.</span>
      </div>
      {queue && <div className="automation-artifacts-stats">
        <div><span>Generation jobs</span><strong>{queuedCount}</strong></div>
        <div><span>Awaiting QA review</span><strong>{reviewCount}</strong></div>
        <div><span>QA-approved scripts</span><strong>{approvedCount}</strong></div>
      </div>}
      {error && <div className="generated-case-review-error"><CircleAlert size={14} />{error}</div>}
      {loading && <div className="generated-case-review-empty"><LoaderCircle size={15} className="generated-case-review-spin" /> Loading persisted automation data…</div>}
      {!loading && <>
        <section className="automation-artifacts-section">
          <h3>Generate from a QA-approved RI case</h3>
          {cases.filter(item => item.review?.is_current && item.review.decision === 'approved' && !item.stale).length === 0 && (
            <div className="generated-case-review-empty">No current QA-approved RI cases are available in this scope.</div>
          )}
          {cases.filter(item => item.review?.is_current && item.review.decision === 'approved' && !item.stale).map(item => {
            const pairs = item.automation_frameworks;
            const selected = frameworkTargets[item.id] ?? '';
            const [framework, language] = selected.split('::');
            const existing = artifacts.find(artifact =>
              artifact.test_case_id === item.id && !artifact.stale && artifact.framework === framework && artifact.language === language &&
              ['queued', 'running', 'draft', 'needs_context'].includes(artifact.status),
            );
            return (
              <article className="automation-artifacts-case" key={item.id}>
                <div className="automation-artifacts-case-head">
                  <div><strong>{item.title}</strong><span>{item.project_name} · {item.requirement_title}</span></div>
                  {existing && <span className={`generated-case-review-badge ${existing.status}`}>{existing.status.replace('_', ' ')}</span>}
                </div>
                {pairs.length ? <div className="automation-artifacts-controls">
                  <label>
                    Framework · language
                    <select
                      aria-label={`Automation framework for ${item.title}`}
                      value={selected}
                      onChange={event => setFrameworkTargets(current => ({ ...current, [item.id]: event.target.value }))}
                    >
                      {pairs.map(pair => <option key={`${pair.framework}::${pair.language}`} value={`${pair.framework}::${pair.language}`}>{pair.framework} · {pair.language}</option>)}
                    </select>
                  </label>
                  <button
                    className="low-btn"
                    disabled={!queue?.can_generate || Boolean(existing) || busyId === item.id}
                    onClick={() => generate(item)}
                  >
                    {busyId === item.id ? <LoaderCircle size={14} className="generated-case-review-spin" /> : <WandSparkles size={14} />}
                    {existing ? 'Already generated' : 'Generate script'}
                  </button>
                </div> : <div className="generated-case-review-footnote">Choose a supported framework and explicit language in project onboarding before generating automation.</div>}
              </article>
            );
          })}
        </section>

        <section className="automation-artifacts-section">
          <h3>Persisted automation artifacts</h3>
          {artifacts.length === 0 && <div className="generated-case-review-empty">No automation artifacts have been generated for approved RI cases yet.</div>}
          {artifacts.map(artifact => {
            const finalReview = artifact.review?.is_current && ['approved', 'rejected'].includes(artifact.review.decision);
            const assignmentIsActive = Boolean(
              artifact.assignment?.is_current
              && artifact.assignment.action === 'assigned'
              && artifact.assignment.assigned_to_user_id,
            );
            const isAssignedReviewer = !assignmentIsActive
              || artifact.assignment?.assigned_to_user_id === queue?.viewer_user_id
              || Boolean(queue?.can_approve);
            const canRequestChanges = Boolean(queue?.can_review && isAssignedReviewer && artifact.status === 'draft' && !artifact.stale && !finalReview && artifact.review?.decision !== 'needs_changes');
            const canFinalize = Boolean(queue?.can_approve && artifact.status === 'draft' && !artifact.stale && !finalReview);
            const canLink = Boolean(queue?.can_approve && artifact.status === 'draft' && !artifact.stale && artifact.review?.is_current && artifact.review.decision === 'approved');
            const currentReviewerId = artifact.assignment?.is_current && artifact.assignment.action === 'assigned'
              ? artifact.assignment.assigned_to_user_id ?? ''
              : '';
            const selectedReviewerId = reviewerTargets[artifact.id] ?? currentReviewerId;
            const canAssignReviewer = Boolean(queue?.can_assign && artifact.status === 'draft' && !artifact.stale && !finalReview);
            const projectReports = reports.filter(item => item.project_id === artifact.project_id);
            const projectProviderResults = providerResults.filter(item => item.project_id === artifact.project_id);
            const sourceKind = sourceKindTargets[artifact.id] ?? (projectReports.length || !projectProviderResults.length ? 'junit' : 'provider');
            const chosenReportId = reportTargets[artifact.id] ?? '';
            const report = reports.find(item => item.id === chosenReportId && item.project_id === artifact.project_id);
            const selectedProviderResultId = providerTargets[artifact.id] ?? '';
            const selectedProviderResult = projectProviderResults.find(item => item.source_record_id === selectedProviderResultId);
            const selectedCaseKey = sourceKind === 'provider'
              ? selectedProviderResult?.case_key ?? ''
              : caseTargets[artifact.id] ?? '';
            return (
              <article className="automation-artifacts-card" key={artifact.id}>
                <div className="automation-artifacts-case-head">
                  <div><strong>{artifact.file_name}</strong><span>{artifact.framework} · {artifact.language} · linked RI case {artifact.test_case_id}</span></div>
                  <span className={`generated-case-review-badge ${artifact.stale ? 'stale' : artifact.review?.is_current ? artifact.review.decision : artifact.status}`}>{artifact.stale ? 'stale' : artifact.review?.is_current ? artifact.review.decision.replace('_', ' ') : artifact.status.replace('_', ' ')}</span>
                </div>
                {artifact.error_message && <div className="generated-case-review-footnote">{artifact.error_message}</div>}
                {artifact.missing_context.length > 0 && <div className="automation-artifacts-context"><b>Missing project context:</b><ul>{artifact.missing_context.map((item, index) => <li key={`${artifact.id}-context-${index}`}>{item}</li>)}</ul></div>}
                {artifact.source_code && <pre className="automation-artifacts-code"><code>{artifact.source_code}</code></pre>}
                <div className="generated-case-review-footnote">
                  {artifact.assignment?.is_current && artifact.assignment.action === 'assigned'
                    ? `Review owner: ${artifact.assignment.assigned_to_name}`
                    : artifact.assignment && !artifact.assignment.is_current
                      ? `Previous review assignment to ${artifact.assignment.assigned_to_name || 'a reviewer'} is stale; reassign for the current source.`
                      : 'Review owner: unassigned'}
                </div>
                {canAssignReviewer && <div className="automation-artifacts-controls">
                  <label>
                    Assigned QA reviewer
                    <select
                      aria-label={`Assigned QA reviewer for ${artifact.file_name}`}
                      value={selectedReviewerId}
                      onChange={event => setReviewerTargets(current => ({ ...current, [artifact.id]: event.target.value }))}
                    >
                      <option value="">Unassigned</option>
                      {queue?.reviewers.map(reviewer => <option key={reviewer.id} value={reviewer.id}>{reviewer.display_name} · {reviewer.role}</option>)}
                    </select>
                  </label>
                  <button
                    className="low-btn"
                    disabled={busyId === artifact.id || selectedReviewerId === currentReviewerId}
                    onClick={() => assignReviewer(artifact)}
                  >
                    {selectedReviewerId ? 'Assign reviewer' : 'Unassign reviewer'}
                  </button>
                </div>}
                {artifact.review && <div className={`generated-case-review-history${artifact.review.is_current ? '' : ' stale'}`}>
                  {artifact.review.is_current ? `${artifact.review.decision.replace('_', ' ')} by ${artifact.review.reviewer_name}` : `Previous ${artifact.review.decision.replace('_', ' ')} review no longer matches the current artifact`}
                  {artifact.review.comment && <p>{artifact.review.comment}</p>}
                </div>}
                {(canRequestChanges || canFinalize) && <>
                  <label className="generated-case-review-comment">
                    Automation review comment <small>required for rejection or requested changes</small>
                    <textarea
                      aria-label={`Automation review comment for ${artifact.file_name}`}
                      value={reviewComments[artifact.id] ?? ''}
                      onChange={event => setReviewComments(current => ({ ...current, [artifact.id]: event.target.value }))}
                      rows={2}
                      maxLength={2000}
                    />
                  </label>
                  <div className="generated-case-review-actions">
                    {canRequestChanges && <button className="low-btn" disabled={busyId === artifact.id || !(reviewComments[artifact.id] ?? '').trim()} onClick={() => reviewArtifact(artifact, 'needs_changes')}><RefreshCw size={13} /> Request changes</button>}
                    {canFinalize && <>
                      <button className="low-btn" disabled={busyId === artifact.id} onClick={() => reviewArtifact(artifact, 'approved')}><CheckCircle size={13} /> Approve script</button>
                      <button className="low-btn" disabled={busyId === artifact.id || !(reviewComments[artifact.id] ?? '').trim()} onClick={() => reviewArtifact(artifact, 'rejected')}><XCircle size={13} /> Reject</button>
                    </>}
                  </div>
                </>}
                {artifact.execution_links.map((link, index) => <div className="automation-artifacts-execution" key={`${artifact.id}-execution-${index}`}>
                  <strong>{link.outcome.toUpperCase()}</strong> · {link.evidence_file_name} · linked by {link.linked_by_name}
                  {!link.is_current && <span> · stale evidence</span>}
                  <small>{link.link_reason}</small>
                </div>)}
                {canLink && <div className="automation-artifacts-link-form">
                  <strong>Link exact execution evidence</strong>
                  <label>
                    Evidence source
                    <select
                      aria-label={`Execution evidence source for ${artifact.file_name}`}
                      value={sourceKind}
                      onChange={event => {
                        const nextKind = event.target.value as 'junit' | 'provider';
                        setSourceKindTargets(current => ({ ...current, [artifact.id]: nextKind }));
                        setCaseTargets(current => ({ ...current, [artifact.id]: '' }));
                        setProviderTargets(current => ({ ...current, [artifact.id]: '' }));
                      }}
                    >
                      <option value="junit" disabled={projectReports.length === 0}>Uploaded JUnit</option>
                      <option value="provider" disabled={projectProviderResults.length === 0}>Connected provider results</option>
                    </select>
                  </label>
                  {sourceKind === 'junit' && <>
                  <label>
                    JUnit report
                    <select
                      aria-label={`JUnit report for ${artifact.file_name}`}
                      value={chosenReportId}
                      onChange={event => {
                        setReportTargets(current => ({ ...current, [artifact.id]: event.target.value }));
                        setCaseTargets(current => ({ ...current, [artifact.id]: '' }));
                      }}
                    >
                      <option value="">Select a complete project report</option>
                      {reports.filter(item => item.project_id === artifact.project_id).map(item => <option key={item.id} value={item.id}>{item.file_name} · {item.test_cases.length} unique cases</option>)}
                    </select>
                  </label>
                  <label>
                    Exact test case
                    <select
                      aria-label={`JUnit test case for ${artifact.file_name}`}
                      value={selectedCaseKey}
                      disabled={!report}
                      onChange={event => setCaseTargets(current => ({ ...current, [artifact.id]: event.target.value }))}
                    >
                      <option value="">Select a case</option>
                      {report?.test_cases.map(testCase => <option key={testCase.case_key} value={testCase.case_key}>{testCase.classname}.{testCase.name} · {testCase.outcome}</option>)}
                    </select>
                  </label>
                  </>}
                  {sourceKind === 'provider' && <label>
                    Exact provider test result
                    <select
                      aria-label={`Provider test result for ${artifact.file_name}`}
                      value={selectedProviderResultId}
                      onChange={event => setProviderTargets(current => ({ ...current, [artifact.id]: event.target.value }))}
                    >
                      <option value="">Select a current completed test result</option>
                      {projectProviderResults.map(item => <option key={item.source_record_id} value={item.source_record_id}>
                        {item.provider.replace('_', ' ')} - {item.name} - {item.provider_outcome || item.outcome}
                        {item.completed_at ? ` - ${item.completed_at.slice(0, 10)}` : ''}
                      </option>)}
                    </select>
                  </label>}
                  <label>
                    Why this result matches the script
                    <textarea
                      aria-label={`Execution evidence link reason for ${artifact.file_name}`}
                      value={linkReasons[artifact.id] ?? ''}
                      onChange={event => setLinkReasons(current => ({ ...current, [artifact.id]: event.target.value }))}
                      rows={2}
                      maxLength={1000}
                    />
                  </label>
                  <button className="low-btn" disabled={busyId === artifact.id || (sourceKind === 'junit' && (!report || !selectedCaseKey)) || (sourceKind === 'provider' && !selectedProviderResult) || (linkReasons[artifact.id] ?? '').trim().length < 12} onClick={() => linkExecution(artifact)}>
                    {busyId === artifact.id ? <LoaderCircle size={14} className="generated-case-review-spin" /> : <CheckCircle size={14} />} Link exact test result
                  </button>
                </div>}
              </article>
            );
          })}
          {queue?.truncated && <div className="generated-case-review-footnote">Showing the newest 100 automation artifacts in this scope.</div>}
          {queue?.reviewers_truncated && <div className="generated-case-review-footnote">Reviewer selection is bounded to the first 100 active QA reviewers in this workspace.</div>}
          {reports.length === 0 && providerResults.length === 0 && <div className="generated-case-review-footnote">No complete uploaded JUnit reports or current selected-provider per-test result inventories are available in this scope.</div>}
          {evidenceTruncated && <div className="generated-case-review-footnote">The evidence selector is bounded to the newest reports and provider test results in this scope.</div>}
          {queue && !queue.can_review && <div className="generated-case-review-footnote">Your workspace role can view generated scripts but cannot record QA decisions.</div>}
        </section>
      </>}
    </div>
  );
};
