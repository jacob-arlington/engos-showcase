// Component state regression harness; real browser lifecycle is verified separately.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
import ts from 'typescript';
import {test} from 'node:test';
import {create} from 'zustand';
const source = ts.transpileModule(readFileSync(new URL('./RIChatPanel.tsx',import.meta.url),'utf8'),
  {compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText;
const scopeModule={exports:{}};
vm.runInNewContext(ts.transpileModule(readFileSync(new URL('../../store/index.ts',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,
  {exports:scopeModule.exports,module:scopeModule,document:{cookie:''},require(name){return name==='zustand'?{create}:{ROLE_ALLOWED_VIEWS:{}};}});
const riSessionScopeKey=scopeModule.exports.riSessionScopeKey;
function harness({historyRole='Developer',historyCount=1,deferHistory=false,savedRole=historyRole}={}) {
  const slots=[],effects=[],calls=[],pending=[],historyPending=[];
  let cursor=0,dirty=true,tree;
  const state={activeView:'dashboard',baseView:'dashboard',currentProject:'Project A',currentWorkspaceId:'workspace',currentProjectId:'a',
    currentEnvironment:'Dev',riSessionId:null,userName:'test',userRole:'Developer',chatRole:'Developer',chatOverride:null};
  state.setChatRole=role=>{state.chatRole=role;dirty=true;};
  state.setChatOverride=value=>{state.chatOverride=value;dirty=true;};
  state.setRiSessionId=value=>{state.riSessionId=value;state.riSessionScope=value?riSessionScopeKey(state):null;dirty=true;};
  const hooks={
    useState(initial){const i=cursor++;slots[i]??={value:initial};return [slots[i].value,v=>{slots[i].value=typeof v==='function'?v(slots[i].value):v;dirty=true;}];},
    useRef(initial){const i=cursor++;slots[i]??={current:initial};return slots[i];},
    useEffect(fn,deps){const i=cursor++;const old=slots[i];if(!old||deps.some((v,j)=>!Object.is(v,old.deps[j]))){effects.push(()=>{old?.cleanup?.();slots[i]={deps,cleanup:fn()};});}},
  };
  const store=()=>state;store.getState=()=>state;
  function apiRequest(path,options){
    calls.push({path,body:options?.body?JSON.parse(options.body):null});
    if(path==='/chat/conversations')return Promise.resolve(Array.from({length:historyCount},(_,i)=>({id:i?`saved-${i}`:'old',title:i?`Saved ${i}`:'Old project card',chat_role:i?savedRole:historyRole})));
    if(path.startsWith('/chat/conversations?'))return Promise.resolve([{id:'older',title:'Ancient card',chat_role:'QA Engineer'}]);
    if(path.endsWith('/messages')&&!options){
      if(deferHistory)return new Promise((resolve,reject)=>historyPending.push({path,resolve,reject}));
      return Promise.resolve([{role:'assistant',content:'OLD PROJECT DATA 987'}]);
    }
    return new Promise((resolve,reject)=>pending.push({resolve,reject}));
  }
  const module={exports:{}};
  vm.runInNewContext(source,{exports:module.exports,module,document:{getElementById:()=>null},require(name){
    if(name==='react')return hooks;
    if(name==='react/jsx-runtime')return {jsx:(type,props)=>({type,props}),jsxs:(type,props)=>({type,props})};
    if(name.includes('/store'))return {useAppStore:store,riSessionScopeKey};
    if(name.includes('/api/client'))return {apiRequest};
    if(name.includes('/useScrollbar'))return {useScrollbar:()=>hooks.useRef(null)};
    if(name.includes('/data/views'))return {chatRoleForView:(_view,role)=>role};
    return {};
  }});
  function render(){let n=0;while(dirty||effects.length){assert.ok(n++<30,'Effect loop');dirty=false;cursor=0;tree=module.exports.RIChatPanel();effects.splice(0).forEach(fn=>fn());}}
  async function settle(){render();for(let i=0;i<6;i++)await Promise.resolve();render();}
  function nodes(node,result=[]){if(Array.isArray(node)){node.forEach(x=>nodes(x,result));return result;}if(!node||typeof node!=='object')return result;result.push(node);nodes(node.props?.children,result);return result;}
  function node(label){return nodes(tree).find(x=>x.props?.['aria-label']===label);}
  return {state,calls,pending,historyPending,settle,node,change(update){Object.assign(state,update);dirty=true;render();},
    text(){return JSON.stringify(tree);},
    savedNode(title){return nodes(tree).find(x=>x.props?.onClick&&x.props?.children?.includes?.(title));},
    async send(text){node('Message EngOS chat').props.onChange({target:{value:text}});render();node('Send message').props.onClick();await settle();},
    async openOld(){node('Chat history').props.onClick();render();nodes(tree).find(x=>x.props?.onClick&&x.props?.children?.includes?.('Old project card')).props.onClick();await settle();},
    async openSaved(title){if(!node('Search saved chats')){node('Chat history').props.onClick();render();}nodes(tree).find(x=>x.props?.onClick&&x.props?.children?.includes?.(title)).props.onClick();await settle();},
    selectRole(role){nodes(tree).find(x=>x.props?.onSelect).props.onSelect(role);render();},
    async search(text){node('Search saved chats').props.onChange({target:{value:text}});render();nodes(tree).find(x=>x.type==='form').props.onSubmit({preventDefault(){}});await settle();},
    async older(){node('Chat history').props.onClick();render();nodes(tree).find(x=>x.props?.children==='Load older chats').props.onClick();await settle();},
  };
}

test('history search and saved selection remain usable while a reply is pending',async()=>{
  const h=harness({historyCount:100});await h.settle();await h.openOld();await h.send('Pending source reply');
  assert.notEqual(h.node('Chat history').props.disabled,true);
  assert.notEqual(h.node('New chat').props.disabled,true);
  h.node('Chat history').props.onClick();await h.settle();
  assert.notEqual(h.node('Search saved chats').props.disabled,true);
  assert.notEqual(h.node('Search chat history').props.disabled,true);
  assert.notEqual(h.savedNode('Saved 1').props.disabled,true);
});

test('reopened legacy sprint replies retain their content and show the evidence warning',async()=>{
  const h=harness({deferHistory:true});await h.settle();await h.openOld();
  h.historyPending[0].resolve([{role:'assistant',content:'Old sprint answer',sprint_evidence_warning:true}]);await h.settle();
  assert.ok(h.text().includes('Old sprint answer'));
  assert.ok(h.text().includes('Earlier sprint answer: values may be incomplete or inaccurate'));
});
test('reopened legacy schedule replies retain their content and show the evidence warning',async()=>{
  const h=harness({deferHistory:true});await h.settle();await h.openOld();
  h.historyPending[0].resolve([{role:'assistant',content:'Old schedule answer',schedule_evidence_warning:true}]);await h.settle();
  assert.ok(h.text().includes('Old schedule answer'));
  assert.ok(h.text().includes('Earlier schedule answer: completion percentages and dependencies may have been inferred'));
});
test('reopened rounded delivery replies retain their content and show the evidence warning',async()=>{
  const h=harness({deferHistory:true});await h.settle();await h.openOld();
  h.historyPending[0].resolve([{role:'assistant',content:'Old delivery answer',delivery_evidence_warning:true}]);await h.settle();
  assert.ok(h.text().includes('Old delivery answer'));
  assert.ok(h.text().includes('Earlier delivery answer: cycle time may have been rounded to zero'));
});

test('internal sprint count serialization is not displayed in the card context',async()=>{
  const h=harness();await h.settle();
  h.change({chatOverride:{messages:[{text:'Selected card: AI Suggestions\nSprint status counts: {"total":3}\nImported snapshot'}]}});
  assert.ok(h.text().includes('Imported snapshot'));
  assert.ok(!h.text().includes('Sprint status counts:'));
});

test('reselecting the same saved chat while replying preserves the active request',async()=>{
  const h=harness();await h.settle();await h.openOld();await h.send('Same chat pending question');
  await h.openSaved('Old project card');
  assert.equal(h.node('Message EngOS chat').props.disabled,true);
  h.pending[0].resolve({conversation:{id:'old',chat_role:'Developer',title:'Old project card'},assistant_message:{role:'assistant',content:'SAME CHAT ANSWER'}});await h.settle();
  assert.ok(h.text().includes('SAME CHAT ANSWER'));assert.equal(h.node('Message EngOS chat').props.disabled,false);
});

for(const role of ['Developer','BA / PO','QA Engineer','QA Lead','SDET','Release Manager','DevSecOps','Eng Manager','Stakeholder','Admin','Super Admin']) {
  test(`late saved reply cannot overwrite selected ${role} chat or finish its newer request`,async()=>{
    const h=harness({historyCount:2,savedRole:role});await h.settle();await h.openOld();await h.send('SOURCE CARD QUESTION');
    await h.openSaved('Saved 1');assert.equal(h.state.chatRole,role);
    await h.send('TARGET CARD QUESTION');assert.equal(h.calls.at(-1).body.conversation_id,'saved-1');
    h.pending[0].resolve({conversation:{id:'old',chat_role:'Developer',title:'Old project card'},assistant_message:{role:'assistant',content:'LATE SOURCE VALUE 987'}});await h.settle();
    assert.ok(!h.text().includes('LATE SOURCE VALUE'));assert.ok(!h.text().includes('SOURCE CARD QUESTION'));
    assert.equal(h.state.chatRole,role);assert.equal(h.node('Message EngOS chat').props.disabled,true);
    h.pending[1].resolve({conversation:{id:'saved-1',chat_role:role,title:'Saved 1'},assistant_message:{role:'assistant',content:'TARGET CARD ANSWER N/A'}});await h.settle();
    assert.ok(h.text().includes('TARGET CARD ANSWER N/A'));assert.equal(h.node('Message EngOS chat').props.disabled,false);
  });
}

test('late reply failure never restores its draft or error in the next saved chat',async()=>{
  const h=harness({historyCount:2});await h.settle();await h.openOld();await h.send('SOURCE FAILED QUESTION');await h.openSaved('Saved 1');
  await h.send('TARGET PENDING QUESTION');h.pending[0].reject(new Error('OLD CHAT FAILURE'));await h.settle();
  assert.ok(!h.text().includes('OLD CHAT FAILURE'));assert.ok(!h.text().includes('SOURCE FAILED QUESTION'));
  assert.equal(h.node('Message EngOS chat').props.disabled,true);
});

test('saved reply A -> B -> A cannot append the obsolete A reply to a fresh reopening',async()=>{
  const h=harness({historyCount:2});await h.settle();await h.openOld();await h.send('OBSOLETE A QUESTION');
  await h.openSaved('Saved 1');await h.openSaved('Old project card');await h.send('CURRENT A QUESTION');
  h.pending[0].resolve({conversation:{id:'old',chat_role:'Developer',title:'Old project card'},assistant_message:{role:'assistant',content:'OBSOLETE A ANSWER'}});await h.settle();
  assert.ok(!h.text().includes('OBSOLETE A ANSWER'));assert.equal(h.node('Message EngOS chat').props.disabled,true);
});

test('switching saved chats hides the old transcript until the selected history arrives',async()=>{
  const h=harness({historyCount:3,deferHistory:true});await h.settle();await h.openOld();
  h.historyPending[0].resolve([{role:'assistant',content:'PROJECT A VELOCITY 987'}]);await h.settle();
  await h.openSaved('Saved 1');
  assert.ok(!h.text().includes('PROJECT A VELOCITY 987'));
  assert.equal(h.node('Message EngOS chat').props.disabled,true);
  h.historyPending[1].resolve([{role:'assistant',content:'PROJECT B CAPACITY N/A'}]);await h.settle();
  assert.ok(h.text().includes('PROJECT B CAPACITY N/A'));assert.equal(h.node('Message EngOS chat').props.disabled,false);
  await h.openSaved('Saved 1');assert.ok(h.text().includes('PROJECT B CAPACITY N/A'));
  assert.equal(h.historyPending.length,2);assert.equal(h.node('Message EngOS chat').props.disabled,false);
});

test('rapid saved history A -> B -> A ignores late success and error from old loads',async()=>{
  const h=harness({historyCount:3,deferHistory:true});await h.settle();await h.openOld();
  await h.openSaved('Saved 1');await h.openSaved('Old project card');
  h.historyPending[0].resolve([{role:'assistant',content:'STALE FIRST A'}]);
  h.historyPending[1].reject(new Error('STALE B FAILURE'));await h.settle();
  assert.ok(!h.text().includes('STALE'));assert.equal(h.node('Message EngOS chat').props.disabled,true);
  h.historyPending[2].resolve([{role:'assistant',content:'LATEST A ONLY'}]);await h.settle();
  assert.ok(h.text().includes('LATEST A ONLY'));assert.equal(h.node('Message EngOS chat').props.disabled,false);
  await h.send('Follow-up');assert.equal(h.calls.at(-1).body.conversation_id,'old');
});
test('mount lists history without silently opening an old card conversation',async()=>{
  const h=harness();await h.settle();assert.ok(!h.text().includes('OLD PROJECT DATA'));assert.equal(h.calls.length,1);
});
test('search and older pages do not replace the active card conversation',async()=>{
  const h=harness({historyCount:100});await h.settle();await h.openOld();await h.older();
  assert.ok(h.calls.some(x=>x.path==='/chat/conversations?offset=100&search='));
  assert.ok(h.text().includes('OLD PROJECT DATA'));assert.equal(h.state.chatRole,'Developer');
  await h.search('Ancient');assert.ok(h.calls.some(x=>x.path==='/chat/conversations?offset=0&search=Ancient'));
  assert.ok(h.text().includes('Ancient card'));assert.equal(h.state.chatRole,'Developer');
  await h.send('Same conversation follow-up');assert.equal(h.calls.at(-1).body.conversation_id,'old');
});
test('project switch clears reopened history, drafts and RI selection',async()=>{
  const h=harness();await h.settle();await h.openOld();assert.ok(h.text().includes('OLD PROJECT DATA'));
  h.change({currentProject:'Project B',currentProjectId:'b',riSessionId:'old-ri'});await h.settle();assert.ok(!h.text().includes('OLD PROJECT DATA'));assert.equal(h.state.riSessionId,null);
  await h.send('New project question');assert.equal(h.calls.at(-1).body.conversation_id,null);assert.equal(h.calls.at(-1).body.card_context,null);assert.equal(h.calls.at(-1).body.project_name,'Project B');
});
for(const role of ['Developer','BA / PO','QA Engineer','QA Lead','SDET','Release Manager','DevSecOps','Eng Manager','Stakeholder','Admin','Super Admin']) {
  test(`chat persona ${role} never auto-resumes another persona's card`,async()=>{
    const h=harness();await h.settle();await h.openOld();if(role==='Developer')h.change({chatRole:'QA Engineer'});h.selectRole(role);await h.settle();assert.ok(!h.text().includes('OLD PROJECT DATA'));
    await h.send('Which card is selected?');assert.equal(h.calls.at(-1).body.conversation_id,null);assert.equal(h.calls.at(-1).body.card_context,null);
  });
}
test('late reply after A -> B -> A cannot restore an old card or clear a new request',async()=>{
  const h=harness();await h.settle();await h.send('Old request');
  h.change({currentProjectId:'b',currentProject:'Project B'});await h.settle();h.change({currentProjectId:'a',currentProject:'Project A'});await h.settle();
  await h.send('New request');
  h.pending[0].resolve({conversation:{id:'late',chat_role:'Developer',title:'Old'},assistant_message:{role:'assistant',content:'LEAKED OLD REPLY'}});await h.settle();
  assert.ok(!h.text().includes('LEAKED OLD REPLY'));assert.equal(h.node('Message EngOS chat').props.disabled,true);
  h.pending[1].resolve({conversation:{id:'new',chat_role:'Developer',title:'New'},assistant_message:{role:'assistant',content:'NEW REPLY'}});await h.settle();
  assert.ok(h.text().includes('NEW REPLY'));assert.equal(h.node('Message EngOS chat').props.disabled,false);
});
test('explicit new-project RI selection survives chat context cleanup',async()=>{
  const h=harness();await h.settle();
  const next={...h.state,currentProject:'Project B',currentProjectId:'b',riSessionId:'chosen-older-ri'};
  const key=JSON.stringify([next.userName,next.userRole,next.authSubject,next.authMode,next.isAuthenticated,next.currentWorkspaceId,next.currentProjectId,next.currentProject,next.currentEnvironment]);
  h.change({currentProject:next.currentProject,currentProjectId:next.currentProjectId,riSessionId:next.riSessionId,riSessionScope:key});await h.settle();
  assert.equal(h.state.riSessionId,'chosen-older-ri');
});

test('sign-out and sign-in clear card overrides and selected RI sessions',()=>{
  const module={exports:{}};
  const storeSource=ts.transpileModule(readFileSync(new URL('../../store/index.ts',import.meta.url),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText;
  vm.runInNewContext(storeSource,{exports:module.exports,module,document:{cookie:''},require(name){return name==='zustand'?{create}:{ROLE_ALLOWED_VIEWS:{}};}});
  const store=module.exports.useAppStore;
  store.setState({chatOverride:{messages:[{text:'old card data'}]},riSessionId:'old'});
  store.getState().logout();assert.equal(store.getState().chatOverride,null);assert.equal(store.getState().riSessionId,null);
  store.setState({chatOverride:{messages:[{text:'another old card'}]},riSessionId:'old'});
  store.getState().login('another user','Admin');assert.equal(store.getState().chatOverride,null);assert.equal(store.getState().riSessionId,null);
});
test('environment and authenticated persona switches clear the selected card',async()=>{
  for(const update of [{currentEnvironment:'UAT'},{userRole:'Admin'},{userName:'another-user'}]) {
    const h=harness();await h.settle();h.change({chatOverride:{messages:[{text:'Selected card: OLD SECRET 987'}]}});await h.settle();
    h.state.setRiSessionId('old-context-session');await h.settle();
    h.change(update);await h.settle();assert.equal(h.state.chatOverride,null);assert.ok(!h.text().includes('OLD SECRET 987'));
    assert.equal(h.state.riSessionId,null);
  }
});
for(const role of ['Developer','BA / PO','QA Engineer','QA Lead','SDET','Release Manager','DevSecOps','Eng Manager','Stakeholder','Admin','Super Admin']) {
  test(`explicit history restores saved persona ${role} without attaching the current card`,async()=>{
    const h=harness({historyRole:role});await h.settle();
    h.change({currentProject:'Project B',currentProjectId:'b'});await h.settle();
    h.change({chatOverride:{messages:[{text:'Selected card: CURRENT PROJECT CARD'}]}});await h.settle();
    await h.openOld();assert.equal(h.state.chatRole,role);assert.equal(h.state.chatOverride,null);
    assert.ok(h.text().includes('OLD PROJECT DATA'));assert.ok(!h.text().includes('CURRENT PROJECT CARD'));
    await h.send('Reopened follow-up');const body=h.calls.at(-1).body;
    assert.equal(body.conversation_id,'old');assert.equal(body.chat_role,role);assert.equal(body.card_context,null);
  });
}
