import type { SeedCard } from './ApiSeedSurface';

export function hasValidRiskReductionCard(card:SeedCard,project:string|null,workspace:string|null):boolean {
  const provenance=card.provenance;
  if(card.title!=='Risk Reduction'||(provenance?.project_id??null)!==project||(provenance?.workspace_id??null)!==workspace
      ||typeof card.metric?.value!=='string')return false;
  if(card.metric.value==='N/A')return true;
  const value=Number(card.metric.value);
  return !!project&&!!workspace&&/^\d+$/.test(card.metric.value)&&Number.isSafeInteger(value)&&value>=0
    &&provenance?.source==='source_linked_reviewed_risks_and_recorded_mitigation_outcomes'
    &&Number.isInteger(provenance.record_count)&&Number(provenance.record_count)>0&&value<=Number(provenance.record_count)
    &&card.metric.label==='recorded lower risk reviews';
}
