import assert from 'node:assert/strict';
import test from 'node:test';
import { cardChatContext } from './cardChatContext.ts';

const card = {
  id: 'capacity', title: 'Team Capacity', metric: {value:'6', label:'units/day'},
  description:'Actual Azure DevOps evidence', status_line:'Ready',
  details:[{label:'Allocation', value:'16 / 30 hours - 53.3%'}],
  provenance:{source:'azure_devops', formula:'remaining work / capacity', calculated_at:'2026-10-11'},
};
test('selected pull-request evidence is bounded, typed and limited to relevant cards', () => {
  const evidence={provider:'github',project_id:'project-a',source_record_id:'record-a',repository:'example/repo',number:75,
    head_sha:'a'.repeat(40),observed_at:'2026-11-15T00:00:00Z',check_reason:null,status_reason:'unavailable',
    checks:Array.from({length:22},(_,i)=>({name:`check ${i}`,status:'completed',conclusion:i===0?'failure':'success',secret:'NEVER-PRINT'})),
    statuses:[{name:'must not appear',state:'success'}],token:'NEVER-PRINT'};
  const text=cardChatContext('CI Gate Status',card,'ready','Workspace / Project / Dev',evidence).messages[0].text;
  assert.match(text,/"main_total":22,"main_returned":20/);
  assert.match(text,/"statuses_total":null,"statuses_returned":0/);
  assert.match(text,/"name":"check 0","status":"completed","conclusion":"failure"/);
  assert.doesNotMatch(text,/check 20|must not appear|NEVER-PRINT/);
  assert.match(text,/not proof of a merge or release decision/);
  assert.doesNotMatch(cardChatContext('Team Capacity',card,'ready','Workspace',evidence).messages[0].text,/Selected pull request evidence/);
  assert.match(cardChatContext('CI Gate Status',card,'ready','Workspace',{...evidence,head_sha:'wrong'}).messages[0].text,/evidence is invalid or unavailable/);
});
test('Azure pull-request snapshots preserve blocking state and unavailable policy evidence', () => {
  const evidence={provider:'azure_devops',project_id:'project-a',source_record_id:'record-a',repository:'Azure test',number:1,
    head_sha:'b'.repeat(40),observed_at:'2026-11-15T00:00:00Z',policy_reason:null,status_reason:null,
    policies:[{name:'Build validation',status:'rejected',blocking:true}],statuses:[]};
  const text=cardChatContext('Pre-PR Checklist',card,'ready','Workspace',evidence).messages[0].text;
  assert.match(text,/last merge source, which may lag/);
  assert.match(text,/"name":"Build validation","status":"rejected","blocking":true/);
  assert.match(text,/"statuses_total":0/);
});
test('passes API metric, details, source, formula, timestamp and scope', () => {
  const text = cardChatContext(card.title, card, 'ready', 'Test / Project / Dev').messages[0].text;
  for (const expected of ['6 units/day','16 / 30 hours - 53.3%','azure_devops','2026-10-11','Test / Project / Dev']) assert.ok(text.includes(expected));
  assert.ok(text.includes('Scope (workspace / project / environment / optional view): Test / Project / Dev'));
  assert.ok(text.includes('Detail rows supplied: 1'));
  assert.ok(text.includes('Detail - Allocation: 16 / 30 hours - 53.3%'));
});
test('a measured zero and its detail rows remain distinct from zero returned records', () => {
  const text = cardChatContext('Open Defects', {...card, metric:{value:'0',label:'open defects'},
    details:[{label:'Current open defects',value:'0'},{label:'Complete selected source projects',value:'1'}],
    provenance:{source:'complete_inventory',record_count:0}}, 'ready','Workspace / Project / Dev').messages[0].text;
  assert.ok(text.includes('Card value: 0 open defects'));
  assert.ok(text.includes('Detail rows supplied: 2'));
  assert.ok(text.includes('Detail - Complete selected source projects: 1'));
  assert.ok(text.includes('Evidence records: 0'));
  assert.ok(!text.includes('Card value: N/A'));
});
test('QA story context includes only validated mapped stories and never arbitrary fields', () => {
  const storyCard = {...card, metric:{value:'1',label:'stories in QA'}, qa_stories:{total:1,truncated:false,items:[{
    id:'EG-1',title:'Selected story',status:'Testing',provider:'jira',source_project:'Jira project',project:'EngOS project',token:'MUST-NOT-APPEAR',
  }]}};
  const text = cardChatContext('Stories in QA',storyCard,'ready','Test').messages[0].text;
  assert.ok(text.includes('QA story evidence: 1 of 1 returned; complete list'));
  assert.ok(text.includes('Selected story'));
  assert.ok(!text.includes('MUST-NOT-APPEAR'));
  const partial = cardChatContext('Stories in QA',{...storyCard,qa_stories:{...storyCard.qa_stories,total:2}},'ready','Test').messages[0].text;
  assert.ok(partial.includes('QA story list is unavailable or inconsistent'));
  assert.ok(!partial.includes('Selected story'));
});
test('stale test context includes only validated source evidence', () => {
  const staleCard = {...card,metric:{value:'1',label:'stale generated tests'},stale_case_evidence:{total:1,truncated:false,items:[{
    id:'case-1',title:'Stale case',requirement:'Saved requirement',criterion:'Updated criterion',project:'Test project',secret:'MUST-NOT-APPEAR',
  }]}};
  const text = cardChatContext('Stale Test Register',staleCard,'ready','Test').messages[0].text;
  assert.ok(text.includes('Stale generated test evidence: 1 of 1 returned; complete list'));
  assert.ok(text.includes('Updated criterion'));
  assert.ok(!text.includes('MUST-NOT-APPEAR'));
  const incomplete = cardChatContext('Stale Test Register',{...staleCard,stale_case_evidence:{...staleCard.stale_case_evidence,total:2}},'ready','Test').messages[0].text;
  assert.ok(incomplete.includes('Stale generated test list is unavailable or inconsistent'));
  assert.ok(!incomplete.includes('Updated criterion'));
});
test('drift dashboard chat separates scoped RI source evidence from unavailable organization drift', () => {
  const staleCard={...card,title:'Stale Tests',metric:{value:'1',label:'stale generated tests'},stale_case_evidence:{total:1,truncated:false,items:[{
    id:'case-1',title:'Scoped stale case',requirement:'Saved requirement',criterion:'Updated criterion',project:'Test project',secret:'MUST-NOT-APPEAR',
  }]}};
  const orgCard={...card,title:'Org-wide Drift Dashboard',metric:{value:'N/A',label:'organization-wide drift'}};
  const context=related=>cardChatContext(orgCard.title,orgCard,'ready','Workspace / Project / Dev',undefined,related).messages[0].text;
  assert.match(context(staleCard),/Organization-wide drift remains unavailable/);
  assert.match(context(staleCard),/Stale generated test evidence: 1 of 1 returned/);
  assert.match(context(staleCard),/Scoped stale case/);assert.doesNotMatch(context(staleCard),/MUST-NOT-APPEAR/);
  assert.match(context({...staleCard,stale_case_evidence:{...staleCard.stale_case_evidence,total:2}}),/unavailable or inconsistent/);
  assert.doesNotMatch(context({...staleCard,stale_case_evidence:{...staleCard.stale_case_evidence,total:2}}),/Scoped stale case/);
  assert.match(context(undefined),/Stale generated test evidence is unavailable/);
  assert.doesNotMatch(cardChatContext('Other card',orgCard,'ready','Workspace',undefined,staleCard).messages[0].text,/Scoped stale case/);
});
test('workflow telemetry chat includes only a consistent bounded run list', () => {
  const workflow={...card,metric:{value:'1',label:'pipeline runs'},workflow_runs:{total:1,truncated:false,items:[{source_record_id:'record-1',id:'1',title:'Build',project:'Test',provider:'github_actions',resource:'example/repo',status:'completed',result:'failure',updated_at:'2026-11-15T00:00:00Z',secret:'MUST-NOT-APPEAR'}]}};
  const text=cardChatContext('Workflow Execution Telemetry',workflow,'ready','Test').messages[0].text;
  assert.match(text,/Observed CI run evidence: 1 of 1 returned/);assert.match(text,/"result":"failure"/);assert.doesNotMatch(text,/MUST-NOT-APPEAR/);
  const partial=cardChatContext('Workflow Execution Telemetry',{...workflow,workflow_runs:{...workflow.workflow_runs,total:2}},'ready','Test').messages[0].text;
  assert.match(partial,/list is unavailable or inconsistent/);assert.doesNotMatch(partial,/"result":"failure"/);
});
test('schedule context preserves status and says completion percentages are unavailable', () => {
  const text = cardChatContext('Gantt Chart', {...card, tasks:[{id:'task-1',name:'Dated task',start:'2026-11-01',end:'2026-11-03',status:'In Progress',progress:null,dependencies:null,type:'task'}]}, 'ready','Test').messages[0].text;
  assert.ok(text.includes('Task completion percentages are unavailable'));
  assert.ok(text.includes('"status":"In Progress"'));
  assert.ok(text.includes('"progress":null'));
  assert.ok(text.includes('Task dependencies are unavailable'));
  assert.ok(text.includes('"dependencies":null'));
});
test('loading, error, missing and ambiguous cards fail closed without fixtures', () => {
  for (const state of ['loading','API unavailable','no unique card instance','no mapped evidence']) {
    const text = cardChatContext('Coverage', undefined, state, 'Test').messages[0].text;
    assert.ok(text.includes('Card value: N/A'));
    assert.ok(text.includes(state));
  }
});
test('preserves unavailable API reason without substituting another metric', () => {
  const text = cardChatContext('Coverage', {...card, metric:{value:'N/A',label:'unavailable'}, provenance:{source:'tests',reason:'No complete import'}}, 'ready','Test').messages[0].text;
  assert.ok(text.includes('No complete import'));
  assert.ok(text.includes('Card value: N/A'));
});
test('includes typed collections and sprint evidence but never arbitrary secret fields', () => {
  const text = cardChatContext('Schedule', {...card,
    tasks:[{id:'EGVT-3',name:'Test story',start:'2026-10-11',end:'2026-10-16',progress:0,dependencies:[],type:'task'}],
    defects:[{id:'2',title:'Test defect',status:'Open',token:'MUST-NOT-APPEAR'}],
    client_secret:'MUST-NOT-APPEAR',
    provenance:{source:'sprint',sprint_evidence:[{source:'jira',name:'Sprint 2',available:true,reasons:[],deadline:'2026-11-08'}]},
  },'ready','Test').messages[0].text;
  assert.ok(text.includes('EGVT-3'));
  assert.ok(text.includes('Test defect'));
  assert.ok(text.includes('Sprint 2'));
  assert.ok(!text.includes('MUST-NOT-APPEAR'));
});
test('large cards stay bounded and explicitly disclose omitted evidence', () => {
  const text = cardChatContext('Large card',{...card,details:Array.from({length:100},(_,i)=>({label:`Row ${i}`,value:'x'.repeat(200)}))},'ready','Test').messages[0].text;
  assert.ok(text.length <= 8000);
  assert.ok(text.includes('Context truncated'));
});
test('includes available sprint status counts without exposing arbitrary provenance fields', () => {
  const text = cardChatContext('AI Suggestions', {...card, provenance: {source:'sprint',
    sprint_status_counts:{total:3,completed:1,unfinished:2,in_progress:1,not_started:1,blocked:0,carryover:0},
    token:'MUST-NOT-APPEAR'}}, 'ready','Test / Project / Dev').messages[0].text;
  assert.ok(text.includes('Sprint status counts: {"total":3,"completed":1,"unfinished":2'));
  assert.ok(!text.includes('MUST-NOT-APPEAR'));
});
test('includes only sprint item names and estimate evidence in the snapshot', () => {
  const text = cardChatContext('AI Suggestions', {...card, provenance: {source:'sprint',
    sprint_item_evidence:{items:[{id:'EG-1',title:'Fix login',token:'secret'}],complete:true,story_points:3,token:'secret'}}},
  'ready','Test / Project / Dev').messages[0].text;
  assert.ok(text.includes('Sprint item evidence: {"items":[{"id":"EG-1","title":"Fix login"}]'));
  assert.ok(!text.includes('secret'));
});
test('includes only completed sprint item fields without leaking arbitrary data', () => {
  const text = cardChatContext('AI Suggestions', {...card, provenance: {source:'sprint',
    sprint_item_evidence:{items:[],complete:true,story_points:0,completed_items:[{id:'EG-2',title:'Finished',token:'secret'}],completed_complete:true,completed_story_points:5}}},
  'ready','Test / Project / Dev').messages[0].text;
  assert.ok(text.includes('Completed sprint item evidence: {"items":[{"id":"EG-2","title":"Finished"}],"complete":true,"story_points":5}'));
  assert.ok(!text.includes('secret'));
});
test('includes only status evidence fields without leaking arbitrary data', () => {
  const text = cardChatContext('AI Suggestions', {...card, provenance: {source:'sprint',
    sprint_item_evidence:{items:[],complete:true,story_points:0,in_progress_items:[{id:'A',title:'Active',token:'secret'}],in_progress_complete:true,blocked_items:[{id:'B',title:'Blocked',token:'secret'}],blocked_complete:true}}}, 'ready','Test').messages[0].text;
  assert.ok(text.includes('In-progress sprint item evidence: {"items":[{"id":"A","title":"Active"}],"complete":true,"story_points":null}'));
  assert.ok(text.includes('Blocked sprint item evidence: {"items":[{"id":"B","title":"Blocked"}],"complete":true,"story_points":null}'));
  assert.ok(!text.includes('secret'));
});
test('includes the measured blocked subset points in the snapshot', () => {
  const text = cardChatContext('AI Suggestions', {...card, provenance: {source:'sprint',
    sprint_item_evidence:{items:[],complete:true,story_points:4,blocked_items:[{id:'4',title:'Blocked'}],blocked_complete:true,blocked_story_points:3}}}, 'ready','Test').messages[0].text;
  assert.ok(text.includes('Blocked sprint item evidence: {"items":[{"id":"4","title":"Blocked"}],"complete":true,"story_points":3}'));
});
test('includes only not-started item identity and title', () => {
  const text = cardChatContext('AI Suggestions', {...card, provenance: {source:'sprint',
    sprint_item_evidence:{items:[],complete:true,story_points:0,not_started_items:[{id:'N-1',title:'Waiting',token:'secret'}],not_started_complete:true}}}, 'ready','Test').messages[0].text;
  assert.ok(text.includes('Not-started sprint item evidence: {"items":[{"id":"N-1","title":"Waiting"}],"complete":true,"story_points":null}'));
  assert.ok(!text.includes('secret'));
});
test('includes only carry-over item identity and title', () => {
  const text = cardChatContext('AI Suggestions', {...card, provenance: {source:'sprint',
    sprint_item_evidence:{items:[],complete:true,story_points:0,carryover_items:[{id:'C-1',title:'Carried',token:'secret'}],carryover_complete:true}}}, 'ready','Test').messages[0].text;
  assert.ok(text.includes('Carry-over sprint item evidence: {"items":[{"id":"C-1","title":"Carried"}],"complete":true,"story_points":null}'));
  assert.ok(!text.includes('secret'));
});
test('includes only explicit carry-over detail fields', () => {
  const text = cardChatContext('AI Suggestions', {...card, provenance: {source:'sprint',
    sprint_item_evidence:{items:[],complete:true,story_points:0,carryover_items:[{id:'C-1',title:'Carried'}],carryover_complete:true,
      carryover_detail:{items:[{id:'C-1',title:'Carried',state:'in_progress',blocked:true,story_points:3,estimate_required:true,token:'secret'}],complete:true}}}}, 'ready','Test').messages[0].text;
  assert.ok(text.includes('Carry-over detail evidence: {"items":[{"id":"C-1","title":"Carried","state":"in_progress","blocked":true,"story_points":3,"estimate_required":true}],"complete":true}'));
  assert.ok(!text.includes('secret'));
});
