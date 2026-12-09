import type { SeedCard } from './ApiSeedSurface';
import type { ChatContext } from '../../types';
import type { PullRequestEvidence } from '../modals/CodeReviewQueueModal';

export function cardChatContext(title: string, card: SeedCard | undefined, status: string, scope: string, pullRequestEvidence?: PullRequestEvidence, relatedStaleCard?: SeedCard): ChatContext {
  const lines = [`Selected card: ${title}`, `Scope (workspace / project / environment / optional view): ${scope}`];
  const appendStaleEvidence = (source: SeedCard) => {
    const evidence = source.stale_case_evidence;
    const total = /^\d+$/.test(source.metric.value) ? Number(source.metric.value) : null;
    if (total !== null && Number.isSafeInteger(total) && evidence && Array.isArray(evidence.items) && evidence.total === total
      && evidence.truncated === (total > 50) && evidence.items.length === Math.min(total, 50)) {
      lines.push(`Stale generated test evidence: ${evidence.items.length} of ${total} returned; ${evidence.truncated ? 'additional tests omitted' : 'complete list'}. Source fingerprint drift does not measure implementation or code drift.`);
      for (const {id, title: caseTitle, requirement, criterion, project} of evidence.items) {
        lines.push(`Stale generated test: ${JSON.stringify({id, title: caseTitle, requirement, criterion, project})}`);
      }
    } else lines.push('Stale generated test list is unavailable or inconsistent; do not infer individual tests.');
  };
  if (!card) {
    lines.push('Card value: N/A', `Live evidence unavailable: ${status}. No sample card values are supplied.`);
  } else {
    lines.push(`Card value: ${card.metric.value} ${card.metric.label}`, card.description, `Status: ${card.status_line}`);
    if (card.tasks?.some(task => task.progress == null)) lines.push('Task completion percentages are unavailable; do not infer them from workflow status or planned dates.');
    if (card.tasks?.some(task => task.dependencies == null)) lines.push('Task dependencies are unavailable; do not infer that dependencies are absent.');
    lines.push(`Detail rows supplied: ${card.details?.length ?? 0}`);
    for (const detail of card.details ?? []) lines.push(`Detail - ${detail.label}: ${detail.value}`);
    if (title === 'Stories in QA' && card.qa_stories) {
      const evidence = card.qa_stories;
      const total = /^\d+$/.test(card.metric.value) ? Number(card.metric.value) : null;
      if (total !== null && Number.isSafeInteger(total) && Array.isArray(evidence.items) && evidence.total === total
        && evidence.truncated === (total > 50) && evidence.items.length === Math.min(total, 50)) {
        lines.push(`QA story evidence: ${evidence.items.length} of ${total} returned; ${evidence.truncated ? 'additional stories omitted' : 'complete list'}. Mapped status does not prove test execution or approval.`);
        for (const {id, title: storyTitle, status: storyStatus, provider, source_project, project} of evidence.items) {
          lines.push(`QA story: ${JSON.stringify({id, title: storyTitle, status: storyStatus, provider, source_project, project})}`);
        }
      } else lines.push('QA story list is unavailable or inconsistent; do not infer individual stories.');
    }
    if (['Stale Test Register', 'Stale Tests', 'Pipeline Drift'].includes(title) && card.stale_case_evidence) appendStaleEvidence(card);
    if (title === 'Workflow Execution Telemetry') {
      const runs = card.workflow_runs;
      const total = /^\d+$/.test(card.metric.value) ? Number(card.metric.value) : null;
      if (total !== null && Number.isSafeInteger(total) && runs && Array.isArray(runs.items) && runs.total === total
        && runs.truncated === (total > 50) && runs.items.length === Math.min(total, 50)
        && runs.items.every(item => item && typeof item.source_record_id === 'string' && item.source_record_id.length > 0)
        && new Set(runs.items.map(item => item.source_record_id)).size === runs.items.length) {
        lines.push(`Observed CI run evidence: ${runs.items.length} of ${total} returned; ${runs.truncated ? 'additional runs omitted' : 'complete selected windows'}. Runs are not deployment results or release approval.`);
        for (const {id, title: runTitle, project, provider, resource, status: runStatus, result, updated_at} of runs.items) {
          lines.push(`Observed CI run: ${JSON.stringify({id, title:runTitle, project, provider, resource, status:runStatus, result, updated_at})}`);
        }
      } else lines.push('Observed CI run list is unavailable or inconsistent; do not infer individual runs.');
    }
    const provenance = card.provenance;
    if (provenance) {
      lines.push(`Source: ${provenance.source}`, `Calculated at: ${provenance.calculated_at ?? 'unavailable'}`);
      if (provenance.formula) lines.push(`Formula: ${provenance.formula}`);
      if (title === 'AI Suggestions' && provenance.sprint_status_counts) {
        const { total, completed, unfinished, in_progress, not_started, blocked, carryover } = provenance.sprint_status_counts;
        lines.push(`Sprint status counts: ${JSON.stringify({ total, completed, unfinished, in_progress, not_started, blocked, carryover })}`);
      }
      if (title === 'AI Suggestions' && provenance.sprint_item_evidence) {
        const { items, complete, story_points } = provenance.sprint_item_evidence;
        lines.push(`Sprint item evidence: ${JSON.stringify({ items: items.map(({id, title}) => ({id, title})), complete, story_points })}`);
        const { completed_items, completed_complete, completed_story_points } = provenance.sprint_item_evidence;
        if (completed_items && completed_complete !== undefined && completed_story_points !== undefined) {
          lines.push(`Completed sprint item evidence: ${JSON.stringify({ items: completed_items.map(({id, title}) => ({id, title})), complete: completed_complete, story_points: completed_story_points })}`);
        }
        const { in_progress_items, in_progress_complete, in_progress_story_points, not_started_items, not_started_complete, not_started_story_points, blocked_items, blocked_complete, blocked_story_points, carryover_items, carryover_complete } = provenance.sprint_item_evidence;
        for (const [label, statusItems, statusComplete, points] of [
          ['In-progress', in_progress_items, in_progress_complete, in_progress_story_points], ['Not-started', not_started_items, not_started_complete, not_started_story_points], ['Blocked', blocked_items, blocked_complete, blocked_story_points], ['Carry-over', carryover_items, carryover_complete, null],
        ] as const) {
          if (statusItems && statusComplete !== undefined) {
            lines.push(`${label} sprint item evidence: ${JSON.stringify({ items: statusItems.map(({id, title}) => ({id, title})), complete: statusComplete, story_points: points ?? null })}`);
          }
        }
        const carryoverDetail = provenance.sprint_item_evidence.carryover_detail;
        if (carryoverDetail) {
          lines.push(`Carry-over detail evidence: ${JSON.stringify({items: carryoverDetail.items.map(({id, title, state, blocked, story_points, estimate_required}) => ({id, title, state, blocked, story_points, estimate_required})), complete: carryoverDetail.complete})}`);
        }
      }
      if (provenance.reason) lines.push(`Unavailable reason: ${provenance.reason}`);
      if (provenance.mapping_status) lines.push(`Mapping: ${provenance.mapping_status}`);
      if (provenance.record_count != null) lines.push(`Evidence records: ${provenance.record_count}`);
      for (const sprint of provenance.sprint_evidence ?? []) lines.push(
        `${sprint.source}: ${sprint.name}; ${sprint.available ? sprint.reasons.join(', ') || 'no blocked/overdue risk signals' : 'risk evidence unavailable'}; deadline: ${sprint.deadline ?? 'unavailable'}`,
      );
    }
    // Only API card presentation fields, never arbitrary connector/configuration objects.
    for (const [label, records, fields] of [
      ['Schedule tasks', card.tasks, ['id', 'name', 'start', 'end', 'status', 'progress', 'dependencies', 'type']],
      ['Items', card.items, ['title', 'description', 'cta']],
      ['Test cases', card.test_cases, ['id', 'title', 'project', 'status']],
      ['Defects', card.defects, ['id', 'title', 'project', 'status', 'priority', 'source']],
      ['UAT sessions', card.uat_sessions, ['id', 'title', 'status', 'due_on', 'assignment_count', 'result_count', 'signoff_count']],
      ['RI sessions', card.ri_sessions, ['id', 'title', 'status', 'updated_at', 'project_name']],
    ] as const) {
      if (records?.length) {
        lines.push(`${label}: ${records.length} returned records`);
        for (const record of records) lines.push(`${label}: ${JSON.stringify(Object.fromEntries(
          Object.entries(record).filter(([key]) => fields.some(field => field === key)),
        ))}`);
      }
    }
  }
  if (title === 'Org-wide Drift Dashboard') {
    lines.push('Organization-wide drift remains unavailable; RI source drift is limited to the selected project or workspace and is not implementation drift.');
    if (relatedStaleCard?.title === 'Stale Tests') appendStaleEvidence(relatedStaleCard);
    else lines.push('Stale generated test evidence is unavailable for this scope.');
  }
  if (pullRequestEvidence && ['CI Gate Status', 'Pre-PR Checklist'].includes(title)) {
    const evidence = pullRequestEvidence;
    const commonValid = ['github', 'azure_devops'].includes(evidence.provider) && typeof evidence.repository === 'string'
      && evidence.repository.length > 0 && evidence.repository.length <= 255 && Number.isSafeInteger(evidence.number) && evidence.number > 0
      && /^[0-9a-f]{40}$/.test(evidence.head_sha) && typeof evidence.observed_at === 'string' && Number.isFinite(Date.parse(evidence.observed_at))
      && Array.isArray(evidence.statuses) && evidence.statuses.length <= 100 && (evidence.status_reason === null || typeof evidence.status_reason === 'string');
    const specificValid = evidence.provider === 'github'
      ? Array.isArray(evidence.checks) && evidence.checks.length <= 100 && (evidence.check_reason === null || typeof evidence.check_reason === 'string')
      : evidence.provider === 'azure_devops' && Array.isArray(evidence.policies) && evidence.policies.length <= 100 && (evidence.policy_reason === null || typeof evidence.policy_reason === 'string');
    const safeName = (value:unknown) => typeof value === 'string' && value.length > 0 && value.length <= 255 && !/[\u0000-\u001f\u007f]/.test(value);
    const rowsValid = commonValid && specificValid && evidence.statuses.every(row => row && safeName(row.name) &&
      (evidence.provider === 'github' ? ['pending','success','failure','error'] : ['notSet','pending','succeeded','failed','error','notApplicable']).includes(row.state))
      && (evidence.provider === 'github'
        ? evidence.checks.every(row => row && safeName(row.name) && ['queued','in_progress','completed','waiting','requested','pending'].includes(row.status)
          && (row.conclusion === null || ['success','failure','neutral','cancelled','skipped','timed_out','action_required','stale','startup_failure'].includes(row.conclusion))
          && ((row.status === 'completed') === (row.conclusion !== null)))
        : evidence.policies.every(row => row && safeName(row.name) && ['queued','running','approved','rejected','notApplicable','broken','notSet'].includes(row.status)
          && (row.blocking === null || typeof row.blocking === 'boolean')));
    if (rowsValid) {
      const main = evidence.provider === 'github' ? evidence.checks : evidence.policies;
      const mainUnavailable = evidence.provider === 'github' ? evidence.check_reason !== null : evidence.policy_reason !== null;
      const mainLines = evidence.provider === 'github'
        ? evidence.checks.slice(0,20).map(row => `PR check runs: ${JSON.stringify({name:row.name.slice(0,140),status:row.status,conclusion:row.conclusion})}`)
        : evidence.policies.slice(0,20).map(row => `PR policy evaluations: ${JSON.stringify({name:row.name.slice(0,140),status:row.status,blocking:row.blocking})}`);
      const statusLines = evidence.statuses.slice(0,20).map(row => `PR status: ${JSON.stringify({name:row.name.slice(0,140),state:row.state})}`);
      let remaining = Math.max(0, 7400 - lines.join('\n').length - 800);
      const take = (items:string[]) => items.filter(line => { if (line.length + 1 > remaining) return false; remaining -= line.length + 1; return true; });
      const returnedMain = mainUnavailable ? [] : take(mainLines);
      const returnedStatuses = evidence.status_reason ? [] : take(statusLines);
      const meta = {provider:evidence.provider, repository:evidence.repository, number:evidence.number, source_sha:evidence.head_sha,
        observed_at:evidence.observed_at, source_meaning:evidence.provider === 'github' ? 'pull request head' : 'last merge source, which may lag',
        main_kind:evidence.provider === 'github' ? 'check runs' : 'policy evaluations', main_total:mainUnavailable ? null : main.length,
        main_returned:returnedMain.length, statuses_total:evidence.status_reason ? null : evidence.statuses.length,
        statuses_returned:returnedStatuses.length};
      lines.push(`Selected pull request evidence: ${JSON.stringify(meta)}`);
      lines.push(...returnedMain, ...returnedStatuses);
      lines.push('Pull-request evidence is a point-in-time provider snapshot, not proof of a merge or release decision. Null totals mean unavailable; returned counts below totals mean rows are omitted.');
    } else lines.push('Selected pull-request evidence is invalid or unavailable; do not infer its values.');
  }
  lines.push('Imported card snapshot, not direct access to the provider. Advisory only; no source changes are made.');
  let text = '';
  for (const line of lines) {
    if (text.length + line.length + 1 > 7900) {
      text += '\nContext truncated to the chat limit; omitted evidence must not be inferred.';
      break;
    }
    text += `${text ? '\n' : ''}${line}`;
  }
  return {
    pills: [title, 'Analysis'], messages: [{ role: 'bot', text }],
    placeholder: `Ask about ${title}...`,
    quickPrompts: [`Analyse ${title} and suggest improvements`, `What risks should I watch for in ${title}?`],
  };
}
