import { useCallback, useEffect, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { apiRequest } from '../../api/client';
import { useScopedDialog } from '../../hooks/useScopedDialog';
import '../release/ReleaseGovernanceModal.css';
import './SprintQAGateModal.css';

type Criteria = {
  max_blocked_items: number; minimum_test_pass_percent: number; minimum_accepted_criteria_percent: number;
  max_open_security_findings: number; require_uat_signoff: boolean; require_compliance_evidence: boolean;
};
type Sprint = { id: string; name: string; provider: string; observed_at: string; fingerprint: string };
type Policy = { sprint_record_id: string; criteria: Criteria; version: number };
type PolicyList = { project_id: string; can_manage: boolean; sprints: Sprint[]; policies: Policy[]; sprint_reason: string | null; sprints_truncated: boolean; policies_truncated: boolean };
type Candidate = { evidence_kind: string; evidence_id: string; title: string; fingerprint: string; observed_at?: string | null };
type Evidence = { project_id: string; policy_version: number; sprint: Sprint | null; can_manage: boolean; candidates: Candidate[]; links: { id: string; evidence_kind: string; evidence_id: string; test_observation?: { available: boolean; tests?: number; passed?: number; failed_or_error?: number; skipped?: number; execution_started_at?: string | null; completed_at?: string; source?: string; reason?: string }; security_observation?: {available:boolean; state?:string; source?:string; resource_name?:string; updated_at?:string; reason?:string}; compliance_provider_observation?: {available:boolean;source:string;component_count:number;report_created_at:string}; uat_observation?: { available:boolean; status?:string; participants?:number; approved?:number; rejected?:number; pending?:number; reason?:string } }[]; candidates_truncated: boolean; links_truncated: boolean; blocked_observation?: { available: boolean; blocked_items?: number; maximum?: number; within_limit?: boolean; observed_at?: string; reason?: string }; test_set?: {available:boolean; fingerprint?:string; declared:boolean; has_declaration:boolean; reports?:number; tests?:number; passed?:number; reason?:string}; security_set?: {available:boolean;fingerprint?:string;declared:boolean;has_declaration:boolean;complete_scope?:boolean;complete_scope_available?:boolean;open_findings?:number;linked_findings?:number;current_sources?:number;unavailable_sources?:number;reason?:string}; compliance_set?: {available:boolean;fingerprint?:string;declared:boolean;has_declaration:boolean;selected_controls?:number;missing_controls?:number;ignored_artifacts?:number;reason?:string;controls:{key:string;framework:string;controlId:string;title:string;evidenceSource:string;supported:boolean;evidence_present:boolean|null;selected:boolean}[]}; uat_gate?: {available:boolean;status?:string;requirements?:number;approved_requirements?:number;rejected_signoffs?:number;pending_sessions?:number;reason?:string} };
type ItemMappings = { project_id: string; policy_version: number; sprint: Sprint | null; sprint_reason: string | null; can_manage: boolean;
  items: {id:string; key:string | null; title:string | null}[]; items_truncated:boolean; items_unrepresentable:number;
  requirements: {id:string; title:string; external_key:string | null; fingerprint:string}[]; requirements_truncated:boolean;
  links: {id:string; item_id:string; item_current:boolean | null; requirement_id:string; requirement_title:string}[]; links_truncated:boolean;
  item_offset:number; requirement_offset:number; link_offset:number;
  mapping_summary: {available:boolean; items?:number; mapped_items?:number; reason?:string};
  criterion_review: {available:boolean; criteria?:number; approved?:number; reason?:string} };
type Acceptance = {project_id:string; sprint_record_id:string; policy_version:number; can_manage:boolean; available:boolean; reason?:string;
  complete?:boolean; total?:number; accepted?:number; pending?:number; offset:number; truncated:boolean;
  criteria:{id:string; requirement_title:string; text:string; wording_approved:boolean; fingerprint:string | null; unavailable_reason?:string | null; decision:'accepted'|'not_accepted'|null; stale:boolean}[]};
type Form = { blocked: string; pass: string; accepted: string; findings: string; uat: boolean; compliance: boolean };
const emptyForm = (): Form => ({ blocked: '', pass: '', accepted: '', findings: '', uat: false, compliance: false });
const evidenceKey = (value: Pick<Candidate, 'evidence_kind' | 'evidence_id'>) => `${value.evidence_kind}:${value.evidence_id}`;
const labels: Record<string, string> = { test_upload: 'Uploaded test report', security_upload: 'Uploaded security report', compliance_upload: 'Uploaded evidence', test_provider: 'Imported test result', security_provider: 'Imported security evidence', requirement: 'Requirement', uat: 'UAT session' };
const PAGE_SIZE = 100;

function Pages({label, offset, more, disabled, onChange}: {label:string; offset:number; more:boolean; disabled:boolean; onChange:(value:number) => void}) {
  if (!offset && !more) return null;
  return <div className="sprint-qa-pages"><span>{label} · page {Math.floor(offset / PAGE_SIZE) + 1}</span>
    <button type="button" disabled={disabled || offset === 0} onClick={() => onChange(Math.max(0, offset - PAGE_SIZE))}>Previous {label.toLowerCase()}</button>
    <button type="button" disabled={disabled || !more} onClick={() => onChange(offset + PAGE_SIZE)}>Next {label.toLowerCase()}</button></div>;
}

export function SprintQAGateModal({ projectId, onClose, onChanged }: { projectId: string | null; onClose: () => void; onChanged: () => void }) {
  const { active, isCurrent, startRead, beginMutation, endMutation, dialogRef } = useScopedDialog(projectId, onClose);
  const [selected, setSelected] = useState('');
  const selectedRef = useRef(selected); selectedRef.current = selected;
  const [policies, setPolicies] = useState<PolicyList | null>(null);
  const [evidence, setEvidence] = useState<Evidence | null>(null);
  const [mappings, setMappings] = useState<ItemMappings | null>(null);
  const [acceptance, setAcceptance] = useState<Acceptance | null>(null);
  const [acceptanceOffset, setAcceptanceOffset] = useState(0);
  const [form, setForm] = useState<Form>(emptyForm);
  const formDirty = useRef(false);
  const [candidate, setCandidate] = useState('');
  const [completeTestSet, setCompleteTestSet] = useState(false);
  const [reviewedSecurity, setReviewedSecurity] = useState(false);
  const [completeSecurity, setCompleteSecurity] = useState(false);
  const [controlKeys, setControlKeys] = useState<string[]>([]);
  const [reviewedCompliance, setReviewedCompliance] = useState(false);
  const complianceDirty = useRef(false);
  const [itemId, setItemId] = useState('');
  const [requirementId, setRequirementId] = useState('');
  const [itemOffset, setItemOffset] = useState(0);
  const [requirementOffset, setRequirementOffset] = useState(0);
  const [linkOffset, setLinkOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    const signal = startRead();
    setPolicies(null); setEvidence(null); setMappings(null); setAcceptance(null); setCandidate(''); setCompleteTestSet(false); setReviewedSecurity(false); setCompleteSecurity(false); setReviewedCompliance(false); setError(''); setLoading(true);
    if (!projectId) { setLoading(false); return; }
    const project = encodeURIComponent(projectId);
    const read = async () => {
      try {
        const list = await apiRequest<PolicyList>(`/projects/${project}/sprint-qa-policies`, { signal, cache: 'no-store' });
        if (signal.aborted || !isCurrent() || selectedRef.current !== selected) return;
        if (list.project_id !== projectId) throw new Error('Sprint data does not match the selected project.');
        setPolicies(list);
        const sprint = list.sprints.find(row => row.id === selected);
        const policy = list.policies.find(row => row.sprint_record_id === selected);
        setVersion(policy?.version ?? 0);
        if (!formDirty.current) setForm(policy ? { blocked: String(policy.criteria.max_blocked_items), pass: String(policy.criteria.minimum_test_pass_percent),
          accepted: String(policy.criteria.minimum_accepted_criteria_percent), findings: String(policy.criteria.max_open_security_findings),
          uat: policy.criteria.require_uat_signoff, compliance: policy.criteria.require_compliance_evidence } : emptyForm());
        if (sprint && policy) {
          const result = await apiRequest<Evidence>(`/projects/${project}/sprint-qa-policies/${encodeURIComponent(selected)}/evidence`, { signal, cache: 'no-store' });
          if (signal.aborted || !isCurrent() || selectedRef.current !== selected) return;
          if (result.project_id !== projectId || (result.sprint && result.sprint.id !== selected)) throw new Error('Evidence does not match the selected project and sprint.');
          setEvidence(result);
          if (!complianceDirty.current) setControlKeys(result.compliance_set?.controls.filter(row => row.selected).map(row => row.key) ?? []);
          const itemResult = await apiRequest<ItemMappings>(`/projects/${project}/sprint-qa-policies/${encodeURIComponent(selected)}/items?item_offset=${itemOffset}&requirement_offset=${requirementOffset}&link_offset=${linkOffset}`, { signal, cache: 'no-store' });
          if (signal.aborted || !isCurrent() || selectedRef.current !== selected) return;
          if (itemResult.project_id !== projectId || (itemResult.sprint && itemResult.sprint.id !== selected)) throw new Error('Item mappings do not match the selected project and sprint.');
          setMappings(itemResult);
          const decisions = await apiRequest<Acceptance>(`/projects/${project}/sprint-qa-policies/${encodeURIComponent(selected)}/acceptance?offset=${acceptanceOffset}`, {signal, cache:'no-store'});
          if (signal.aborted || !isCurrent() || selectedRef.current !== selected) return;
          if (decisions.project_id !== projectId || decisions.sprint_record_id !== selected) throw new Error('Acceptance decisions do not match the selected project and sprint.');
          setAcceptance(decisions);
        }
      } catch (reason) {
        if (!signal.aborted && isCurrent() && selectedRef.current === selected) setError(reason instanceof Error ? reason.message : 'Sprint QA data is unavailable.');
      } finally {
        if (!signal.aborted && isCurrent() && selectedRef.current === selected) setLoading(false);
      }
    };
    void read();
    return () => { /* startRead aborts earlier reads; scope cleanup aborts on close. */ };
  }, [projectId, selected, refresh, itemOffset, requirementOffset, linkOffset, acceptanceOffset, startRead, isCurrent]);

  const mutate = useCallback(async (path: string, init: RequestInit, message: string) => {
    const sprintAtStart = selected;
    if (!projectId || !sprintAtStart || !beginMutation()) return;
    setSaving(true); setError(''); setNotice('');
    try {
      await apiRequest(path, init);
      if (isCurrent() && selectedRef.current === sprintAtStart) { if (path.endsWith('/compliance-set')) complianceDirty.current = false; if (init.method === 'PUT' && !path.includes('/acceptance/') && !path.endsWith('/test-set') && !path.endsWith('/security-set') && !path.endsWith('/compliance-set')) formDirty.current = false; setLoading(true); setNotice(message); setRefresh(value => value + 1); onChanged(); }
    } catch (reason) {
      if (isCurrent() && selectedRef.current === sprintAtStart) setError(reason instanceof Error ? reason.message : 'Unable to save.');
    } finally {
      endMutation();
      if (isCurrent() && selectedRef.current === sprintAtStart) setSaving(false);
    }
  }, [projectId, selected, beginMutation, endMutation, isCurrent, onChanged]);

  const sprint = policies?.sprints.find(row => row.id === selected);
  const base = projectId && selected ? `/projects/${encodeURIComponent(projectId)}/sprint-qa-policies/${encodeURIComponent(selected)}` : '';
  const savePolicy = (event: FormEvent) => {
    event.preventDefault();
    if (!sprint || !policies?.can_manage || [form.blocked, form.pass, form.accepted, form.findings].some(value => value.trim() === '')) return;
    const criteria: Criteria = { max_blocked_items: Number(form.blocked), minimum_test_pass_percent: Number(form.pass),
      minimum_accepted_criteria_percent: Number(form.accepted), max_open_security_findings: Number(form.findings),
      require_uat_signoff: form.uat, require_compliance_evidence: form.compliance };
    void mutate(base, { method: 'PUT', body: JSON.stringify({ criteria, expected_version: version, sprint_fingerprint: sprint.fingerprint }) }, 'Sprint criteria saved. They have not been evaluated.');
  };
  const addEvidence = () => {
    const row = evidence?.candidates.find(value => evidenceKey(value) === candidate);
    if (!row || !evidence?.sprint || !evidence.can_manage) return;
    void mutate(`${base}/evidence`, { method: 'POST', body: JSON.stringify({ evidence_kind: row.evidence_kind, evidence_id: row.evidence_id,
      evidence_fingerprint: row.fingerprint, sprint_fingerprint: evidence.sprint.fingerprint, expected_policy_version: evidence.policy_version }) }, 'Evidence associated. Its completeness and freshness have not been evaluated.');
  };
  const mapRequirement = () => {
    const requirement = mappings?.requirements.find(row => row.id === requirementId);
    if (!requirement || !mappings?.sprint || !mappings.can_manage || !mappings.items.some(item => item.id === itemId)) return;
    void mutate(`${base}/items`, {method:'POST', body:JSON.stringify({item_id:itemId, requirement_id:requirement.id,
      requirement_fingerprint:requirement.fingerprint, sprint_fingerprint:mappings.sprint.fingerprint,
      expected_policy_version:mappings.policy_version})}, 'Sprint item mapped to the saved requirement.');
  };
  if (!active) return null;
  return <div className="release-governance-backdrop" onClick={onClose}>
    <section className="release-governance-modal sprint-qa-controls" role="dialog" aria-modal="true" aria-label="Sprint QA gate" tabIndex={-1} ref={dialogRef} onClick={event => event.stopPropagation()}>
      <header className="release-governance-header"><div><h2>Sprint QA gate</h2><p>Configure criteria and explicitly associate evidence with one current sprint.</p></div>
        <button className="release-governance-close" aria-label="Close" onClick={onClose}>×</button></header>
      <div className="release-governance-body">
        <p role="status">A breached blocked-item, test, delivery acceptance, security finding, UAT or control evidence check blocks the gate. Checks can be met only with current reviewed evidence for every selected sprint. Declared coverage is not independently verified and this is not compliance certification or release approval.</p>
        {!projectId && <p>Select a project to review sprint evidence.</p>}
        {loading && <p role="status">Loading sprint data…</p>}
        {error && <p role="alert">{error} <button type="button" onClick={() => { formDirty.current = false; setRefresh(value => value + 1); }} disabled={saving}>Refresh</button> (refresh discards unsaved criteria)</p>}{notice && <p role="status">{notice}</p>}
        {policies && <>
          {policies.sprint_reason && <p>{policies.sprint_reason}</p>}
          {(policies.sprints_truncated || policies.policies_truncated) && <p>Only the first 100 records are shown. Narrow the project selection to find other sprints.</p>}
          <label htmlFor="sprint-qa-sprint">Current sprint</label><select id="sprint-qa-sprint" value={selected} disabled={saving} onChange={event => { selectedRef.current = event.target.value; formDirty.current = false; complianceDirty.current = false; setControlKeys([]); setEvidence(null); setMappings(null); setAcceptance(null); setAcceptanceOffset(0); setItemId(''); setRequirementId(''); setItemOffset(0); setRequirementOffset(0); setLinkOffset(0); setForm(emptyForm()); setVersion(0); setSelected(event.target.value); setNotice(''); }}>
            <option value="">Choose a sprint</option>{policies.sprints.map(row => <option key={row.id} value={row.id}>{row.provider} · {row.name}</option>)}
          </select>
          {selected && !sprint && <p>The selected sprint is no longer current or available. Choose another sprint.</p>}
          {sprint && <>
            <p>Last observed: {sprint.observed_at}</p>
            {!policies.can_manage && <p>Only a QA Lead or workspace Admin can save these settings.</p>}
            <form className="release-governance-form" onSubmit={savePolicy}>
              <label>Maximum blocked items<input type="number" min="0" max="100000" step="1" required value={form.blocked} onChange={e => {formDirty.current=true; setForm({ ...form, blocked: e.target.value });}} disabled={!policies.can_manage || saving} /></label>
              <label>Minimum test pass rate (%)<input type="number" min="0" max="100" step="any" required value={form.pass} onChange={e => {formDirty.current=true; setForm({ ...form, pass: e.target.value });}} disabled={!policies.can_manage || saving} /></label>
              <label>Minimum accepted criteria (%)<input type="number" min="0" max="100" step="any" required value={form.accepted} onChange={e => {formDirty.current=true; setForm({ ...form, accepted: e.target.value });}} disabled={!policies.can_manage || saving} /></label>
              <label>Maximum open security findings<input type="number" min="0" max="100000" step="1" required value={form.findings} onChange={e => {formDirty.current=true; setForm({ ...form, findings: e.target.value });}} disabled={!policies.can_manage || saving} /></label>
              <label className="sprint-qa-check"><input type="checkbox" checked={form.uat} onChange={e => {formDirty.current=true; setForm({ ...form, uat: e.target.checked });}} disabled={!policies.can_manage || saving} /> Require UAT sign-off</label>
              <label className="sprint-qa-check"><input type="checkbox" checked={form.compliance} onChange={e => {formDirty.current=true; setForm({ ...form, compliance: e.target.checked });}} disabled={!policies.can_manage || saving} /> Require compliance evidence</label>
              {policies.can_manage && <button className="release-governance-primary" type="submit" disabled={saving || loading}>Save criteria</button>}
            </form>
            {version === 0 && <p>Save criteria before associating evidence.</p>}
            {mappings && <section><h3>Sprint items and requirements</h3>
              <p>Map each item to its saved requirements. A mapping does not approve a requirement or prove test coverage.</p>
              <p>{mappings.mapping_summary.available ? `${mappings.mapping_summary.mapped_items} of ${mappings.mapping_summary.items} sprint items have at least one mapped requirement.` : `Mapping count unavailable · ${mappings.mapping_summary.reason}`}</p>
              <p>{mappings.criterion_review.available
                ? `${mappings.criterion_review.approved} of ${mappings.criterion_review.criteria} mapped criteria have approved wording.`
                : `Criteria review unavailable · ${mappings.criterion_review.reason}`} Approved wording does not establish delivery acceptance or test execution.</p>
              {mappings.sprint_reason && <p>{mappings.sprint_reason}</p>}
              {mappings.items_unrepresentable > 0 && <p>Some provider item identifiers are too long to map. Complete coverage cannot be inferred.</p>}
              {mappings.links.length === 0 && <p>{mappings.link_offset ? 'No mappings on this page.' : 'No item-to-requirement mappings saved.'}</p>}
              <ul>{mappings.links.map(link => { const item = mappings.items.find(row => row.id === link.item_id); return <li key={link.id}>
                {item?.key ?? link.item_id} · {link.requirement_title}{link.item_current === false ? ' · no longer in this sprint' : link.item_current === null ? ' · sprint membership unavailable' : ''}
                {mappings.can_manage && <button type="button" disabled={saving} aria-label={`Remove mapping ${link.item_id} ${link.requirement_title}`} onClick={() => void mutate(`${base}/items/${encodeURIComponent(link.id)}`, {method:'DELETE'}, 'Item mapping removed.')}>Remove</button>}
              </li>; })}</ul>
              <Pages label="Mappings" offset={mappings.link_offset} more={mappings.links_truncated} disabled={saving || loading} onChange={setLinkOffset} />
              {mappings.can_manage && <div>
                <label htmlFor="sprint-qa-item">Sprint item</label><select id="sprint-qa-item" value={itemId} onChange={event => setItemId(event.target.value)} disabled={saving}>
                  <option value="">Choose a sprint item</option>{mappings.items.map(item => <option key={item.id} value={item.id}>{item.key ?? item.id}{item.title ? ` · ${item.title}` : ''}</option>)}
                </select>
                <Pages label="Items" offset={mappings.item_offset} more={mappings.items_truncated} disabled={saving || loading} onChange={value => {setItemId(''); setItemOffset(value);}} />
                <label htmlFor="sprint-qa-requirement">Saved requirement</label><select id="sprint-qa-requirement" value={requirementId} onChange={event => setRequirementId(event.target.value)} disabled={saving}>
                  <option value="">Choose a requirement</option>{mappings.requirements.map(row => <option key={row.id} value={row.id}>{row.external_key ? `${row.external_key} · ` : ''}{row.title}</option>)}
                </select>
                <Pages label="Requirements" offset={mappings.requirement_offset} more={mappings.requirements_truncated} disabled={saving || loading} onChange={value => {setRequirementId(''); setRequirementOffset(value);}} />
                <button className="release-governance-primary" type="button" disabled={saving || loading || !itemId || !requirementId || !mappings.sprint} onClick={mapRequirement}>Map requirement</button>
              </div>}
            </section>}
            {acceptance && <section><h3>Delivery acceptance</h3>
              <p>Record a human decision for each mapped criterion. Approved wording alone does not accept the delivered work; these decisions do not independently verify delivery.</p>
              <p>{acceptance.available ? `${acceptance.accepted} of ${acceptance.total} criteria accepted; ${acceptance.pending} pending or stale.` : `Delivery acceptance unavailable · ${acceptance.reason}`}</p>
              <ul>{acceptance.criteria.map(row => <li key={row.id}><strong>{row.requirement_title}</strong> · {row.text} · {row.decision === 'accepted' ? 'Accepted' : row.decision === 'not_accepted' ? 'Not accepted' : row.stale ? 'Decision stale' : 'Awaiting decision'}
                {!row.fingerprint && <span> · {row.unavailable_reason || 'Decision unavailable.'}</span>}
                {acceptance.can_manage && row.fingerprint && <>
                  <button type="button" disabled={saving || loading} aria-label={`Accept delivery for ${row.text}`} onClick={() => void mutate(`${base}/acceptance/${encodeURIComponent(row.id)}`, {method:'PUT',body:JSON.stringify({decision:'accepted', fingerprint:row.fingerprint, expected_policy_version:acceptance.policy_version})}, 'Delivery acceptance recorded.')}>Accept</button>
                  <button type="button" disabled={saving || loading} aria-label={`Mark delivery not accepted for ${row.text}`} onClick={() => void mutate(`${base}/acceptance/${encodeURIComponent(row.id)}`, {method:'PUT',body:JSON.stringify({decision:'not_accepted', fingerprint:row.fingerprint, expected_policy_version:acceptance.policy_version})}, 'Delivery marked not accepted.')}>Not accepted</button>
                </>}
              </li>)}</ul>
              <Pages label="Criteria" offset={acceptance.offset} more={acceptance.truncated} disabled={saving || loading} onChange={setAcceptanceOffset} />
            </section>}
            {evidence && <section><h3>Associated evidence</h3><p>Associations alone do not verify coverage, freshness, security or sign-off.</p>
              {evidence.blocked_observation && <p>Blocked items at last sync: {evidence.blocked_observation.available
                ? `${evidence.blocked_observation.blocked_items} / maximum ${evidence.blocked_observation.maximum} (${evidence.blocked_observation.within_limit ? 'within limit' : 'above limit'}; observed ${evidence.blocked_observation.observed_at})`
                : `N/A · ${evidence.blocked_observation.reason}`}. A breach blocks the gate; other checks remain unevaluated.</p>}
              {evidence.test_set && <div><p>{evidence.test_set.available
                ? `${evidence.test_set.passed} of ${evidence.test_set.tests} tests passed across ${evidence.test_set.reports} associated ${evidence.test_set.reports === 1 ? 'report' : 'reports'}. ${evidence.test_set.declared ? 'The current test set is declared complete and non-overlapping.' : 'The current test set has not been declared complete and non-overlapping.'} Coverage is not independently verified.`
                : `Sprint test-set result unavailable · ${evidence.test_set.reason}`}</p>
                {evidence.can_manage && evidence.test_set.available && !evidence.test_set.declared && <><label><input type="checkbox" checked={completeTestSet} onChange={event => setCompleteTestSet(event.target.checked)} /> These reports are the complete, non-overlapping test set for this sprint QA policy.</label>
                  <button type="button" disabled={!completeTestSet || saving || loading} onClick={() => void mutate(`${base}/test-set`, {method:'PUT', body:JSON.stringify({expected_policy_version:evidence.policy_version, fingerprint:evidence.test_set?.fingerprint, complete_and_nonoverlapping:true})}, 'Test set declared for this sprint.')}>Declare test set</button></>}
                {evidence.can_manage && evidence.test_set.has_declaration && <button type="button" disabled={saving || loading} onClick={() => void mutate(`${base}/test-set`, {method:'DELETE'}, 'Test-set declaration withdrawn.')}>Withdraw declaration</button>}
              </div>}
              {evidence.uat_gate && <p>{!evidence.uat_gate.available
                ? `Sprint UAT sign-offs unavailable · ${evidence.uat_gate.reason}`
                : evidence.uat_gate.status === 'not_required' ? 'Sprint UAT sign-off is not required by this policy.'
                : `Sprint UAT: ${evidence.uat_gate.status}; ${evidence.uat_gate.approved_requirements} of ${evidence.uat_gate.requirements} mapped requirements have completed approved sessions; ${evidence.uat_gate.rejected_signoffs} rejected sign-off(s), ${evidence.uat_gate.pending_sessions} pending session(s).`}</p>}
              {evidence.security_set && <div><p>{evidence.security_set.available
                  ? `${evidence.security_set.open_findings} open of ${evidence.security_set.linked_findings} associated provider findings; ${evidence.security_set.current_sources} current and ${evidence.security_set.unavailable_sources} unavailable GitHub source inventories. ${evidence.security_set.declared ? 'The current associations were reviewed for this sprint.' : 'The current associations have not been reviewed for this sprint.'} ${evidence.security_set.complete_scope ? 'A complete scope was declared for selected GitHub sources.' : 'A complete GitHub scope has not been declared.'} Other sources and overall security coverage are not verified.`
                : `Sprint security finding review unavailable · ${evidence.security_set.reason}`}</p>
                {evidence.can_manage && evidence.security_set.available && (!evidence.security_set.declared || (evidence.security_set.complete_scope_available && !evidence.security_set.complete_scope)) && <><label><input type="checkbox" checked={reviewedSecurity} onChange={event => setReviewedSecurity(event.target.checked)} /> I reviewed the available GitHub findings and associated those relevant to this sprint.</label>
                  {evidence.security_set.complete_scope_available && <label><input type="checkbox" checked={completeSecurity} onChange={event => setCompleteSecurity(event.target.checked)} /> All findings relevant to this sprint from the selected repositories' current Code Scanning and Dependabot inventories are associated. Other sources are outside this scope.</label>}
                  <button type="button" disabled={!reviewedSecurity || saving || loading} onClick={() => void mutate(`${base}/security-set`, {method:'PUT', body:JSON.stringify({expected_policy_version:evidence.policy_version, fingerprint:evidence.security_set?.fingerprint, findings_relevant:true, complete_scope:completeSecurity})}, 'Sprint security finding review recorded.')}>Record security review</button></>}
                {evidence.can_manage && evidence.security_set.has_declaration && <button type="button" disabled={saving || loading} onClick={() => void mutate(`${base}/security-set`, {method:'DELETE'}, 'Sprint security review withdrawn.')}>Withdraw security review</button>}
              </div>}
              {evidence.compliance_set && <div><h3>Sprint control evidence</h3>
                <p>{evidence.compliance_set.available
                  ? `${evidence.compliance_set.selected_controls} selected controls; ${evidence.compliance_set.missing_controls ?? 'N/A'} missing evidence. ${evidence.compliance_set.declared ? 'The current scope was reviewed.' : 'The current scope has not been reviewed.'} ${evidence.compliance_set.ignored_artifacts} associated artifacts were outside the allowed upload-time window or invalid.`
                  : `Control evidence unavailable · ${evidence.compliance_set.reason}`}</p>
                <p>Associated validated SARIF or SBOM uploads and current GitHub dependency graphs are supported here. Upload time is not evidence age. Evidence presence does not establish control effectiveness or compliance.</p>
                {evidence.compliance_set.controls.map(row => <label key={row.key} className="sprint-qa-check"><input type="checkbox" checked={controlKeys.includes(row.key)} disabled={!evidence.can_manage || !row.supported || saving || loading} onChange={event => {complianceDirty.current=true;setControlKeys(current => event.target.checked ? [...current,row.key] : current.filter(key => key !== row.key));}} /> {row.framework} · {row.controlId} · {row.title} · {row.supported ? (row.evidence_present ? 'evidence present' : 'evidence missing') : 'source not supported for sprint review'}</label>)}
                {evidence.can_manage && evidence.compliance_set.available && <><label className="sprint-qa-check"><input type="checkbox" checked={reviewedCompliance} onChange={event => setReviewedCompliance(event.target.checked)} /> The selected controls apply to this sprint, and the associated evidence is relevant to them.</label>
                  <button type="button" disabled={!reviewedCompliance || !controlKeys.length || saving || loading} onClick={() => void mutate(`${base}/compliance-set`, {method:'PUT',body:JSON.stringify({expected_policy_version:evidence.policy_version,fingerprint:evidence.compliance_set?.fingerprint,control_keys:controlKeys,evidence_relevant:true})}, 'Sprint control evidence review recorded.')}>Record control review</button></>}
                {evidence.can_manage && evidence.compliance_set.has_declaration && <button type="button" disabled={saving || loading} onClick={() => void mutate(`${base}/compliance-set`, {method:'DELETE'}, 'Sprint control review withdrawn.')}>Withdraw control review</button>}
              </div>}
              {(evidence.candidates_truncated || evidence.links_truncated) && <p>Only the first 100 records in each evidence category are shown.</p>}
              {evidence.links.length === 0 && <p>No evidence associated with this sprint.</p>}
              <ul>{evidence.links.map(link => { const item = evidence.candidates.find(row => evidenceKey(row) === evidenceKey(link)); return <li key={link.id}>
                {labels[link.evidence_kind] ?? link.evidence_kind}: {item?.title ?? 'Unavailable or no longer selected'}
                {link.test_observation && <div className="release-governance-hint">{link.test_observation.available
                  ? `${link.test_observation.passed} passed of ${link.test_observation.tests} tests${link.test_observation.failed_or_error != null ? `; ${link.test_observation.failed_or_error} failed or errored` : ''}${link.test_observation.skipped != null ? `; ${link.test_observation.skipped} skipped` : ''}. ${link.test_observation.completed_at ? `Completed: ${link.test_observation.completed_at}` : `Execution time: ${link.test_observation.execution_started_at ?? 'not provided'}`}. This result alone does not establish sprint coverage.`
                  : `Report results unavailable · ${link.test_observation.reason}`}</div>}
                {link.security_observation && <div className="release-governance-hint">{link.security_observation.available
                  ? `Current provider finding: ${link.security_observation.state} · ${link.security_observation.resource_name} · updated ${link.security_observation.updated_at}. This finding alone does not establish sprint-wide security coverage.`
                  : `Finding details unavailable · ${link.security_observation.reason}`}</div>}
                {link.compliance_provider_observation && <div className="release-governance-hint">{link.compliance_provider_observation.source}: {link.compliance_provider_observation.component_count} components · report created {link.compliance_provider_observation.report_created_at}. Evidence presence does not establish compliance.</div>}
                {link.uat_observation && <div className="release-governance-hint">{link.uat_observation.available
                  ? `Recorded UAT session ${link.uat_observation.status}: ${link.uat_observation.participants} assigned participant records; ${link.uat_observation.approved} approved, ${link.uat_observation.rejected} rejected, ${link.uat_observation.pending} pending. This session alone does not establish sprint-wide sign-off.`
                  : `UAT results unavailable · ${link.uat_observation.reason}`}</div>}
                {evidence.can_manage && <button type="button" disabled={saving || loading} onClick={() => void mutate(`${base}/evidence/${encodeURIComponent(link.id)}`, { method: 'DELETE' }, 'Evidence association removed.')}>Remove</button>}
              </li>; })}</ul>
              {evidence.can_manage && <div><label htmlFor="sprint-qa-evidence">Evidence</label><select id="sprint-qa-evidence" value={candidate} onChange={event => setCandidate(event.target.value)} disabled={saving || loading}>
                <option value="">Choose evidence</option>{evidence.candidates.filter(row => !evidence.links.some(link => evidenceKey(link) === evidenceKey(row))).map(row => <option key={evidenceKey(row)} value={evidenceKey(row)}>{labels[row.evidence_kind] ?? row.evidence_kind} · {row.title}{row.observed_at ? ` · ${row.observed_at}` : ''}</option>)}
              </select><button className="release-governance-primary" type="button" onClick={addEvidence} disabled={!candidate || !evidence.sprint || saving || loading}>Associate evidence</button></div>}
            </section>}
          </>}
        </>}
      </div>
    </section>
  </div>;
}
