import React, { useCallback, useEffect, useState } from 'react';
import { Check, X, XCircle } from 'lucide-react';
import {
  createReleaseApproval,
  decideReleaseApproval,
  evaluateProjectReleaseGates,
  getReleaseGovernance,
  recordReleaseDecision,
} from '../../api/releaseGovernance';
import { SINGLE_OWNER_SELF_APPROVAL_LABEL, approvalBasisLabel, approverOptionLabel } from '../../api/releaseApprovalBasis';
import type { ReleaseGovernanceSnapshot } from '../../api/releaseGovernance';
import { useReleaseWorkflowScope } from './useReleaseWorkflowScope';
import './ReleaseGovernanceModal.css';

interface ReleaseGovernanceModalProps {
  projectId: string | null;
  initialReleaseReference?: string;
  onClose: () => void;
  onChanged: () => void;
}

const localDateTimeValue = (date: Date) => {
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
};

const displayDate = (value: string | null) => value
  ? new Date(value).toLocaleString()
  : 'N/A';

export const ReleaseGovernanceModal: React.FC<ReleaseGovernanceModalProps> = ({ projectId, initialReleaseReference = '', onClose, onChanged }) => {
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useReleaseWorkflowScope(projectId, onClose);
  const [snapshot, setSnapshot] = useState<ReleaseGovernanceSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [evaluatingGates, setEvaluatingGates] = useState(false);
  const [error, setError] = useState('');
  const [releaseReference, setReleaseReference] = useState(initialReleaseReference);
  const [targetEnvironment, setTargetEnvironment] = useState('');
  const [gateName, setGateName] = useState('CAB approval');
  const [approverId, setApproverId] = useState('');
  const [dueAt, setDueAt] = useState(() => localDateTimeValue(new Date(Date.now() + 24 * 60 * 60 * 1000)));
  const [requestNote, setRequestNote] = useState('');
  const [decision, setDecision] = useState<'go' | 'no_go' | 'hold'>('hold');
  const [rationale, setRationale] = useState('');

  const loadSnapshot = useCallback(async () => {
    if (!isCurrent()) return;
    const signal = startRead();
    setSnapshot(null);
    if (!projectId) {
      setSnapshot(null);
      setLoading(false);
      return;
    }
    setLoading(true);
    setError('');
    try {
      const result = await getReleaseGovernance(projectId, signal);
      if (signal.aborted || !isCurrent()) return;
      if (result.project_id !== projectId) throw new Error('Release governance did not match the selected project.');
      setSnapshot(result);
      setReleaseReference(current => current || result.approvals[0]?.release_reference || result.gate_evaluations[0]?.release_reference || '');
      setTargetEnvironment(current => current || result.gate_evaluations[0]?.target_environment || '');
      setApproverId((current) => (
        result.approvers.some((approver) => approver.id === current)
          ? current
          : result.approvers.find((approver) => approver.role.trim().toLocaleLowerCase() === result.preferred_approver_role?.trim().toLocaleLowerCase())?.id
            || result.approvers[0]?.id
            || ''
      ));
    } catch (reason) {
      if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Release governance data is unavailable.');
    } finally {
      if (!signal.aborted && isCurrent()) setLoading(false);
    }
  }, [projectId, isCurrent, startRead]);

  useEffect(() => {
    void loadSnapshot();
  }, [loadSnapshot]);

  const refreshAfterMutation = async () => {
    if (!isCurrent()) return;
    await loadSnapshot();
    if (isCurrent()) onChanged();
  };

  const createApproval = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!projectId || !approverId || !releaseReference.trim()) {
      setError('Enter a release reference before creating an approval request.');
      return;
    }
    if (!snapshot?.can_manage || !beginMutation()) return;
    setSaving(true);
    setError('');
    try {
      await createReleaseApproval(projectId, {
        release_reference: releaseReference,
        gate_name: gateName,
        approver_user_id: approverId,
        due_at: new Date(dueAt).toISOString(),
        request_note: requestNote,
      });
      if (!isCurrent()) return;
      setGateName('CAB approval');
      setRequestNote('');
      await refreshAfterMutation();
    } catch (reason) {
      if (isCurrent()) setError(reason instanceof Error ? reason.message : 'Could not create the approval request.');
    } finally {
      endMutation();
      if (isCurrent()) setSaving(false);
    }
  };

  const decideApproval = async (approvalId: string, value: 'approved' | 'rejected') => {
    if (!snapshot?.approvals.some(approval => approval.id === approvalId && approval.can_decide) || !beginMutation()) return;
    setSaving(true);
    setError('');
    try {
      await decideReleaseApproval(approvalId, { decision: value, comment: '' });
      await refreshAfterMutation();
    } catch (reason) {
      if (isCurrent()) setError(reason instanceof Error ? reason.message : 'Could not record the approval decision.');
    } finally {
      endMutation();
      if (isCurrent()) setSaving(false);
    }
  };

  const submitReleaseDecision = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!projectId || !releaseReference.trim()) {
      setError('Enter a release reference before recording a decision.');
      return;
    }
    if (!snapshot?.can_manage || !beginMutation()) return;
    setSaving(true);
    setError('');
    try {
      await recordReleaseDecision(projectId, { release_reference: releaseReference, decision, rationale });
      if (!isCurrent()) return;
      setRationale('');
      await refreshAfterMutation();
    } catch (reason) {
      if (isCurrent()) setError(reason instanceof Error ? reason.message : 'Could not record the release decision.');
    } finally {
      endMutation();
      if (isCurrent()) setSaving(false);
    }
  };

  const evaluateGates = async () => {
    if (!projectId || !releaseReference.trim()) return;
    if (!snapshot?.can_manage || !beginMutation()) return;
    setEvaluatingGates(true);
    setError('');
    try {
      await evaluateProjectReleaseGates(projectId, releaseReference, targetEnvironment.trim());
      await refreshAfterMutation();
    } catch (reason) {
      if (isCurrent()) setError(reason instanceof Error ? reason.message : 'Could not evaluate the configured release gates.');
    } finally {
      endMutation();
      if (isCurrent()) setEvaluatingGates(false);
    }
  };

  const displayedGateEvaluation = snapshot?.gate_evaluations.find(item => (
    (!releaseReference.trim() || item.release_reference.trim() === releaseReference.trim())
    && (!targetEnvironment.trim() || item.target_environment?.trim() === targetEnvironment.trim())
  ));

  if (!active) return null;
  return (
    <div data-api-live-action="true" className="release-governance-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section ref={dialogRef} tabIndex={-1} className="release-governance-modal" role="dialog" aria-modal="true" aria-labelledby="release-governance-title">
        <header className="release-governance-header">
          <div>
            <div className="release-governance-eyebrow">Release workflow</div>
            <h2 id="release-governance-title">Approvals &amp; decision record</h2>
            <p>Assignments and decisions are persisted by EngOS. A request submitted before closing may finish in its original project; switching context never moves it to another project.</p>
          </div>
          <button type="button" className="release-governance-close" aria-label="Close release governance" onClick={onClose}><X size={18} /></button>
        </header>
        <button type="button" className="release-governance-primary" disabled={loading || saving || evaluatingGates} onClick={() => void loadSnapshot()}>Refresh evidence</button>

        {!projectId ? (
          <div className="release-governance-empty">Select an API-backed project to manage release approvals.</div>
        ) : loading ? (
          <div className="release-governance-empty" role="status">Loading persisted release governance…</div>
        ) : (
          <div className="release-governance-body">
            {error && <div className="release-governance-error" role="alert">{error}</div>}

            <section className="release-governance-list">
              <div className="release-governance-section-title">Configured evidence gates <span>{snapshot?.gate_policies.length ?? 0}</span></div>
              {snapshot?.gate_policies.length ? snapshot.gate_policies.map((policy) => (
                <article className="release-governance-row" key={`${policy.name}-${policy.source}`}>
                  <div className="release-governance-row-main">
                    <div className="release-governance-row-title">{policy.name} ({policy.family})</div>
                    <div className="release-governance-row-meta">{policy.source.replaceAll('_', ' ')} · {policy.operator === 'at_least' ? 'at least' : 'at most'} {policy.threshold}</div>
                  </div>
                </article>
              )) : <div className="release-governance-empty">No evidence thresholds are configured. Add them in onboarding before evaluating gates.</div>}
              {snapshot?.can_manage && (
                <>
                  <label className="release-governance-gate-reference">Release reference / provider ref<input list="release-deployment-references" maxLength={180} value={releaseReference} onChange={(event) => setReleaseReference(event.target.value)} placeholder="Exact release tag, ref, or commit SHA" /></label>
                  <datalist id="release-deployment-references">
                    {snapshot.deployment_options.release_references.map((reference) => <option key={reference} value={reference} />)}
                  </datalist>
                  <label className="release-governance-gate-reference">Target deployment environment<input list="release-deployment-environments" maxLength={120} value={targetEnvironment} onChange={(event) => setTargetEnvironment(event.target.value)} placeholder="Production" /></label>
                  <datalist id="release-deployment-environments">
                    {snapshot.deployment_options.target_environments.map((environment) => <option key={environment} value={environment} />)}
                  </datalist>
                  {snapshot.deployment_options.reason && <div className="release-governance-hint">{snapshot.deployment_options.reason}</div>}
                  <button
                    type="button"
                    className="release-governance-primary"
                    disabled={saving || evaluatingGates || !releaseReference.trim() || snapshot.gate_policies.length === 0}
                    onClick={() => void evaluateGates()}
                  >{evaluatingGates ? 'Evaluating…' : 'Evaluate configured gates'}</button>
                </>
              )}
              {displayedGateEvaluation ? (
                <>
                  <div className="release-governance-row">
                    <div className="release-governance-row-main">
                      <div className="release-governance-row-title">Latest evaluation · {displayedGateEvaluation.release_reference}</div>
                      <div className="release-governance-row-meta">Evaluated {displayDate(displayedGateEvaluation.evaluated_at)}</div>
                    </div>
                    <span className={`release-governance-status is-${displayedGateEvaluation.status.replace('_', '-')}`}>{displayedGateEvaluation.status.replace('_', ' ')}</span>
                  </div>
                  {displayedGateEvaluation.gates.map((gate, index) => (
                    <article className="release-governance-row" key={`${gate.name}-${index}`}>
                      <div className="release-governance-row-main">
                        <div className="release-governance-row-title">{gate.name}</div>
                        <div className="release-governance-row-meta">{gate.value === null ? 'N/A' : `${gate.value}${gate.unit === 'percent' ? '%' : ''}`} {gate.operator === 'at_least' ? '≥' : '≤'} {gate.threshold}{gate.unit === 'percent' ? '%' : ''} · {gate.source_label}</div>
                      </div>
                      <span className={`release-governance-status is-${gate.status.replace('_', '-')}`}>{gate.status.replace('_', ' ')}</span>
                      {gate.effective_status === 'waived' && <p>Scoped waiver {gate.override_id}, expires {displayDate(gate.override_expires_at ?? null)}. Raw evidence remains {gate.status.replace('_', ' ')}.</p>}
                    </article>
                  ))}
                  {!!displayedGateEvaluation.waived_gate_count && <p>Internal assessment: {displayedGateEvaluation.effective_status}; {displayedGateEvaluation.waived_gate_count} scoped waiver(s). This is not a passed gate or release approval. Re-evaluate after waiver decisions, expiry or source changes.</p>}
                  <article className="release-governance-row">
                    <div className="release-governance-row-main">
                      <div className="release-governance-row-title">Exact deployment outcome · {displayedGateEvaluation.target_environment || 'N/A'}</div>
                      <div className="release-governance-row-meta">{displayedGateEvaluation.deployment_outcome?.attempt_count ?? 0} matching current attempt(s) · {displayedGateEvaluation.release_reference}</div>
                      {displayedGateEvaluation.deployment_outcome?.reason && <div className="release-governance-row-note">{displayedGateEvaluation.deployment_outcome.reason}</div>}
                    </div>
                    <span className={`release-governance-status is-${(displayedGateEvaluation.deployment_outcome?.status ?? 'needs_data').replace('_', '-')}`}>{(displayedGateEvaluation.deployment_outcome?.status ?? 'needs_data').replace('_', ' ')}</span>
                  </article>
                  {displayedGateEvaluation.deployment_outcome?.attempts.map((attempt, index) => (
                    <article className="release-governance-row" key={`${attempt.provider}-${attempt.resource_name}-${index}`}>
                      <div className="release-governance-row-main">
                        <div className="release-governance-row-title">{attempt.provider} · {attempt.resource_name}</div>
                        <div className="release-governance-row-meta">{attempt.ref || attempt.revision || 'N/A'} · {displayDate(attempt.deployed_at)}</div>
                      </div>
                      <span className={`release-governance-status is-${attempt.status.replace('_', '-')}`}>{attempt.status.replace('_', ' ')}</span>
                    </article>
                  ))}
                </>
              ) : <div className="release-governance-empty">No evaluation is recorded for this release reference.</div>}
              <p className="release-governance-hint">CI and numeric deployment gates remain selected-window aggregates. The separate deployment outcome matches the exact entered provider ref or commit SHA and target environment in current complete selected GitHub/GitLab inventories; missing matches or incomplete status data stay N/A. Observed attempts do not prove complete service topology, rollback execution, or promotion authorization.</p>
            </section>

            {snapshot?.can_manage && (
              <form className="release-governance-form" onSubmit={createApproval}>
                <div className="release-governance-section-title">Request an approval</div>
                <div className="release-governance-form-grid">
                  <label>Gate<input required maxLength={160} value={gateName} onChange={(event) => setGateName(event.target.value)} /></label>
                  <label>Approver
                    <select required value={approverId} onChange={(event) => setApproverId(event.target.value)}>
                      {snapshot.approvers.map((approver) => <option key={approver.id} value={approver.id}>{approverOptionLabel(approver)}</option>)}
                    </select>
                  </label>
                </div>
                <div className="release-governance-form-grid">
                  <label>Due date and time<input required type="datetime-local" value={dueAt} onChange={(event) => setDueAt(event.target.value)} /></label>
                  <label>Request note<input maxLength={4000} value={requestNote} onChange={(event) => setRequestNote(event.target.value)} placeholder="What must the approver review?" /></label>
                </div>
                <button type="submit" className="release-governance-primary" disabled={saving || snapshot.approvers.length === 0}>
                  {saving ? 'Saving…' : 'Create approval request'}
                </button>
                {snapshot.approvers.length === 0 && <div className="release-governance-hint">No active workspace members are available to assign.</div>}
                {snapshot.approvers.some((approver) => approver.self_approval_single_owner) && <div className="release-governance-hint">You are this workspace's only active member, so you can approve your own request. It is recorded and shown everywhere as "{SINGLE_OWNER_SELF_APPROVAL_LABEL}". Adding a second active member turns self-approval off.</div>}
              </form>
            )}

            <section className="release-governance-list">
              <div className="release-governance-section-title">Approval queue <span>{snapshot?.approvals.length ?? 0}</span></div>
              {snapshot?.approvals.length ? snapshot.approvals.map((approval) => (
                <article className="release-governance-row" key={approval.id}>
                  <div className="release-governance-row-main">
                    <div className="release-governance-row-title">{approval.gate_name} · {approval.release_reference}</div>
                    <div className="release-governance-row-meta">Approver: {approval.approver}{approval.approver_role ? ` · ${approval.approver_role}` : ''} · Due {displayDate(approval.due_at)}</div>
                    {approvalBasisLabel(approval) && <div className="release-governance-row-note release-governance-single-owner">{approvalBasisLabel(approval)}</div>}
                    {approval.request_note && <div className="release-governance-row-note">{approval.request_note}</div>}
                    {approval.decision_comment && <div className="release-governance-row-note">Decision note: {approval.decision_comment}</div>}
                  </div>
                  <div className="release-governance-row-actions">
                    <span className={`release-governance-status is-${approval.status}`}>{approval.status.replace('_', ' ')}</span>
                    {approval.can_decide && <>
                      <button type="button" className="release-governance-icon-button approve" aria-label={`Approve ${approval.gate_name}`} disabled={saving} onClick={() => void decideApproval(approval.id, 'approved')}><Check size={15} /></button>
                      <button type="button" className="release-governance-icon-button reject" aria-label={`Reject ${approval.gate_name}`} disabled={saving} onClick={() => void decideApproval(approval.id, 'rejected')}><XCircle size={15} /></button>
                    </>}
                  </div>
                </article>
              )) : <div className="release-governance-empty">No release approval requests have been recorded yet.</div>}
            </section>

            {snapshot?.can_manage && (
              <form className="release-governance-form decision-form" onSubmit={submitReleaseDecision}>
                <div className="release-governance-section-title">Record a release decision</div>
                <div className="release-governance-form-grid">
                  <label>Decision<select value={decision} onChange={(event) => setDecision(event.target.value as 'go' | 'no_go' | 'hold')}><option value="hold">Hold</option><option value="go">GO</option><option value="no_go">NO-GO</option></select></label>
                </div>
                <label>Rationale<textarea required maxLength={4000} rows={2} value={rationale} onChange={(event) => setRationale(event.target.value)} placeholder="Record the accountable decision and its basis" /></label>
                <button type="submit" className="release-governance-primary" disabled={saving}>{saving ? 'Saving…' : 'Record decision'}</button>
                <p className="release-governance-hint">GO requires at least one approval request and every active request for that release to be approved. It does not certify automated gate, security, deployment-health, or rollback readiness.</p>
              </form>
            )}

            <section className="release-governance-list decision-history">
              <div className="release-governance-section-title">Decision history <span>{snapshot?.decisions.length ?? 0}</span></div>
              {snapshot?.decisions.length ? snapshot.decisions.map((item) => (
                <article className="release-governance-row" key={item.id}>
                  <div className="release-governance-row-main">
                    <div className="release-governance-row-title">{item.decision.toUpperCase().replace('_', '-')} · {item.release_reference}</div>
                    <div className="release-governance-row-meta">Recorded by {item.recorded_by} · {displayDate(item.decided_at)}</div>
                    {approvalBasisLabel(item) && <div className="release-governance-row-note release-governance-single-owner">{approvalBasisLabel(item)}</div>}
                    <div className="release-governance-row-note">{item.rationale}</div>
                  </div>
                </article>
              )) : <div className="release-governance-empty">No explicit release decision has been recorded.</div>}
            </section>
          </div>
        )}
      </section>
    </div>
  );
};
