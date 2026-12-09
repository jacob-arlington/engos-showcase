import {test} from 'node:test';
import assert from 'node:assert/strict';
import {collectTraceabilityExport,traceabilityCsv} from './traceabilityExport.ts';

const row=(id,title='Saved requirement')=>({id,title,status:'draft',project_id:'p',project_name:'Project',updated_at:'2026-11-15T00:00:00Z',criteria:1,approved:0,links:1,unlinked_criteria:0,invalid_links:0,session_id:null});
const page=(rows,next_cursor=null)=>({project_id:'p',workspace_id:'w',source:'saved',calculated_at:'2026-11-15T00:00:00Z',freshness_reason:'No freshness evidence.',read_only:true,gaps_only:false,summary:{requirements:2,linked_requirements:2,coverage_percent:100},requirements:rows,next_cursor});
test('collects every page and exports explicit counts with spreadsheet-safe text',async()=>{
 const calls=[];const result=await collectTraceabilityExport(async after=>{calls.push(after);return after?page([row('b','=cmd')]):page([row('a','Title, "quoted"')],'a');});
 assert.deepEqual(calls,[undefined,'a']);assert.equal(result.requirements.length,2);
 const csv=traceabilityCsv(result,'+untrusted scope');assert.match(csv,/"'\+untrusted scope"/);assert.match(csv,/"'=cmd"/);assert.match(csv,/"Title, ""quoted"""/);
 assert.match(csv,/not individual criterion links/);assert.match(csv,/Pages are read separately/);
});
test('rejects partial, changed, duplicate and foreign pages',async()=>{
 await assert.rejects(collectTraceabilityExport(async()=>page([row('a')])),/changed/);
 await assert.rejects(collectTraceabilityExport(async after=>after?{...page([row('b')]),summary:{requirements:3,linked_requirements:2,coverage_percent:67}}:page([row('a')],'a')),/changed/);
 await assert.rejects(collectTraceabilityExport(async after=>after?page([row('a')]):page([row('a')],'a')),/inconsistent/);
 await assert.rejects(collectTraceabilityExport(async()=>page([{...row('a'),project_id:'foreign'}])),/inconsistent/);
 await assert.rejects(collectTraceabilityExport(async()=>({...page([]),gaps_only:true})),/incomplete/);
});
test('exports empty scoped inventories without inventing a percentage',async()=>{
 const empty={...page([]),summary:{requirements:0,linked_requirements:0,coverage_percent:null}};
 const csv=traceabilityCsv(await collectTraceabilityExport(async()=>empty),'Empty project');
 assert.match(csv,/"Structural coverage percent","N\/A"/);
});
