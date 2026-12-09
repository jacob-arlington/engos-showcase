import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {apiCardContract,parseCardContracts,renderedCardContract} from './rendered-card-contracts.mjs';

const source=readFileSync('backend/app/project_card_metrics.py','utf8');
const contracts=parseCardContracts(source),dashboard={role:'Admin',view:'dashboard'};

test('Real native metrics and explicit unavailable requirements are separate registered contracts',()=>{
  assert.deepEqual(apiCardContract('  Policy   Findings ',contracts),{kind:'metric_contract',key:'policy findings'});
  assert.deepEqual(apiCardContract('Access Control',contracts),{kind:'data_requirement',key:'access control'});
  assert.deepEqual(renderedCardContract({title:'System Status',seeded:true},dashboard,contracts),{kind:'metric_contract',key:'system status'});
});

test('Unknown rendered API titles fail even when an empty fixture could return N/A',()=>{
  assert.throws(()=>renderedCardContract({title:'Unregistered fixture metric',seeded:true},dashboard,contracts),/No exact backend/);
  assert.throws(()=>apiCardContract('Unregistered supporting title',contracts),/No exact backend/);
});

test('Unknown and registered metric titles cannot bypass the API surface as unseeded cards',()=>{
  for(const title of ['Unregistered fixture metric','Policy Findings','Access Control',''])
    assert.throws(()=>renderedCardContract({title,seeded:false},dashboard,contracts));
});

test('Only the current dashboard role label is exempt from metric registration',()=>{
  assert.deepEqual(renderedCardContract({title:'Admin',seeded:false},dashboard,contracts),{kind:'role_access_label'});
  for(const [card,scope] of [[{title:'Super Admin',seeded:false},dashboard],[{title:'Admin',seeded:true},dashboard],[{title:'Admin',seeded:false},{role:'Admin',view:'quality'}]])
    assert.throws(()=>renderedCardContract(card,scope,contracts));
});

test('Own-endpoint cards are explicit unseeded dashboard utilities',()=>{
  for(const [title,endpoint] of [['API & database','/api/health'],['Requirements Intelligence sessions','/api/ri/sessions']]){
    assert.deepEqual(renderedCardContract({title,seeded:false},dashboard,contracts),{kind:'separate_live_endpoint',endpoint});
    assert.throws(()=>renderedCardContract({title,seeded:true},dashboard,contracts));
    assert.throws(()=>renderedCardContract({title,seeded:false},{role:'Admin',view:'insights'},contracts));
  }
});

test('Missing, empty and malformed backend declarations fail closed',()=>{
  assert.throws(()=>parseCardContracts(''),/Missing backend/);
  assert.throws(()=>parseCardContracts(source.replace('CARD_METRIC_RULES:','RENAMED_RULES:')),/Missing backend/);
  assert.throws(()=>parseCardContracts(source.slice(0,source.indexOf('CARD_METRIC_RULES:')+70)),/Malformed backend/);
  assert.throws(()=>parseCardContracts(source.replace('CARD_DATA_REQUIREMENTS: dict[str, str] = {','CARD_DATA_REQUIREMENTS: dict[str, str] = {\n}\nIGNORED = {')),/No explicit/);
});
