import type { SeedCard } from './ApiSeedSurface';

export function hasValidQualityScoreCard(card:SeedCard,project:string|null,workspace:string|null):boolean{
  const provenance=card.provenance;
  if(card.title!=='Quality Score'||(provenance?.project_id??null)!==project||(provenance?.workspace_id??null)!==workspace||typeof card.metric?.value!=='string')return false;
  if(card.metric.value==='N/A')return true;
  const match=/^(\d+(?:\.\d{1,2})?)\/100$/.exec(card.metric.value);
  return !!project&&!!workspace&&!!match&&Number(match[1])<=100&&provenance?.source==='approved_quality_policy_and_selected_github_ci_reports'
    &&provenance.record_count===2&&card.metric.label==='configured CI evidence score';
}
