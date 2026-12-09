import {test} from 'node:test';
import assert from 'node:assert/strict';
import {qualitySnapshotCsv,QUALITY_EVIDENCE_CATEGORIES} from './qualitySnapshotExport.ts';

const card={title:'Quality Evidence Snapshot',metric:{value:'N/A',label:'evidence categories'},description:'Missing evidence remains unavailable.',
  details:QUALITY_EVIDENCE_CATEGORIES.map((label,index)=>({label,value:index===0?'=untrusted formula':'N/A · no source'})),
  provenance:{project_id:'p1',workspace_id:'w1',source:'source',formula:'formula'}};

test('exports scoped evidence, unavailable reasons and safe spreadsheet cells',()=>{
  const csv=qualitySnapshotCsv(card,'p1','w1','+untrusted project');
  assert.match(csv,/"Scope","'\+untrusted project"/);
  assert.match(csv,/"Requirement traceability","'=untrusted formula"/);
  assert.match(csv,/"N\/A · no source"/);
  assert.match(csv,/not a release decision/);
  assert.match(csv,/"Calculated at","Unavailable"/);
});

test('rejects foreign, incomplete, duplicated and unscoped evidence',()=>{
  assert.equal(qualitySnapshotCsv(card,'p2','w1','Project'),null);
  assert.equal(qualitySnapshotCsv(card,'p1','w2','Project'),null);
  assert.equal(qualitySnapshotCsv(card,null,null,'No scope'),null);
  assert.equal(qualitySnapshotCsv({...card,details:card.details.slice(1)},'p1','w1','Project'),null);
  assert.equal(qualitySnapshotCsv({...card,details:[...card.details,card.details[0]]},'p1','w1','Project'),null);
  assert.equal(qualitySnapshotCsv({...card,provenance:{...card.provenance,project_id:null}},null,'w1','Workspace')?.includes('All projects in workspace'),true);
});
