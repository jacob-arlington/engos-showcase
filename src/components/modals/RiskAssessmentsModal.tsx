import { useCallback, useEffect, useId, useRef, useState } from 'react';
import { createRisk, getRiskAssessments, getRiskHistory, getRiskOwners, getRiskSources, recordRiskReview,
  saveRiskPolicy, updateRisk, type RiskDefinition, type RiskFields, type RiskItem, type RiskOwner,
  type RiskProject, type RiskReview, type RiskSource, type RiskWorkspace, type RiskDomain } from '../../api/riskAssessments';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import { useAppStore } from '../../store';
import { useCardSeeds } from '../ui/ApiSeedSurface';
import '../release/ReleaseReviewModal.css';

const blankRisk = (): RiskFields => ({title:'', description:'', owner_id:'', source_record_id:null});
const blankLabels = () => ['', '', '', '', ''];
type Attempt = {key: string; id: string};
function requestId(attempt: {current: Attempt | null}, value: unknown) {
  const key = JSON.stringify(value);
  if (!attempt.current || attempt.current.key !== key) attempt.current = {key, id:crypto.randomUUID()};
  return attempt.current.id;
}

export function RiskAssessmentsModal({onClose,domain='general'}:{onClose:()=>void;domain?:RiskDomain}) {
  const fields = useId();
  const {currentProjectId, currentWorkspaceId} = useAppStore();
  const seeds = useCardSeeds();
  const {active, isCurrent, startRead, beginMutation, endMutation, dialogRef} = useScopedDialog(currentProjectId, onClose);
  const [data, setData] = useState<RiskProject | RiskWorkspace | null>(null);
  const [owners, setOwners] = useState<RiskOwner[]>([]);
  const [sources, setSources] = useState<RiskSource[]>([]);
  const [sourceCursor, setSourceCursor] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const selected = useRef(selectedId); selected.current = selectedId;
  const [history, setHistory] = useState<RiskReview[]>([]);
  const [historyCursor, setHistoryCursor] = useState<string | null>(null);
  const [historyLoaded, setHistoryLoaded] = useState(false);
  const [tab, setTab] = useState<'register'|'policy'>('register');
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [name, setName] = useState('');
  const [rationale, setRationale] = useState('');
  const [impactLabels, setImpactLabels] = useState<string[]>(blankLabels);
  const [likelihoodLabels, setLikelihoodLabels] = useState<string[]>(blankLabels);
  const [lowMax, setLowMax] = useState('');
  const [highMin, setHighMin] = useState('');
  const [maxAge, setMaxAge] = useState('');
  const [draft, setDraft] = useState<RiskFields>(blankRisk);
  const [editing, setEditing] = useState<RiskItem | null>(null);
  const [status, setStatus] = useState<RiskItem['status']>('open');
  const [impact, setImpact] = useState('');
  const [likelihood, setLikelihood] = useState('');
  const [reviewRationale, setReviewRationale] = useState('');
  const [mitigation, setMitigation] = useState('');
  const [due, setDue] = useState('');
  const createAttempt = useRef<Attempt | null>(null);
  const reviewAttempt = useRef<Attempt | null>(null);

  const load = useCallback(async (keepRisk?: string) => {
    if (!isCurrent()) return;
    const signal = startRead();
    setLoading(true); setError(''); setData(null); setHistory([]); setHistoryLoaded(false); setHistoryCursor(null);
    try {
      const result = await getRiskAssessments(currentProjectId, currentWorkspaceId, signal, domain);
      const extras = currentProjectId ? await Promise.all([
        getRiskOwners(currentProjectId, result.workspace_id, signal),
        getRiskSources(currentProjectId, result.workspace_id, signal),
      ]) : null;
      if (signal.aborted || !isCurrent()) return;
      setData(result);
      setOwners(extras?.[0] ?? []); setSources(extras?.[1].sources ?? []); setSourceCursor(extras?.[1].next_cursor ?? null);
      if (currentProjectId) {
        const project = result as RiskProject, policy = project.policy;
        setName(policy?.name ?? ''); setRationale('');
        setImpactLabels(policy?.definition.impact_labels ?? blankLabels());
        setLikelihoodLabels(policy?.definition.likelihood_labels ?? blankLabels());
        setLowMax(policy ? String(policy.definition.low_max) : '');
        setHighMin(policy ? String(policy.definition.high_min) : '');
        setMaxAge(policy ? String(policy.definition.max_review_age_days) : '');
        setSelectedId(keepRisk && project.risks.some(row => row.id === keepRisk) ? keepRisk : null);
      } else setSelectedId(null);
    } catch (reason) {
      if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Risk evidence is unavailable.');
    } finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  }, [currentProjectId, currentWorkspaceId, isCurrent, startRead, domain]);
  useEffect(() => { void load(); }, [load]);

  const project = currentProjectId && data?.project_id === currentProjectId ? data as RiskProject : null;
  const risk = project?.risks.find(row => row.id === selectedId) ?? null;
  const busy = loading || saving;
  const chooseRisk = (row: RiskItem) => {
    startRead(); setSelectedId(row.id); setHistory([]); setHistoryCursor(null); setHistoryLoaded(false);
    setImpact(''); setLikelihood(''); setReviewRationale(''); setMitigation(''); setDue(''); reviewAttempt.current = null;
    setEditing(null); setDraft(blankRisk()); setError('');
  };
  const historyPage = async (before?: string) => {
    if (!currentProjectId || !project || !risk || !isCurrent()) return;
    const id = risk.id, signal = startRead(); setLoading(true); setError('');
    try {
      const result = await getRiskHistory(currentProjectId, project.workspace_id, id, signal, before, domain);
      if (!signal.aborted && isCurrent() && selected.current === id) {
        if (before && result.reviews.some(row => history.some(existing => existing.id === row.id))) throw new Error('Review pages overlapped. Refresh the history.');
        setHistory(previous => before ? [...previous, ...result.reviews] : result.reviews);
        setHistoryCursor(result.next_cursor); setHistoryLoaded(true);
      }
    } catch (reason) { if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Review history is unavailable.'); }
    finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  };
  const moreSources = async () => {
    if (!currentProjectId || !project || !sourceCursor || !isCurrent()) return;
    const signal = startRead(); setLoading(true); setError('');
    try {
      const result = await getRiskSources(currentProjectId, project.workspace_id, signal, sourceCursor);
      if (!signal.aborted && isCurrent()) {
        if (result.sources.some(row => sources.some(existing => existing.id === row.id))) throw new Error('Source pages overlapped. Refresh before choosing a source.');
        setSources(previous => [...previous, ...result.sources]); setSourceCursor(result.next_cursor);
      }
    } catch (reason) { if (!signal.aborted && isCurrent()) setError(reason instanceof Error ? reason.message : 'Sources are unavailable.'); }
    finally { if (!signal.aborted && isCurrent()) setLoading(false); }
  };
  const savePolicy = async () => {
    if (!currentProjectId || !project?.can_manage || !beginMutation()) return;
    setSaving(true); setError('');
    const definition: RiskDefinition = {impact_labels:impactLabels.map(value => value.trim().replace(/\s+/g, ' ')),
      likelihood_labels:likelihoodLabels.map(value => value.trim().replace(/\s+/g, ' ')), low_max:Number(lowMax), high_min:Number(highMin), max_review_age_days:Number(maxAge)};
    try {
      await saveRiskPolicy(currentProjectId, project.workspace_id, project.policy?.version ?? 0, name.trim(), rationale.trim(), definition, domain);
      if (isCurrent()) { seeds?.refresh(); await load(selectedId ?? undefined); }
    } catch (reason) { if (isCurrent()) setError((reason instanceof Error ? reason.message : 'Policy save failed.') + ' Refresh to verify its outcome.'); }
    finally { endMutation(); if (isCurrent()) setSaving(false); }
  };
  const saveRisk = async () => {
    if (!currentProjectId || !project?.can_manage || !beginMutation()) return;
    setSaving(true); setError('');
    const value = {...draft, title:draft.title.trim(), description:draft.description.trim()};
    try {
      let id = editing?.id;
      if (editing) await updateRisk(currentProjectId, project.workspace_id, editing, value, status, domain);
      else id = await createRisk(currentProjectId, project.workspace_id, value, requestId(createAttempt, value), domain);
      if (isCurrent()) { createAttempt.current = null; setDraft(blankRisk()); setEditing(null); seeds?.refresh(); await load(id); }
    } catch (reason) { if (isCurrent()) setError((reason instanceof Error ? reason.message : 'Risk save failed.') + ' Refresh to verify its outcome.'); }
    finally { endMutation(); if (isCurrent()) setSaving(false); }
  };
  const saveReview = async () => {
    if (!currentProjectId || !project?.policy || !risk || !risk.can_review || !beginMutation()) return;
    setSaving(true); setError('');
    try {
      const value = {expected_version:risk.version, policy_version:project.policy.version, impact:Number(impact), likelihood:Number(likelihood),
        rationale:reviewRationale.trim(), mitigation_plan:mitigation.trim(), due_at:new Date(due).toISOString()};
      await recordRiskReview(currentProjectId, project.workspace_id, risk, project.policy, value, requestId(reviewAttempt, value), domain);
      if (isCurrent()) { reviewAttempt.current = null; setImpact(''); setLikelihood(''); setReviewRationale(''); setMitigation(''); setDue(''); seeds?.refresh(); await load(risk.id); }
    } catch (reason) { if (isCurrent()) setError((reason instanceof Error ? reason.message : 'Review save failed.') + ' Refresh to verify its outcome.'); }
    finally { endMutation(); if (isCurrent()) setSaving(false); }
  };
  if (!active) return null;
  const definition = project?.policy?.definition;
  const fieldsReady = draft.title.trim() && draft.description.trim() && draft.owner_id;
  return <div className="release-review-backdrop" data-api-live-action="true" onClick={() => {if (!busy) onClose();}}>
    <section ref={dialogRef} className="release-review-dialog" role="dialog" aria-modal="true" aria-labelledby={`${fields}-title`} tabIndex={-1} onClick={event => event.stopPropagation()}>
      <header><h2 id={`${fields}-title`}>{domain==='strategic'?'Strategic Risk Assessment':'Risk Assessment'}</h2><button disabled={busy} onClick={onClose} aria-label="Close risk assessment">Close</button></header>
      <p>{domain==='strategic'?'Record strategic business risks under a separate strategic policy. ':'Recorded risks use an approved project policy, an active owner and a dated review. '}They do not predict outcomes or prove every risk has been identified.</p>
      <button disabled={busy} onClick={() => void load(selectedId ?? undefined)}>Refresh risk evidence</button>
      {loading && <p role="status">Loading risk evidence...</p>}{error && <p role="alert">{error}</p>}
      {data && !currentProjectId && <><h3>Workspace coverage</h3><p>Read-only workspace summary; project policies are not averaged.</p>
        {(data as RiskWorkspace).projects.map(row => <article key={row.project_id}><h4>{row.project_name}</h4>
          <p>{row.policy_version === null ? 'Policy not configured' : `Policy version ${row.policy_version}`} / {row.summary.recorded_open} recorded open risks / {row.summary.needs_review} need review</p></article>)}
        {(data as RiskWorkspace).projects.length === 0 && <p>No projects are available in this workspace.</p>}</>}
      {project && <>
        <nav aria-label="Risk assessment sections"><button disabled={busy} aria-pressed={tab==='register'} onClick={() => setTab('register')}>Risk register</button>
          <button disabled={busy} aria-pressed={tab==='policy'} onClick={() => setTab('policy')}>Policy</button></nav>
        {project.policy ? <p>Approved policy: {project.policy.name} / version {project.policy.version} / {project.policy.approved_by} / {project.policy.created_at}.</p>
          : <p>No project risk policy is approved. No risk level is substituted.</p>}
        {!project.can_manage && <p>Your workspace role can read the register; only an authorized manager can change policies or assignments. An active assigned owner can record their own review.</p>}
        {tab === 'policy' && <form onSubmit={event => {event.preventDefault(); void savePolicy();}}>
          <h3>Approve a policy version</h3><p>Define the labels and thresholds for this project. Score is impact multiplied by likelihood; this is an ordinal ranking chosen by the project, not a probability.</p>
          <label htmlFor={`${fields}-name`}>Policy name</label><input id={`${fields}-name`} required maxLength={100} disabled={busy||!project.can_manage} value={name} onChange={event => setName(event.target.value)}/>
          {(['Impact','Likelihood'] as const).map(kind => <fieldset key={kind}><legend>{kind} levels</legend>{(kind==='Impact'?impactLabels:likelihoodLabels).map((value,index) => <div key={index}>
            <label htmlFor={`${fields}-${kind}-${index}`}>{kind} level {index+1}</label><input id={`${fields}-${kind}-${index}`} required maxLength={80} disabled={busy||!project.can_manage} value={value}
              onChange={event => (kind==='Impact'?setImpactLabels:setLikelihoodLabels)(previous => previous.map((old,i) => i===index?event.target.value:old))}/></div>)}</fieldset>)}
          <label htmlFor={`${fields}-low`}>Maximum low score</label><input id={`${fields}-low`} type="number" min={1} max={23} required disabled={busy||!project.can_manage} value={lowMax} onChange={event => setLowMax(event.target.value)}/>
          <label htmlFor={`${fields}-high`}>Minimum high score</label><input id={`${fields}-high`} type="number" min={3} max={25} required disabled={busy||!project.can_manage} value={highMin} onChange={event => setHighMin(event.target.value)}/>
          <label htmlFor={`${fields}-age`}>Maximum review age in days</label><input id={`${fields}-age`} type="number" min={1} max={365} required disabled={busy||!project.can_manage} value={maxAge} onChange={event => setMaxAge(event.target.value)}/>
          <label htmlFor={`${fields}-rationale`}>Approval rationale</label><textarea id={`${fields}-rationale`} required maxLength={2000} disabled={busy||!project.can_manage} value={rationale} onChange={event => setRationale(event.target.value)}/>
          <button type="submit" disabled={busy||!project.can_manage}>Approve policy version</button>
        </form>}
        {tab === 'register' && <>
          <h3>Recorded risks</h3><p>{project.summary.recorded_open} open / {project.summary.current_reviews} current reviews / {project.summary.needs_review} need review.</p>
          {project.risks.length === 0 && <p>No risks have been recorded in this project. This does not establish that the project is risk-free.</p>}
          {project.risks.map(row => <article key={row.id}><h4>{row.title}</h4><p>{row.status} / owner: {row.owner_name} / {row.review_current ? `${row.review!.band} under current policy` : `N/A: ${row.review_reason}`}</p>
            <button disabled={busy} onClick={() => chooseRisk(row)}>Review {row.title}</button></article>)}
          {project.can_manage && <form onSubmit={event => {event.preventDefault(); void saveRisk();}}>
            <h3>{editing ? 'Edit recorded risk' : 'Record a risk'}</h3>
            <label htmlFor={`${fields}-risk-title`}>Risk title</label><input id={`${fields}-risk-title`} required maxLength={180} disabled={busy} value={draft.title} onChange={event => setDraft(previous => ({...previous,title:event.target.value}))}/>
            <label htmlFor={`${fields}-description`}>Risk description</label><textarea id={`${fields}-description`} required maxLength={4000} disabled={busy} value={draft.description} onChange={event => setDraft(previous => ({...previous,description:event.target.value}))}/>
            <label htmlFor={`${fields}-owner`}>Active owner</label><select id={`${fields}-owner`} required disabled={busy} value={draft.owner_id} onChange={event => setDraft(previous => ({...previous,owner_id:event.target.value}))}>
              <option value="">Choose an owner</option>{owners.map(owner => <option key={owner.id} value={owner.id}>{owner.name}</option>)}</select>
            <label htmlFor={`${fields}-source`}>Selected source work item (optional)</label><select id={`${fields}-source`} disabled={busy} value={draft.source_record_id ?? ''} onChange={event => setDraft(previous => ({...previous,source_record_id:event.target.value || null}))}>
              <option value="">No linked work item</option>{editing?.source && !sources.some(source => source.id === editing.source?.id) && <option value={editing.source.id}>{editing.source.external_id} / {editing.source.title}</option>}
              {sources.map(source => <option key={source.id} value={source.id}>{source.external_id} / {source.title}</option>)}</select>
            {sourceCursor && <button type="button" disabled={busy} onClick={() => void moreSources()}>More source work items</button>}
            {editing && <><label htmlFor={`${fields}-status`}>Status</label><select id={`${fields}-status`} disabled={busy} value={status} onChange={event => setStatus(event.target.value as RiskItem['status'])}><option value="open">Open</option><option value="closed">Closed</option></select></>}
            <button type="submit" disabled={busy||!fieldsReady}>{editing ? 'Save risk changes' : 'Record risk'}</button>
            {editing && <button type="button" disabled={busy} onClick={() => {setEditing(null); setDraft(blankRisk());}}>Cancel editing</button>}
          </form>}
          {risk && <section aria-label="Selected risk details"><h3>{risk.title}</h3><p>{risk.description}</p><p>Owner: {risk.owner_name} / status: {risk.status}</p>
            <p>Source: {risk.source ? `${risk.source.external_id} / ${risk.source.title}` : 'No current linked source'}</p>
            {risk.review_current && risk.review ? <p>Current review: {risk.review.band} / score {risk.review.score} / due {risk.review.due_at}</p>
              : <p>N/A: {risk.review_reason}</p>}
            {project.can_manage && <button disabled={busy} onClick={() => {setEditing(risk);setStatus(risk.status);setDraft({title:risk.title,description:risk.description,owner_id:owners.some(owner => owner.id === risk.owner_id) ? risk.owner_id! : '',source_record_id:risk.source?.id ?? null});}}>Edit risk</button>}
            {risk.can_review && definition && <form onSubmit={event => {event.preventDefault(); void saveReview();}}><h4>Record a review</h4>
              <label htmlFor={`${fields}-impact`}>Impact</label><select id={`${fields}-impact`} required disabled={busy} value={impact} onChange={event => setImpact(event.target.value)}><option value="">Choose impact</option>{definition.impact_labels.map((label,i) => <option key={i} value={i+1}>{i+1} / {label}</option>)}</select>
              <label htmlFor={`${fields}-likelihood`}>Likelihood</label><select id={`${fields}-likelihood`} required disabled={busy} value={likelihood} onChange={event => setLikelihood(event.target.value)}><option value="">Choose likelihood</option>{definition.likelihood_labels.map((label,i) => <option key={i} value={i+1}>{i+1} / {label}</option>)}</select>
              <label htmlFor={`${fields}-review`}>Review rationale</label><textarea id={`${fields}-review`} required maxLength={4000} disabled={busy} value={reviewRationale} onChange={event => setReviewRationale(event.target.value)}/>
              <label htmlFor={`${fields}-mitigation`}>Mitigation plan</label><textarea id={`${fields}-mitigation`} required maxLength={4000} disabled={busy} value={mitigation} onChange={event => setMitigation(event.target.value)}/>
              <label htmlFor={`${fields}-due`}>Next review due</label><input id={`${fields}-due`} type="datetime-local" required disabled={busy} value={due} onChange={event => setDue(event.target.value)}/>
              <button type="submit" disabled={busy||!impact||!likelihood||!reviewRationale.trim()||!mitigation.trim()||!due}>Record review</button>
            </form>}
            <button disabled={busy} onClick={() => void historyPage()}>Load review history</button>
            {historyLoaded && history.length === 0 && <p>No reviews have been recorded.</p>}
            {history.map(row => <article key={row.id}><h4>Recorded review / {row.created_at}</h4><p>{row.band} / score {row.score} / policy record {row.policy_id} / owner {row.owner_name}</p>
              <p>{row.rationale}</p><p>Mitigation: {row.mitigation_plan}</p><p>Reviewed by {row.reviewed_by} / due {row.due_at}</p></article>)}
            {historyCursor && <button disabled={busy} onClick={() => void historyPage(historyCursor)}>Older reviews</button>}
          </section>}
        </>}
      </>}
    </section>
  </div>;
}
