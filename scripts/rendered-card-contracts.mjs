import assert from 'node:assert/strict';

export const normalizeTitle=value=>value.trim().toLowerCase().replace(/\s+/g,' ');

export function parseCardContracts(source){
  const keys=marker=>{
    const start=source.indexOf(marker);
    assert.ok(start>=0,`Missing backend declaration: ${marker}`);
    const open=source.indexOf('{',start),close=source.indexOf('\n}',open);
    assert.ok(open>=0&&close>open,`Malformed backend declaration: ${marker}`);
    const titles=[...source.slice(open,close).matchAll(/^    "([^"]+)":/gm)].map(match=>normalizeTitle(match[1]));
    assert.ok(titles.length,`No explicit title contracts in ${marker}`);
    return new Set(titles);
  };
  return {
    metrics:keys('CARD_METRIC_RULES: dict[str, tuple[str, str, str, str]] = {'),
    requirements:keys('CARD_DATA_REQUIREMENTS: dict[str, str] = {'),
  };
}

export function apiCardContract(title,contracts){
  const key=normalizeTitle(title);
  if(contracts.metrics.has(key))return {kind:'metric_contract',key};
  if(contracts.requirements.has(key))return {kind:'data_requirement',key};
  throw new Error(`No exact backend metric or data requirement for ${JSON.stringify(title)}`);
}

export function renderedCardContract(card,scope,contracts){
  assert.ok(card.title?.trim(),'Rendered card has no title');
  if(card.seeded)return apiCardContract(card.title,contracts);
  if(scope.view==='dashboard'){
    if(card.title===scope.role)return {kind:'role_access_label'};
    if(card.title==='API & database')return {kind:'separate_live_endpoint',endpoint:'/api/health'};
    if(card.title==='Requirements Intelligence sessions')return {kind:'separate_live_endpoint',endpoint:'/api/ri/sessions'};
  }
  throw new Error(`Unseeded card has no explicit endpoint or role-label contract: ${JSON.stringify(card.title)}`);
}
