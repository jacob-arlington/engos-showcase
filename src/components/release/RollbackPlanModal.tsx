import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Check, Pencil, Plus, X, XCircle } from 'lucide-react';
import {
  createRollbackPlan,
  getRollbackPlans,
  recordRollbackExercise,
  updateRollbackPlan,
  verifyRollbackExercise,
} from '../../api/releaseGovernance';
import type { RollbackPlan, RollbackPlanInput, RollbackPlanSnapshot } from '../../api/releaseGovernance';
import { useReleaseWorkflowScope } from './useReleaseWorkflowScope';
import './ReleaseGovernanceModal.css';

interface RollbackPlanModalProps {
  projectId: string | null;
  onClose: () => void;
  onChanged: () => void;
}

const blankPlan: RollbackPlanInput = {
  release_reference: '',
  target_environment: '',
  rollback_reference: null,
  automation_provider: null,
  automation_operation: null,
  trigger_criteria: '',
  procedure_steps: [''],
  success_criteria: '',
  status: 'active',
};

const displayDate = (value: string | null) => value ? new Date(value).toLocaleString() : 'N/A';

export const RollbackPlanModal: React.FC<RollbackPlanModalProps> = ({ projectId, onClose, onChanged }) => {
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useReleaseWorkflowScope(projectId, onClose);
  const [snapshot, setSnapshot] = useState<RollbackPlanSnapshot | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [selectedPlanId, setSelectedPlanId] = useState('');
  const [editingPlanId, setEditingPlanId] = useState<string | null>(null);
  const [planForm, setPlanForm] = useState<RollbackPlanInput>(blankPlan);
  const [exerciseOutcome, setExerciseOutcome] = useState<'passed' | 'failed' | 'blocked'>('passed');
  const [exerciseSummary, setExerciseSummary] = useState('');
  const [verificationNote, setVerificationNote] = useState('');

  const refresh = useCallback(async () => {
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
      const next = await getRollbackPlans(projectId, signal);
      if (signal.aborted || !isCurrent()) return;
      if (next.project_id !== projectId) throw new Error('Rollback plans did not match the selected project.');
      setSnapshot(next);
      setSelectedPlanId((current) => next.plans.some((plan) => plan.id === current)
        ? current
        : next.plans.find((plan) => plan.status === 'active')?.id ?? next.plans[0]?.id ?? '');
    } catch (cause) {
      if (!signal.aborted && isCurrent()) setError(cause instanceof Error ? cause.message : 'Could not load persisted rollback plans.');
    } finally {
      if (!signal.aborted && isCurrent()) setLoading(false);
    }
  }, [projectId, isCurrent, startRead]);

  useEffect(() => { void refresh(); }, [refresh]);

  const selectedPlan = useMemo(
    () => snapshot?.plans.find((plan) => plan.id === selectedPlanId) ?? null,
    [snapshot, selectedPlanId],
  );
  const rollbackOperationNames = useMemo(() => [...new Set(
    (snapshot?.deployment_options.rollback_operations ?? [])
      .filter((operation) => operation.provider === planForm.automation_provider)
      .map((operation) => operation.operation_name),
  )], [snapshot, planForm.automation_provider]);

  const beginNew = () => {
    setEditingPlanId(null);
    setSelectedPlanId('');
    setPlanForm({ ...blankPlan, procedure_steps: [''] });
    setError('');
  };

  const beginEdit = (plan: RollbackPlan) => {
    setEditingPlanId(plan.id);
    setSelectedPlanId(plan.id);
    setPlanForm({
      release_reference: plan.release_reference,
      target_environment: plan.target_environment,
      rollback_reference: plan.rollback_reference,
      automation_provider: plan.automation_provider,
      automation_operation: plan.automation_operation,
      trigger_criteria: plan.trigger_criteria,
      procedure_steps: [...plan.procedure_steps],
      success_criteria: plan.success_criteria,
      status: plan.status,
    });
    setError('');
  };

  const savePlan = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!projectId) return;
    const steps = planForm.procedure_steps.map((step) => step.trim()).filter(Boolean);
    const telemetryValues = [planForm.rollback_reference?.trim(), planForm.automation_provider, planForm.automation_operation?.trim()];
    if (telemetryValues.some(Boolean) && !telemetryValues.every(Boolean)) {
      setError('Provider rollback telemetry needs the rollback ref or SHA, provider, and exact task or job name together.');
      return;
    }
    if (!steps.length) {
      setError('Add at least one rollback procedure step.');
      return;
    }
    if (!snapshot?.can_manage || !beginMutation()) return;
    setSaving(true);
    setError('');
    try {
      const saved = editingPlanId
        ? await updateRollbackPlan(projectId, editingPlanId, {
          ...planForm,
          rollback_reference: planForm.rollback_reference?.trim() || null,
          automation_operation: planForm.automation_operation?.trim() || null,
          procedure_steps: steps,
        })
        : await createRollbackPlan(projectId, {
          ...planForm,
          rollback_reference: planForm.rollback_reference?.trim() || null,
          automation_operation: planForm.automation_operation?.trim() || null,
          procedure_steps: steps,
        });
      if (!isCurrent()) return;
      setSelectedPlanId(saved.id);
      setEditingPlanId(saved.id);
      onChanged();
      await refresh();
    } catch (cause) {
      if (isCurrent()) setError(cause instanceof Error ? cause.message : 'Could not save the rollback plan.');
    } finally {
      endMutation();
      if (isCurrent()) setSaving(false);
    }
  };

  const addExercise = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!projectId || !selectedPlan) return;
    if (!snapshot?.can_test || !beginMutation()) return;
    setSaving(true);
    setError('');
    try {
      await recordRollbackExercise(projectId, selectedPlan.id, {
        outcome: exerciseOutcome,
        summary: exerciseSummary,
      });
      if (!isCurrent()) return;
      setExerciseSummary('');
      onChanged();
      await refresh();
    } catch (cause) {
      if (isCurrent()) setError(cause instanceof Error ? cause.message : 'Could not record the exercise.');
    } finally {
      endMutation();
      if (isCurrent()) setSaving(false);
    }
  };

  const verifyExercise = async (planId: string, exerciseId: string, decision: 'verified' | 'rejected') => {
    if (!projectId) return;
    if (!snapshot?.can_verify || !beginMutation()) return;
    setSaving(true);
    setError('');
    try {
      await verifyRollbackExercise(projectId, planId, exerciseId, { decision, note: verificationNote });
      if (!isCurrent()) return;
      setVerificationNote('');
      onChanged();
      await refresh();
    } catch (cause) {
      if (isCurrent()) setError(cause instanceof Error ? cause.message : 'Could not save the verification decision.');
    } finally {
      endMutation();
      if (isCurrent()) setSaving(false);
    }
  };

  if (!active) return null;
  return (
    <div data-api-live-action="true" className="release-governance-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section ref={dialogRef} tabIndex={-1} className="release-governance-modal" role="dialog" aria-modal="true" aria-labelledby="rollback-plan-title">
        <header className="release-governance-header">
          <div>
            <div className="release-governance-eyebrow">Release workflow</div>
            <h2 id="rollback-plan-title">Rollback plans &amp; exercises</h2>
            <p>Persist the plan, record a human-run exercise, then require a different authorized member to verify it. A submitted request may finish in its original project after closing.</p>
          </div>
          <button type="button" className="release-governance-close" aria-label="Close rollback plans" onClick={onClose}><X size={16} /></button>
        </header>
        <button type="button" className="release-governance-primary" disabled={loading || saving} onClick={() => void refresh()}>Refresh evidence</button>

        {!projectId ? (
          <div className="release-governance-body"><div className="release-governance-empty">Select an API-backed project before managing rollback plans.</div></div>
        ) : loading ? (
          <div className="release-governance-body"><div className="release-governance-empty" role="status">Loading persisted rollback plans…</div></div>
        ) : (
          <div className="release-governance-body">
            {error && <div className="release-governance-error" role="alert">{error}</div>}
            {snapshot?.history_truncated && <div className="release-governance-error" role="status">Exercise history is large; the API returned a bounded recent window.</div>}

            <section className="release-governance-list">
              <div className="release-governance-section-title">
                Project plans <span>{snapshot?.plans.length ?? 0} persisted</span>
              </div>
              {snapshot?.plans.length ? snapshot.plans.map((plan) => (
                <article className="release-governance-row" key={plan.id}>
                  <div className="release-governance-row-main">
                    <div className="release-governance-row-title">{plan.release_reference} · {plan.target_environment}</div>
                    <div className="release-governance-row-meta">{plan.status} · updated {displayDate(plan.updated_at)} · {plan.procedure_steps.length} procedure steps</div>
                  </div>
                  <div className="release-governance-row-actions">
                    <span className={`release-governance-status is-${plan.status === 'active' ? 'approved' : 'canceled'}`}>{plan.status}</span>
                    <button type="button" className="release-governance-icon-button" onClick={() => beginEdit(plan)} aria-label={`Edit ${plan.release_reference} rollback plan`} title="Select / edit plan"><Pencil size={14} /></button>
                  </div>
                </article>
              )) : <div className="release-governance-empty">No rollback plans have been saved for this project.</div>}
              {snapshot?.can_manage && !editingPlanId && (
                <button type="button" className="release-governance-primary" onClick={beginNew}><Plus size={14} /> New rollback plan</button>
              )}
              {snapshot?.can_manage && editingPlanId && (
                <button type="button" className="release-governance-icon-button" onClick={beginNew} aria-label="Start a new rollback plan" title="New plan"><Plus size={14} /></button>
              )}
            </section>

            {snapshot?.can_manage && (editingPlanId !== null || selectedPlanId === '') && (
              <form className="release-governance-form" onSubmit={savePlan}>
                <div className="release-governance-section-title">{editingPlanId ? 'Edit rollback plan' : 'New rollback plan'}<span>Changes invalidate earlier exercise evidence</span></div>
                <div className="release-governance-form-grid">
                  <label>Release reference<input required maxLength={180} value={planForm.release_reference} onChange={(event) => setPlanForm((current) => ({ ...current, release_reference: event.target.value }))} /></label>
                  <label>Target environment<input required maxLength={120} value={planForm.target_environment} onChange={(event) => setPlanForm((current) => ({ ...current, target_environment: event.target.value }))} /></label>
                </div>
                <div className="release-governance-section-title">Optional provider rollback telemetry<span>Observed evidence only; EngOS does not configure or run rollback automation</span></div>
                <p className="release-governance-hint">Map the exact provider task/job and known-good ref or SHA used by rollback. The readiness card compares provider-reported deployment records; it cannot prove an automatic trigger, service recovery, dependency coverage, or promotion authorization.</p>
                <div className="release-governance-form-grid">
                  <label>Known-good rollback ref or SHA
                    <input
                      maxLength={180}
                      list="rollback-release-reference-options"
                      value={planForm.rollback_reference ?? ''}
                      onChange={(event) => setPlanForm((current) => ({ ...current, rollback_reference: event.target.value || null }))}
                      placeholder="Exact branch, tag, or commit SHA"
                    />
                    <datalist id="rollback-release-reference-options">{(snapshot?.deployment_options.release_references ?? []).map((reference, index) => <option key={`${reference}-${index}`} value={reference} />)}</datalist>
                  </label>
                  <label>Deployment provider
                    <select
                      value={planForm.automation_provider ?? ''}
                      onChange={(event) => setPlanForm((current) => ({
                        ...current,
                        automation_provider: event.target.value ? event.target.value as 'github' | 'gitlab' : null,
                        automation_operation: null,
                      }))}
                    >
                      <option value="">Not configured</option>
                      <option value="github">GitHub</option>
                      <option value="gitlab">GitLab</option>
                    </select>
                  </label>
                </div>
                <label>Exact rollback task/job name
                  <input
                    maxLength={255}
                    list="rollback-operation-options"
                    value={planForm.automation_operation ?? ''}
                    onChange={(event) => setPlanForm((current) => ({ ...current, automation_operation: event.target.value || null }))}
                    placeholder={planForm.automation_provider === 'github' ? 'GitHub deployment task' : planForm.automation_provider === 'gitlab' ? 'GitLab deployable job name' : 'Select a provider first'}
                    disabled={!planForm.automation_provider}
                  />
                  <datalist id="rollback-operation-options">{rollbackOperationNames.map((name) => <option key={name} value={name} />)}</datalist>
                </label>
                <label>Rollback triggers<textarea required rows={2} maxLength={4000} value={planForm.trigger_criteria} onChange={(event) => setPlanForm((current) => ({ ...current, trigger_criteria: event.target.value }))} placeholder="Explicit thresholds or conditions that require rollback" /></label>
                <label>Procedure steps<textarea required rows={4} value={planForm.procedure_steps.join('\n')} onChange={(event) => setPlanForm((current) => ({ ...current, procedure_steps: event.target.value.split('\n') }))} placeholder="One ordered step per line" /></label>
                <label>Success criteria<textarea required rows={2} maxLength={3000} value={planForm.success_criteria} onChange={(event) => setPlanForm((current) => ({ ...current, success_criteria: event.target.value }))} placeholder="How the team confirms service recovery" /></label>
                <label>Plan status<select value={planForm.status} onChange={(event) => setPlanForm((current) => ({ ...current, status: event.target.value as RollbackPlanInput['status'] }))}><option value="active">Active</option><option value="retired">Retired</option></select></label>
                <button type="submit" className="release-governance-primary" disabled={saving}>{saving ? 'Saving…' : 'Save plan'}</button>
              </form>
            )}

            {selectedPlan && (
              <>
                <section className="release-governance-list">
                  <div className="release-governance-section-title">Plan details <span>{selectedPlan.status}</span></div>
                  <div className="release-governance-row-note"><strong>Triggers:</strong> {selectedPlan.trigger_criteria}</div>
                  <ol className="rollback-plan-steps">{selectedPlan.procedure_steps.map((step, index) => <li key={`${index}-${step}`}>{step}</li>)}</ol>
                  <div className="release-governance-row-note"><strong>Success criteria:</strong> {selectedPlan.success_criteria}</div>
                  {selectedPlan.automation_provider && selectedPlan.automation_operation && selectedPlan.rollback_reference && (
                    <div className="release-governance-row-note"><strong>Provider telemetry mapping:</strong> {selectedPlan.automation_provider} {selectedPlan.automation_provider === 'github' ? 'task' : 'job'} "{selectedPlan.automation_operation}"; expected rollback {selectedPlan.rollback_reference}. Provider-reported success is not proof of automatic triggering or service restoration.</div>
                  )}
                </section>

                {snapshot?.can_test && selectedPlan.status === 'active' && (
                  <form className="release-governance-form" onSubmit={addExercise}>
                    <div className="release-governance-section-title">Record a manual exercise <span>Not automatically executed by EngOS</span></div>
                    <label>Outcome<select value={exerciseOutcome} onChange={(event) => setExerciseOutcome(event.target.value as typeof exerciseOutcome)}><option value="passed">Passed</option><option value="failed">Failed</option><option value="blocked">Blocked</option></select></label>
                    <label>Observed result and evidence<textarea required rows={3} maxLength={4000} value={exerciseSummary} onChange={(event) => setExerciseSummary(event.target.value)} placeholder="What was exercised, what happened, and what evidence was reviewed?" /></label>
                    <button type="submit" className="release-governance-primary" disabled={saving}>Record exercise</button>
                  </form>
                )}

                <section className="release-governance-list">
                  <div className="release-governance-section-title">Exercise history <span>{selectedPlan.exercises.length} recent records</span></div>
                  {snapshot?.can_verify && selectedPlan.exercises.some((exercise) => exercise.can_verify) && (
                    <label className="release-governance-gate-reference">Independent verification note
                      <input value={verificationNote} onChange={(event) => setVerificationNote(event.target.value)} placeholder="Evidence reviewed and verification rationale" maxLength={3000} />
                    </label>
                  )}
                  {selectedPlan.exercises.length ? selectedPlan.exercises.map((exercise) => (
                    <article className="release-governance-row" key={exercise.id}>
                      <div className="release-governance-row-main">
                        <div className="release-governance-row-title">
                          <span className={`release-governance-status is-${exercise.outcome === 'passed' ? 'passed' : exercise.outcome === 'failed' ? 'failed' : 'needs-data'}`}>{exercise.outcome}</span>{' '}
                          <span className={`release-governance-status is-${exercise.verification_status === 'verified' ? 'approved' : exercise.verification_status === 'rejected' ? 'rejected' : 'pending'}`}>{exercise.verification_status}</span>{' '}
                          {!exercise.plan_current && <span className="release-governance-status is-canceled">stale plan revision</span>}
                        </div>
                        <div className="release-governance-row-meta">Tested {displayDate(exercise.tested_at)} · recorded by {exercise.tested_by ?? 'former member'}{exercise.verified_by ? ` · verified by ${exercise.verified_by}` : ''}</div>
                        <div className="release-governance-row-note">{exercise.summary}</div>
                        {exercise.verification_note && <div className="release-governance-row-meta">Verification note: {exercise.verification_note}</div>}
                      </div>
                      {snapshot?.can_verify && exercise.can_verify && (
                        <div className="rollback-plan-verify">
                          <button type="button" className="release-governance-icon-button approve" disabled={saving || !verificationNote.trim()} onClick={() => void verifyExercise(selectedPlan.id, exercise.id, 'verified')} aria-label="Verify exercise" title="Verify"><Check size={14} /></button>
                          <button type="button" className="release-governance-icon-button reject" disabled={saving || !verificationNote.trim()} onClick={() => void verifyExercise(selectedPlan.id, exercise.id, 'rejected')} aria-label="Reject exercise" title="Reject"><XCircle size={14} /></button>
                        </div>
                      )}
                    </article>
                  )) : <div className="release-governance-empty">No manual exercise has been recorded for this plan.</div>}
                </section>
              </>
            )}

            <p className="release-governance-hint">A verified passing record applies only to the exact saved plan revision. It does not certify automated rollback, a live production restore, complete dependency recovery, or release authorization.</p>
          </div>
        )}
      </section>
    </div>
  );
};
