import assert from 'node:assert/strict';
import { after, before, test as registerTest } from 'node:test';
import { boundedTest } from './browser-test-timeout.mjs';
const test = boundedTest(registerTest);
const { chromium } = await import(process.env.ENGOS_PLAYWRIGHT_MODULE
  ? pathToFileURL(process.env.ENGOS_PLAYWRIGHT_MODULE).href : 'playwright');

test('Developer CI Gate distinguishes scoped default-branch evidence from selected commit gates', async () => {
  const context = await browser.newContext(); context.setDefaultTimeout(8000);
  const page = await context.newPage(); let requests = 0, foreign = false;
  await context.route('**/*', async route => {
    const request = route.request(), url = new URL(request.url());
    if (url.origin !== origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    if (url.pathname === '/api/onboarding/workspaces') return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Developer',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if (url.pathname === '/api/cards/live') {
      requests++; const body = request.postDataJSON(), missing = body.project_id === 'refresh-b';
      const card = row => ({...row,card_instance_id:row.id,metric:{value:'N/A',label:'checks'},description:missing?'No current GitHub branch snapshot.':'No selected-commit CI gate evaluation.',details:row.title === 'Branch & Version Health' && (!missing || foreign)?[{label:'Current required-check outcomes (default branch tips)',value:foreign?'foreign snapshot':'1 passed, 1 pending'},{label:'repo / test',value:'passed · abcdef123456'},{label:'repo / scan',value:'pending · abcdef123456'}]:[],provenance:{project_id:foreign && row.title === 'Branch & Version Health'?'refresh-a':body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>card({title}))]}}).catch(()=>{});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=Developer&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const card = page.locator('article.card').filter({has:page.locator('.card-title').getByText('CI Gate Status',{exact:true})});
    await card.getByText('1 passed, 1 pending',{exact:true}).waitFor();
    assert.match(await card.innerText(),/Selected pull request head\s+N\/A/);
    assert.match(await card.innerText(),/neither establishes a pull-request gate/);
    assert.equal(await card.getByRole('button',{name:'Fix Security Issues'}).count(),0);
    await card.getByRole('button',{name:'Review default-branch checks'}).click();
    const dialog = page.getByRole('dialog');
    await dialog.getByText('passed · abcdef123456',{exact:true}).waitFor();
    await dialog.getByText('pending · abcdef123456',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'detached'});
    await card.getByText('No current GitHub branch snapshot.',{exact:true}).last().waitFor();
    assert.doesNotMatch(await card.innerText(),/1 passed, 1 pending|abcdef123456/);
    const previous = requests; foreign = true;
    await card.getByRole('button',{name:'Refresh evidence'}).dispatchEvent('click');
    await card.getByText('N/A · default-branch check evidence is unavailable.',{exact:true}).waitFor();
    assert.ok(requests > previous);
    assert.doesNotMatch(await card.innerText(),/foreign snapshot|abcdef123456/);
  } finally { await context.close(); }
});

test('Developer Pre-PR checklist opens real scoped review inventory without claiming a policy verdict', async () => {
  const context=await browser.newContext(); context.setDefaultTimeout(8000);
  const page=await context.newPage(); let foreign=false;
  await context.route('**/*',async route=>{
    const request=route.request(), url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Developer',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(), missing=body.project_id==='refresh-b';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:row.title==='Code Review Queue' && (!missing || foreign)?'1':'N/A',label:'open reviews'},description:row.title==='Code Review Queue'?'Imported open review inventory.':'No selected PR evaluation.',details:[],provenance:{project_id:foreign && row.title==='Code Review Queue'?'refresh-a':body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>card({title}))]}}).catch(()=>{});
    }
    if(url.pathname==='/api/cards/review-queue')return route.fulfill({json:{available:true,project_id:'refresh-a',workspace_id:'catalog-workspace',offset:0,limit:20,total:1,revision:'a'.repeat(64),items:[{label:'PR #17 - fixture',value:'Open review',url:'https://github.com/fixture/repo/pull/17'}]}});
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try{
    await page.goto(`${origin}/?view=catalog-audit&role=Developer&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Pre-PR Checklist',{exact:true})});
    await card.getByText('Related project review queue',{exact:true}).waitFor();
    await page.waitForFunction(()=>[...document.querySelectorAll('article.card')].some(el=>el.innerText.includes('Related project review queue') && /queue\s+1/.test(el.innerText)));
    assert.match(await card.innerText(),/does not evaluate a selected pull request/);
    assert.equal(await card.getByRole('button',{name:'Fix Blockers'}).count(),0);
    await card.getByRole('button',{name:'Review project pull requests'}).click();
    const dialog=page.getByRole('dialog',{name:'Code Review Queue'});
    await dialog.getByRole('link',{name:'PR #17 - fixture'}).waitFor();
    foreign=true;
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'detached'});
    await page.waitForFunction(()=>[...document.querySelectorAll('article.card')].some(el=>el.innerText.includes('Related project review queue') && /queue\s+N\/A/.test(el.innerText)));
    assert.doesNotMatch(await card.innerText(),/PR #17|queue\s+1/);
  }finally{await context.close();}
});

test('Developer pull request checks follow the selected GitHub head and reject late cross-project results', async () => {
  const context=await browser.newContext(); context.setDefaultTimeout(8000);
  const page=await context.newPage(); let hold=false,release,started;
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Developer',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(), missing=body.project_id==='refresh-b';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:row.title==='Code Review Queue'&&!missing?'1':'N/A',label:'open reviews'},description:'Current review inventory.',details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>card({title}))]}}).catch(()=>{});
    }
    if(url.pathname==='/api/cards/review-queue')return route.fulfill({json:{available:true,project_id:'refresh-a',workspace_id:'catalog-workspace',offset:0,limit:20,total:1,revision:'a'.repeat(64),items:[{label:'PR #17 - fixture',value:'Open review',url:'https://github.com/fixture/repo/pull/17',provider:'github',source_record_id:'record-a'}]}});
    if(url.pathname==='/api/cards/github-pull-request-ci'){
      if(hold){started?.();await new Promise(resolve=>{release=resolve;});}
      return route.fulfill({json:{provider:'github',project_id:'refresh-a',source_record_id:'record-a',repository:'fixture/repo',number:17,head_sha:'a'.repeat(40),observed_at:'2026-11-15T00:00:00Z',checks:[{name:'Tests',status:'completed',conclusion:'success'}],check_reason:null,statuses:[],status_reason:'Commit-status inventory unavailable.'}}).catch(()=>{});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try{
    await page.goto(`${origin}/?view=catalog-audit&role=Developer&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Pre-PR Checklist',{exact:true})});
    const gate=page.locator('article.card').filter({has:page.locator('.card-title').getByText('CI Gate Status',{exact:true})});
    await gate.getByRole('button',{name:'Review pull request checks'}).click();
    const dialog=page.getByRole('dialog',{name:'Code Review Queue'});
    await dialog.getByRole('button',{name:'Review CI checks for PR #17 - fixture'}).click();
    await dialog.getByText('Tests: completed · success',{exact:true}).waitFor();
    await dialog.getByText('Commit-status inventory unavailable.',{exact:true}).waitFor();
    assert.match(await dialog.innerText(),/do not establish required policy, mergeability/);
    await dialog.getByRole('button',{name:'Close'}).click();
    assert.match(await gate.innerText(),/fixture\/repo PR #17 · a{12}/);
    assert.match(await gate.innerText(),/Check runs observed\s+1/);
    assert.match(await gate.innerText(),/Commit statuses observed\s+N\/A/);
    await gate.getByRole('button',{name:'Ask RI'}).dispatchEvent('click');
    const selectedContext=page.getByLabel('Selected card context');
    await selectedContext.waitFor();
    assert.match(await selectedContext.innerText(),/Selected pull request evidence/);
    assert.match(await selectedContext.innerText(),/"name":"Tests","status":"completed","conclusion":"success"/);
    assert.match(await selectedContext.innerText(),/"statuses_total":null/);
    await card.getByRole('button',{name:'Review project pull requests'}).click();
    hold=true; const pending=new Promise(resolve=>{started=resolve;});
    await dialog.getByRole('button',{name:'Review CI checks for PR #17 - fixture'}).click();
    await pending;
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'detached'}); release?.();
    assert.equal(await page.getByText('Tests: completed · success',{exact:true}).count(),0);
    assert.doesNotMatch(await gate.innerText(),/fixture\/repo PR #17/);
    assert.equal(await page.getByLabel('Selected card context').count(),0);
  }finally{release?.();await context.close();}
});

test('Developer Azure PR policy evidence distinguishes policies, missing access, and project scope', async () => {
  const context=await browser.newContext(); context.setDefaultTimeout(8000);
  const page=await context.newPage(); let mode='policy';
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Developer',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(), missing=body.project_id==='refresh-b';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:row.title==='Code Review Queue'&&!missing?'1':'N/A',label:'open reviews'},description:'Current review inventory.',details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>card({title}))]}}).catch(()=>{});
    }
    if(url.pathname==='/api/cards/review-queue')return route.fulfill({json:{available:true,project_id:'refresh-a',workspace_id:'catalog-workspace',offset:0,limit:20,total:1,revision:'a'.repeat(64),items:[{label:'ADO PR #17 - fixture',value:'Open review',url:'https://dev.azure.com/example/project/_git/repo/pullrequest/17',provider:'azure_devops',source_record_id:'record-a'}]}});
    if(url.pathname==='/api/cards/azure-pull-request-evidence')return route.fulfill({json:{provider:'azure_devops',project_id:'refresh-a',source_record_id:'record-a',repository:'Fixture repo',number:17,head_sha:'b'.repeat(40),observed_at:'2026-11-15T00:00:00Z',policies:mode==='policy'?[{name:'Build validation',status:'rejected',blocking:true}]:[],policy_reason:mode==='missing'?'Policy evaluations unavailable.':null,statuses:[],status_reason:null}}).catch(()=>{});
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try{
    await page.goto(`${origin}/?view=catalog-audit&role=Developer&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const gate=page.locator('article.card').filter({has:page.locator('.card-title').getByText('CI Gate Status',{exact:true})});
    const checklist=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Pre-PR Checklist',{exact:true})});
    await gate.getByRole('button',{name:'Review pull request checks'}).click();
    const dialog=page.getByRole('dialog',{name:'Code Review Queue'});
    const button=dialog.getByRole('button',{name:'Review policy evidence for ADO PR #17 - fixture'});
    await button.click();
    await dialog.getByText('Build validation: rejected · blocking',{exact:true}).waitFor();
    assert.match(await dialog.innerText(),/last merge source may lag/);
    await dialog.getByRole('button',{name:'Close'}).click();
    assert.match(await gate.innerText(),/Policy evaluations observed\s+1/);
    assert.match(await checklist.innerText(),/Selected Azure PR policies\s+1 reported/);
    assert.match(await checklist.innerText(),/Build validation\s+rejected · blocking/);
    await checklist.getByRole('button',{name:'Ask RI'}).dispatchEvent('click');
    const selectedContext=page.getByLabel('Selected card context'); await selectedContext.waitFor();
    assert.match(await selectedContext.innerText(),/"name":"Build validation","status":"rejected","blocking":true/);
    assert.match(await selectedContext.innerText(),/last merge source, which may lag/);
    await gate.getByRole('button',{name:'Review pull request checks'}).click();
    mode='missing'; await button.click();
    await dialog.getByText('Policy evaluations unavailable.',{exact:true}).waitFor();
    await dialog.getByRole('button',{name:'Close'}).click();
    assert.match(await gate.innerText(),/Policy evaluations observed\s+N\/A/);
    assert.match(await checklist.innerText(),/Selected Azure PR policies\s+N\/A/);
    assert.doesNotMatch(await checklist.innerText(),/Build validation/);
    assert.doesNotMatch(await gate.innerText(),/Policy evaluations observed\s+0/);
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    assert.doesNotMatch(await gate.innerText(),/Fixture repo PR #17/);
  }finally{await context.close();}
});

for (const role of ['BA / PO','QA Engineer','Eng Manager','Developer']) test(`${role} AI Suggestions refreshes scoped live evidence`, async () => {
  const context=await browser.newContext();context.setDefaultTimeout(8000);
  const page=await context.newPage();let refreshed=false,requests=0;
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role,projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      requests++;const body=request.postDataJSON(),missing=body.project_id==='refresh-b';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:missing?'N/A':'1',label:'suggestions'},description:missing?'No sprint evidence.':'Current sprint evidence.',status_line:'Fixture',details:row.title==='AI Suggestions'&&!missing?[{label:'Imported sprint',value:refreshed?'Refreshed source evidence':'Original source evidence'}]:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>card({title}))]}}).catch(()=>{});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try{
    await page.goto(`${origin}/?view=catalog-audit&role=${encodeURIComponent(role)}&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('AI Suggestions',{exact:true})}).last();
    await card.getByText('Original source evidence',{exact:true}).waitFor();
    const before=requests;refreshed=true;
    await card.getByRole('button',{name:'Refresh suggestions'}).dispatchEvent('click');
    await card.getByText('Refreshed source evidence',{exact:true}).waitFor();
    assert.ok(requests>before);
    assert.doesNotMatch(await page.locator('body').innerText(),/Refresh suggestions is preview-only/);
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await card.getByText('No sprint evidence.',{exact:true}).first().waitFor();
    assert.doesNotMatch(await card.innerText(),/Refreshed source evidence/);
  }finally{await context.close();}
});

for (const label of ['View sync status','Manage Integrations']) test(`Admin ${label} opens project settings and requires a selected project`, async () => {
  const context=await browser.newContext();context.setDefaultTimeout(8000);
  const page=await context.newPage();
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Admin',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON();const card=row=>({...row,card_instance_id:row.id,metric:{value:'1',label:'connected sources'},description:'Current integration status.',details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>card({title}))]}}).catch(()=>{});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try{
    await page.goto(`${origin}/?view=catalog-audit&role=Admin&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Integration Health',{exact:true})}).last();
    await card.getByText('Current integration status.',{exact:true}).first().waitFor();
    await card.getByRole('button',{name:label}).dispatchEvent('click');
    await page.waitForFunction(()=>JSON.parse(document.querySelector('[aria-label="Rendered catalog scope"]').textContent).view==='projectsettings');
    assert.doesNotMatch(await page.locator('body').innerText(),new RegExp(`${label} is preview-only`));
    await page.goto(`${origin}/?view=catalog-audit&role=Admin&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    await page.getByRole('button',{name:'Refresh fixture workspace'}).dispatchEvent('click');
    await page.waitForFunction(()=>JSON.parse(document.querySelector('[aria-label="Rendered catalog scope"]').textContent).projectId===null);
    const action=page.getByRole('button',{name:label});
    if(await action.count()) assert.equal(await action.first().isDisabled(),true);
  }finally{await context.close();}
});

for (const role of ['Developer','DevSecOps','Admin']) test(`${role} Pipeline Status opens its own scoped imported runs`, async () => {
  const context=await browser.newContext();context.setDefaultTimeout(8000);
  const page=await context.newPage();
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role,projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(),missing=body.project_id==='refresh-b';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:missing?'N/A':row.title==='Pipeline Status'?'3':'99',label:'pipeline runs'},description:missing?'Pipeline evidence unavailable.':row.title==='Pipeline Status'?'Selected pipeline status.':'Different pipeline evidence.',status_line:'Saved provider snapshot',details:row.title==='Pipeline Status'&&!missing?[{label:'Passing runs',value:'2'},{label:'Failed runs',value:'1'}]:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id,source:'selected_provider_runs'}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>card({title}))]}}).catch(()=>{});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try{
    await page.goto(`${origin}/?view=catalog-audit&role=${encodeURIComponent(role)}&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Pipeline Status',{exact:true})}).last();
    await card.getByText('Selected pipeline status.',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review pipeline runs'}).click();
    const dialog=page.getByRole('dialog',{name:'Pipeline status evidence'});
    await dialog.getByRole('heading',{name:'3 pipeline runs'}).waitFor();
    assert.match(await dialog.innerText(),/Passing runs\s+2/);
    assert.doesNotMatch(await dialog.innerText(),/99 pipeline runs|Different pipeline evidence/);
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'detached'});
    await card.getByText('Pipeline evidence unavailable.',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review pipeline runs'}).click();
    await dialog.getByText('Pipeline evidence unavailable.',{exact:true}).waitFor();
    assert.doesNotMatch(await dialog.innerText(),/3 pipeline runs|Passing runs\s+2/);
  }finally{await context.close();}
});

for (const [title,action,dialogTitle] of [['My PRs','View my pull requests','My pull requests'],['Review Requests','View review queue','Review Requests']]) test(`Developer ${title} opens the personal provider queue`, async () => {
  const context=await browser.newContext();context.setDefaultTimeout(8000);const page=await context.newPage();const requested=[];
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Developer',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(),missing=body.project_id==='refresh-b';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:missing?'N/A':row.title===title?'1':'9',label:'personal reviews'},description:missing?'No personal review inventory.':row.title===title?'Personal provider inventory.':'Different inventory.',status_line:'Saved provider snapshot',details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(item=>!(body.card_instances||[]).some(row=>row.title===item)).map(item=>card({title:item}))]}}).catch(()=>{});
    }
    if(url.pathname==='/api/cards/review-queue'){
      const body=request.postDataJSON();requested.push(body.title);
      return route.fulfill({json:{available:true,project_id:'refresh-a',workspace_id:'catalog-workspace',offset:0,limit:20,total:1,revision:'a'.repeat(64),items:[{label:`${body.title} fixture`,value:'Personal review',url:'https://github.com/fixture/repo/pull/17'}]}});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try{
    await page.goto(`${origin}/?view=catalog-audit&role=Developer&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText(title,{exact:true})}).last();
    await card.getByText('Personal provider inventory.',{exact:true}).waitFor();
    await card.getByRole('button',{name:action}).click();
    const dialog=page.getByRole('dialog',{name:dialogTitle});
    await dialog.getByRole('link',{name:`${title} fixture`}).waitFor();
    assert.ok(requested.includes(title));assert.match(await dialog.innerText(),/1 personal reviews/);
    assert.doesNotMatch(await dialog.innerText(),/9 personal reviews/);
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'detached'});
    await card.getByText('No personal review inventory.',{exact:true}).waitFor();
    await card.getByRole('button',{name:action}).click();
    await dialog.getByText('No personal review inventory.',{exact:true}).waitFor();
    assert.doesNotMatch(await dialog.innerText(),new RegExp(`${title} fixture`));
  }finally{await context.close();}
});

test('Developer Upcoming reviews the selected upcoming evidence and clears it on project switch', async () => {
  const context=await browser.newContext();context.setDefaultTimeout(8000);const page=await context.newPage();
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Developer',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live') {
      const body=request.postDataJSON(),missing=body.project_id==='refresh-b';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:missing?'N/A':row.title==='Upcoming'?'10':'99',label:'upcoming items'},description:missing?'No current schedule.':row.title==='Upcoming'?'Upcoming provider evidence.':'Different schedule.',details:missing?[]:row.title==='Upcoming'?[{label:'Window (UTC)',value:'Next 30 days'},{label:'Work item · TEST-1',value:'2026-11-18 · Real test item · jira'}]:[{label:'Different timeline',value:'Must not appear'}],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(item=>!(body.card_instances||[]).some(row=>row.title===item)).map(item=>card({title:item}))]}}).catch(()=>{});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=Developer&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Upcoming',{exact:true})}).last();
    await card.getByText('Upcoming provider evidence.',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review upcoming items'}).click();
    const dialog=page.getByRole('dialog',{name:'Upcoming items'});
    await dialog.getByRole('heading',{name:'10 upcoming items'}).waitFor();
    await dialog.getByText('2026-11-18 · Real test item · jira').waitFor();
    await dialog.getByText('Showing up to eight items from the complete count.').waitFor();
    assert.doesNotMatch(await dialog.innerText(),/Different timeline|99 upcoming items/);
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'detached'});
    await card.getByText('No current schedule.',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review upcoming items'}).click();
    await dialog.getByText('No current schedule.',{exact:true}).waitFor();
    assert.doesNotMatch(await dialog.innerText(),/Real test item/);
  } finally {await context.close();}
});

test('Personal GitHub sign-in returns to the scoped review dialog and refreshes real card state', async () => {
  const context=await browser.newContext(); context.setDefaultTimeout(8000); const page=await context.newPage();
  const state={verified:false,returnHash:'',starts:0,closePopup:false,cancellations:0};
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin==='https://github.com' && url.pathname==='/login/oauth/authorize') {
      if(state.closePopup)return route.fulfill({status:200,contentType:'text/html',body:'<p>GitHub sign-in fixture</p>'});
      state.verified=true;
      const separator=state.returnHash.includes('?')?'&':'?';
      const callbackPage=state.returnHash.includes('integration_oauth_nonce=') ? '/integration-oauth-complete.html' : '/?view=catalog-audit&role=Developer&section=dashboard&project-name=Browser+fixture';
      return route.fulfill({status:302,headers:{location:`${origin}${callbackPage}${state.returnHash}${separator}integration_oauth_provider=github_user_identity&integration_oauth_status=connected&integration_oauth_project_id=refresh-a&integration_oauth_connection_id=connection-1`}});
    }
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Developer',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/projects/refresh-a/github-user-identities')return route.fulfill({json:{configured:true,connections:[{id:'connection-1',name:'Test GitHub',verified:state.verified,verified_at:null}]}});
    if(url.pathname==='/api/integrations/connection-1/github-user-oauth/start') {
      state.starts++;state.returnHash=req.postDataJSON().return_hash;
      return route.fulfill({json:{authorization_url:'https://github.com/login/oauth/authorize?state=validteststate1234567890'}});
    }
    if(url.pathname==='/api/projects/refresh-a/integrations/oauth/cancel') { state.cancellations++;return route.fulfill({json:{status:'cancelled'}}); }
    if(url.pathname==='/api/cards/live') {
      const body=req.postDataJSON();
      const card=row=>({...row,card_instance_id:row.id,metric:{value:state.verified?'1':'N/A',label:'personal reviews'},description:state.verified?'Current personal review.':'Personal identity is not verified.',details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id,reason:state.verified?null:'Personal identity is not verified.'}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(item=>!(body.card_instances||[]).some(row=>row.title===item)).map(item=>card({title:item}))]}}).catch(()=>{});
    }
    if(url.pathname==='/api/cards/review-queue')return route.fulfill({json:{available:true,project_id:'refresh-a',workspace_id:'catalog-workspace',offset:0,limit:20,total:1,revision:'a'.repeat(64),items:[{label:'Personal PR',value:'Current review',url:'https://github.com/example/repo/pull/1'}]}});
    return route.fulfill({status:503,json:{detail:'Unavailable fixture endpoint'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=Developer&section=dashboard&project-name=Browser+fixture#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Review Requests',{exact:true})}).last();
    await card.getByText('Personal identity is not verified.',{exact:true}).first().waitFor();
    await card.getByRole('button',{name:'View review queue'}).click();
    const dialog=page.getByRole('dialog',{name:'Review Requests'});
    await dialog.getByText('Test GitHub · Account not verified').waitFor();
    await dialog.getByRole('button',{name:'Sign in to GitHub'}).click();
    await dialog.getByText('Test GitHub · Account verified').waitFor();
    await dialog.getByRole('link',{name:'Personal PR'}).waitFor();
    assert.equal(state.starts,1);
    assert.match(state.returnHash,/integration_oauth_nonce=/);
    state.closePopup=true;
    const opened=context.waitForEvent('page');
    await dialog.getByRole('button',{name:'Switch GitHub account'}).click();
    const popup=await opened;
    await popup.getByText('GitHub sign-in fixture').waitFor();
    await popup.close();
    await dialog.getByText('GitHub sign-in closed before confirmation. Try again.').waitFor();
    assert.equal(state.cancellations,1);
    state.closePopup=false;
    await page.evaluate(() => { window.open = () => null; });
    await dialog.getByRole('button',{name:'Switch GitHub account'}).click();
    await page.waitForURL(/integration_oauth_status=connected/);
    assert.equal(state.starts,3);
    assert.doesNotMatch(state.returnHash,/integration_oauth_nonce=/);
    await card.getByText('Current personal review.',{exact:true}).first().waitFor();
  } finally {await context.close();}
});

test('Sprint QA controls keep evidence scoped and never claim an unevaluated gate passed', async () => {
  const context = await browser.newContext(); context.setDefaultTimeout(8000);
  const page = await context.newPage();
  const fingerprint = 'a'.repeat(64), evidenceFingerprint = 'b'.repeat(64);
  const sprint = {id:'sprint-a', provider:'jira', name:'Sprint A', observed_at:'2026-11-14T00:00:00Z', fingerprint};
  const state = {policy:null, links:[], itemLinks:[], declared:false, securityReviewed:false, securityComplete:false, complianceKeys:[], acceptanceDecision:null, calls:[], canManage:true, conflict:false, holdWrite:false, releaseWrite:null, writeStarted:null, holdEvidenceRead:false, evidenceStarted:null, releaseEvidence:null};
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    if (url.pathname === '/api/onboarding/workspaces') return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'QA Engineer',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if (url.pathname === '/api/cards/live') {
      const body = req.postDataJSON();
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(row=>({...row,metric:{value:'N/A',label:'sprint QA gate'},description:'No sprint evaluation',details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}}).catch(()=>{});
    }
    const match = url.pathname.match(/^\/api\/projects\/([^/]+)\/sprint-qa-policies(?:\/([^/]+)(?:\/(evidence|items|test-set|security-set|compliance-set|acceptance)(?:\/([^/]+))?)?)?$/);
    if (!match) return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
    const [,, target, category, link] = match, project = match[1];
    const body = ['POST','PUT'].includes(req.method()) ? req.postDataJSON() : null;
    state.calls.push({method:req.method(),path:url.pathname,body});
    if (project !== 'refresh-a') return route.fulfill({json:{project_id:project,can_manage:false,sprints:[],policies:[],sprint_reason:'No current sprint',sprints_truncated:false,policies_truncated:false}});
    if (!target) return route.fulfill({json:{project_id:project,can_manage:state.canManage,sprints:[sprint],policies:state.policy?[state.policy]:[],sprint_reason:null,sprints_truncated:false,policies_truncated:false}});
    if (category === 'acceptance') {
      if (req.method() === 'PUT') { state.acceptanceDecision=body.decision; return route.fulfill({json:{decision:body.decision}}); }
      return route.fulfill({json:{project_id:project,sprint_record_id:target,policy_version:1,can_manage:state.canManage,available:!!state.itemLinks.length,
        reason:'Map every current sprint item first.',total:1,accepted:state.acceptanceDecision==='accepted'?1:0,pending:state.acceptanceDecision?0:1,
        offset:0,truncated:false,criteria:state.itemLinks.length?[{id:'criterion-a',requirement_title:'Saved requirement',text:'Fixture acceptance criterion',wording_approved:true,fingerprint:evidenceFingerprint,decision:state.acceptanceDecision,stale:false}]:[]}});
    }
    if (category === 'test-set') {
      if (req.method() === 'PUT') { state.declared = true; return route.fulfill({json:{declared:true}}); }
      if (req.method() === 'DELETE') { state.declared = false; return route.fulfill({json:{deleted:true}}); }
    }
    if (category === 'security-set') {
      if (req.method() === 'PUT') { state.securityReviewed = true; state.securityComplete=body.complete_scope; return route.fulfill({json:{declared:true}}); }
      if (req.method() === 'DELETE') { state.securityReviewed = false; state.securityComplete=false; return route.fulfill({json:{deleted:true}}); }
    }
    if (category === 'compliance-set') {
      if (req.method() === 'PUT') { state.complianceKeys = body.control_keys; return route.fulfill({json:{declared:true}}); }
      if (req.method() === 'DELETE') { state.complianceKeys = []; return route.fulfill({json:{deleted:true}}); }
    }
    if (req.method() === 'PUT' && !category) {
      if (state.conflict) return route.fulfill({status:409,json:{detail:'The sprint QA policy changed; refresh before saving.'}});
      if (state.holdWrite) { state.writeStarted?.(); await new Promise(resolve => { state.releaseWrite=resolve; }); }
      state.policy={sprint_record_id:target,version:1,criteria:body.criteria}; return route.fulfill({json:state.policy}).catch(()=>{});
    }
    if (category === 'items') {
      if (req.method() === 'POST') {state.itemLinks.push({id:'item-link',item_id:body.item_id,item_current:true,requirement_id:body.requirement_id,requirement_title:'Saved requirement'});return route.fulfill({status:201,json:state.itemLinks[0]});}
      if (req.method() === 'DELETE') {state.itemLinks=state.itemLinks.filter(row=>row.id!==link);return route.fulfill({json:{deleted:true}});}
      const itemOffset=Number(url.searchParams.get('item_offset')||0), requirementOffset=Number(url.searchParams.get('requirement_offset')||0), linkOffset=Number(url.searchParams.get('link_offset')||0);
      return route.fulfill({json:{project_id:project,policy_version:1,sprint,sprint_reason:null,can_manage:state.canManage,
        items:itemOffset?[{id:'jira-124',key:'EGVT-2',title:'Second page'}]:[{id:'jira-123',key:'EGVT-1',title:'Sprint story'}],items_truncated:itemOffset===0,items_unrepresentable:0,item_offset:itemOffset,requirement_offset:requirementOffset,link_offset:linkOffset,
        requirements:[{id:'requirement-a',title:'Saved requirement',external_key:null,fingerprint:evidenceFingerprint}],requirements_truncated:false,
        links:state.itemLinks,links_truncated:false,mapping_summary:{available:true,items:1,mapped_items:state.itemLinks.length?1:0},
        criterion_review:state.itemLinks.length?{available:true,criteria:1,approved:1}:{available:false,reason:'Map every current sprint item first.'}}});
    }
    if (req.method() === 'POST') { const observation=body.evidence_kind==='uat'?{uat_observation:{available:true,status:'completed',participants:2,approved:1,rejected:1,pending:0}}:body.evidence_kind==='security_provider'?{security_observation:{available:true,state:'open',resource_name:'Fixture repo',updated_at:'2026-11-14T00:00:00Z'}}: {test_observation:body.evidence_kind==='test_provider'?{available:true,tests:3,passed:2,completed_at:'2026-11-14T00:00:00Z'}:{available:true,tests:3,passed:1,failed_or_error:1,skipped:1,execution_started_at:null}}; state.links.push({id:`link-${state.links.length+1}`,evidence_kind:body.evidence_kind,evidence_id:body.evidence_id,...observation}); return route.fulfill({status:201,json:state.links.at(-1)}); }
    if (req.method() === 'DELETE') { state.links=state.links.filter(row=>row.id!==link); return route.fulfill({json:{deleted:true}}); }
    if (req.method() === 'GET' && category === 'evidence' && state.holdEvidenceRead) { state.evidenceStarted?.(); await new Promise(resolve => {state.releaseEvidence=resolve;}); }
    return route.fulfill({json:{project_id:project,policy_version:1,sprint,can_manage:state.canManage,candidates:[{evidence_kind:'test_upload',evidence_id:'report-a',title:'test.xml',fingerprint:evidenceFingerprint},{evidence_kind:'test_provider',evidence_id:'run-a',title:'Provider run',fingerprint:evidenceFingerprint},{evidence_kind:'security_provider',evidence_id:'finding-a',title:'Fixture finding',fingerprint:evidenceFingerprint},{evidence_kind:'uat',evidence_id:'uat-a',title:'UAT session',fingerprint:evidenceFingerprint}],links:state.links,candidates_truncated:false,links_truncated:false,blocked_observation:{available:true,blocked_items:1,maximum:0,within_limit:false,observed_at:sprint.observed_at},compliance_set:{available:true,fingerprint,declared:!!state.complianceKeys.length,has_declaration:!!state.complianceKeys.length,selected_controls:state.complianceKeys.length,missing_controls:state.complianceKeys.length?1:null,ignored_artifacts:0,controls:[{key:'control-a',framework:'Fixture Framework',controlId:'F-1',title:'Scan evidence',evidenceSource:'sarif_report',supported:true,evidence_present:false,selected:state.complianceKeys.includes('control-a')},{key:'control-b',framework:'Fixture Framework',controlId:'F-2',title:'Provider evidence',evidenceSource:'github_code_scanning',supported:false,evidence_present:null,selected:false}]},security_set:{available:true,fingerprint,declared:state.securityReviewed,has_declaration:state.securityReviewed,complete_scope_available:true,complete_scope:state.securityComplete,open_findings:state.links.some(row=>row.evidence_kind==='security_provider')?1:0,linked_findings:state.links.some(row=>row.evidence_kind==='security_provider')?1:0,current_sources:2,unavailable_sources:0},uat_gate:state.links.some(row=>row.evidence_kind==='uat')?{available:true,status:'rejected',requirements:1,approved_requirements:0,rejected_signoffs:1,pending_sessions:1}:{available:false,reason:'Associate a requirement-bound UAT session.'},test_set:state.itemLinks.length&&state.links.some(row=>row.evidence_kind==='test_upload')?{available:true,fingerprint,declared:state.declared,has_declaration:state.declared,reports:1,tests:3,passed:1}:{available:false,declared:false,has_declaration:false,reason:'Map sprint items and associate test reports.'}}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=QA+Engineer&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    await page.getByRole('button',{name:'Configure sprint QA evidence'}).click();
    const dialog=page.getByRole('dialog',{name:'Sprint QA gate'});
    await dialog.getByText(/Checks can be met only with current reviewed evidence/).waitFor();
    await dialog.getByLabel('Current sprint').selectOption('sprint-a');
    await dialog.getByLabel('Maximum blocked items').fill('0');
    await dialog.getByLabel('Minimum test pass rate (%)').fill('90');
    await dialog.getByLabel('Minimum accepted criteria (%)').fill('100');
    await dialog.getByLabel('Maximum open security findings').fill('0');
    await dialog.getByRole('button',{name:'Save criteria'}).click();
    await dialog.getByText('No evidence associated with this sprint.').waitFor();
    await dialog.getByText(/Blocked items at last sync: 1 \/ maximum 0 \(above limit/).waitFor();
    await dialog.getByLabel('Maximum blocked items').fill('2');
    await dialog.getByRole('button',{name:'Next items'}).click();
    await dialog.getByRole('option',{name:/Second page/}).waitFor({state:'attached'});
    assert.equal(await dialog.getByLabel('Maximum blocked items').inputValue(),'2');
    await dialog.getByRole('button',{name:'Previous items'}).click();
    await dialog.getByRole('option',{name:/Sprint story/}).waitFor({state:'attached'});
    await dialog.getByLabel('Maximum blocked items').fill('0');
    await dialog.getByLabel('Sprint item').selectOption('jira-123');
    await dialog.getByLabel('Saved requirement').selectOption('requirement-a');
    await dialog.getByRole('button',{name:'Map requirement'}).click();
    await dialog.getByText(/EGVT-1 · Saved requirement/).waitFor();
    await dialog.getByText('1 of 1 sprint items have at least one mapped requirement.').waitFor();
    await dialog.getByText(/0 of 1 criteria accepted; 1 pending or stale/).waitFor();
    await dialog.getByRole('button',{name:'Mark delivery not accepted for Fixture acceptance criterion'}).click();
    await dialog.getByText(/0 of 1 criteria accepted; 0 pending or stale/).waitFor();
    assert.equal(state.acceptanceDecision,'not_accepted');
    await dialog.getByRole('button',{name:'Accept delivery for Fixture acceptance criterion'}).click();
    await dialog.getByText(/1 of 1 criteria accepted; 0 pending or stale/).waitFor();
    await dialog.getByLabel('Evidence', {exact:true}).selectOption('test_upload:report-a');
    await dialog.getByRole('button',{name:'Associate evidence'}).click();
    await dialog.getByText(/Uploaded test report: test.xml/).waitFor();
    await dialog.getByText(/1 passed of 3 tests; 1 failed or errored; 1 skipped/).waitFor();
    await dialog.getByLabel(/These reports are the complete, non-overlapping test set for this sprint QA policy/).check();
    await dialog.getByRole('button',{name:'Declare test set'}).click();
    await dialog.getByText(/current test set is declared complete and non-overlapping/).waitFor();
    assert.equal(state.calls.find(call=>call.method==='PUT'&&call.path.endsWith('/test-set')).body.complete_and_nonoverlapping,true);
    await dialog.getByRole('button',{name:'Withdraw declaration'}).click();
    await dialog.getByText(/current test set has not been declared complete/).waitFor();
    await dialog.getByLabel('Evidence', {exact:true}).selectOption('test_provider:run-a');
    await dialog.getByRole('button',{name:'Associate evidence'}).click();
    await dialog.getByText(/2 passed of 3 tests\. Completed: 2026-11-14/).waitFor();
    await dialog.getByLabel('Evidence', {exact:true}).selectOption('security_provider:finding-a');
    await dialog.getByRole('button',{name:'Associate evidence'}).click();
    await dialog.getByText(/Current provider finding: open · Fixture repo/).waitFor();
    await dialog.getByLabel(/I reviewed the available GitHub findings/).check();
    await dialog.getByLabel(/All findings relevant to this sprint from the selected repositories/).check();
    await dialog.getByRole('button',{name:'Record security review'}).click();
    await dialog.getByText(/current associations were reviewed for this sprint/).waitFor();
    assert.equal(state.securityReviewed,true); assert.equal(state.securityComplete,true);
    await dialog.getByRole('button',{name:'Withdraw security review'}).click();
    await dialog.getByText(/current associations have not been reviewed for this sprint/).waitFor();
    await dialog.getByLabel(/Fixture Framework · F-1 · Scan evidence/).check();
    assert.equal(await dialog.getByLabel(/Fixture Framework · F-2 · Provider evidence/).isDisabled(),true);
    await dialog.getByLabel(/The selected controls apply to this sprint/).check();
    await dialog.getByRole('button',{name:'Record control review'}).click();
    await dialog.getByText(/1 selected controls; 1 missing evidence/).waitFor();
    assert.deepEqual(state.complianceKeys,['control-a']);
    state.holdEvidenceRead=true;
    const evidenceStarted=new Promise(resolve=>{state.evidenceStarted=resolve;});
    await dialog.getByRole('button',{name:'Withdraw control review'}).click();
    await evidenceStarted;
    assert.equal(await dialog.getByRole('button',{name:'Save criteria'}).isDisabled(),true);
    state.holdEvidenceRead=false; state.releaseEvidence?.();
    await dialog.getByText(/The current scope has not been reviewed/).waitFor();
    await dialog.getByLabel('Evidence', {exact:true}).selectOption('uat:uat-a');
    await dialog.getByRole('button',{name:'Associate evidence'}).click();
    await dialog.getByText(/2 assigned participant records; 1 approved, 1 rejected, 0 pending/).waitFor();
    await dialog.getByText(/Sprint UAT: rejected; 0 of 1 mapped requirements have completed approved sessions; 1 rejected sign-off/).waitFor();
    assert.doesNotMatch(await dialog.innerText(),/undefined/);
    assert.equal(state.calls.find(call=>call.method==='POST'&&call.path.endsWith('/evidence')).body.sprint_fingerprint,fingerprint);
    assert.equal(state.calls.find(call=>call.method==='POST'&&call.path.endsWith('/items')).body.item_id,'jira-123');
    assert.doesNotMatch(await dialog.innerText(),/gate passed|approved for release/i);
    state.conflict=true;
    await dialog.getByRole('button',{name:'Save criteria'}).click();
    await dialog.getByRole('alert').getByText(/policy changed/).waitFor();
    state.conflict=false;
    await dialog.getByRole('button',{name:'Refresh',exact:true}).click();
    await dialog.getByText(/Uploaded test report: test.xml/).waitFor();
    state.holdWrite=true;
    const writeStarted=new Promise(resolve=>{state.writeStarted=resolve;});
    await dialog.getByRole('button',{name:'Save criteria'}).click();
    await writeStarted;
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'detached'});
    state.holdWrite=false; state.releaseWrite?.();
    await page.getByRole('button',{name:'Configure sprint QA evidence'}).click();
    await dialog.getByText('No current sprint',{exact:true}).waitFor();
    assert.equal(await dialog.getByRole('button',{name:'Save criteria'}).count(),0);
    assert.doesNotMatch(await dialog.innerText(),/test.xml|Sprint A/);
    assert.ok(state.calls.filter(call=>['POST','PUT','DELETE'].includes(call.method)).every(call=>call.path.includes('/projects/refresh-a/')));
    state.canManage=false;
    await page.goto(`${origin}/?view=catalog-audit&role=QA+Engineer&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    await page.getByRole('button',{name:'Configure sprint QA evidence'}).click();
    await dialog.getByLabel('Current sprint').selectOption('sprint-a');
    await dialog.getByText(/Only a QA Lead or workspace Admin/).waitFor();
    assert.equal(await dialog.getByRole('button',{name:'Save criteria'}).count(),0);
    assert.equal(await dialog.getByRole('button',{name:'Associate evidence'}).count(),0);
    assert.equal(await dialog.getByLabel('Maximum blocked items').isDisabled(),true);
  } finally { state.releaseWrite?.(); state.releaseEvidence?.(); await context.close(); }
});

test('SDET CI Pipeline Status displays scoped provider evidence and no fake build action', async () => {
  const context = await browser.newContext();
  context.setDefaultTimeout(8000);
  const page = await context.newPage();
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    if (url.pathname === '/api/onboarding/workspaces') return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'SDET',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if (url.pathname === '/api/cards/live') {
      const body = req.postDataJSON(), missing = body.project_id === 'refresh-b';
      const card = row => ({...row,card_instance_id:row.id,metric:{value:missing?'N/A':'3',label:'pipeline runs'},description:missing?'No selected pipeline evidence':'Latest selected pipeline inventory',status_line:missing?'Evidence unavailable':'Latest sync complete',details:missing?[]:row.title==='CI Pipeline Status'?[{label:'Pipeline',value:'E2E workflow'},{label:'Passing runs',value:'2'},{label:'Failed runs',value:'1'}]:row.title==='Flaky Test Register'?[{label:'Latest report',value:'e2e-flaky.xml'},{label:'Retrying test',value:'Provider marked flaky'}]:row.title==='Security Scan Results'?[{label:'Critical findings',value:'0'},{label:'High findings',value:'2'},{label:'Medium / low findings',value:'1'}]:row.title==='Execution Performance'?[{label:'Parallelism',value:'N/A - not reported'},{label:'Slowest suite',value:'Fixture suite - 5 min'},{label:'P95 execution',value:'5 min'}]:row.title==='Framework Health'?[{label:'Selected test frameworks',value:'Playwright (TypeScript)'},{label:'Health evaluation',value:'N/A - no evaluation'}]:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      const seedCard = row => {
        const result = card(row);
        if (row.title === 'Regulatory Compliance' && !missing) {
          result.metric = {value:'1',label:'mapped controls with evidence'};
          result.description = 'Evidence presence only; this does not certify compliance.';
          result.details = [{label:'Mapped controls',value:'2'},{label:'Fixture framework · CTRL-1 · Test control',value:'Evidence present · validated report'},{label:'Controls with evidence',value:'1'}];
        }
        return result;
      };
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(seedCard),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>seedCard({title}))]}}).catch(()=>{});
    }
    if (/\/ri\/test-cases$/.test(url.pathname)) return route.fulfill({json:{generated_test_cases:url.pathname.includes('refresh-a')?[{id:'stale-fixture',title:'Stale fixture case',test_type:'functional',steps:['Review source'],expected_result:'Test draft only',requirement_title:'Fixture requirement',acceptance_criterion_text:'Fixture criterion',project_name:'Browser fixture',project_id:'refresh-a',status:'draft',stale:true,review:null,assignment:null,automation_frameworks:[]}]:[],assignable_reviewers:[],can_review_generated_test_cases:false,can_approve_generated_test_cases:false,can_assign_generated_test_cases:false,truncated:false}});
    if (/\/automation-artifacts$/.test(url.pathname)) return route.fulfill({json:{automation_artifacts:url.pathname.includes('refresh-a')?[{id:'fixture-script',test_case_id:'case-a',project_id:'refresh-a',framework:'Playwright',language:'TypeScript',file_name:'fixture.spec.ts',source_code:'',missing_context:[],status:'draft',stale:false,error_message:null,review:{decision:'approved',reviewer_name:'Fixture reviewer',is_current:true},assignment:null,execution_links:[]}]:[],reviewers:[],can_generate:false,can_review:true,can_approve:true,can_assign:false,truncated:false}});
    if (/\/automation-evidence$/.test(url.pathname)) return route.fulfill({json:{junit_reports:[{id:'report-a',project_id:'refresh-a',file_name:'own.xml',test_cases:[{case_key:'a'.repeat(64),classname:'Fixture',name:'Case A',outcome:'passed'}]},{id:'report-b',project_id:'refresh-b',file_name:'foreign.xml',test_cases:[]}],provider_results:[],truncated:false}});
    if (/\/uat\/sessions$/.test(url.pathname)) return route.fulfill({json:[]});
    if (/\/uat\/members$/.test(url.pathname)) return route.fulfill({json:{members:[],can_manage:false}});
    if (/\/compliance-review$/.test(url.pathname)) return route.fulfill({json:{workspace_id:'catalog-workspace',project_id:'refresh-a',source:'project_compliance_control_mappings_and_selected_evidence',read_only:true,calculated_at:'2026-11-15T00:00:00Z',boundary:'Evidence presence only; not a certification.',next_cursor:null,projects:[{project_id:'refresh-a',project_name:'Browser fixture',metric:{value:'1',label:'mapped controls with evidence'},description:'Saved mappings only.',controls:[{framework:'Fixture framework',control_id:'CTRL-1',title:'Test control',source:'Validated SARIF report',evidence_present:true,source_count:1,observed_at:'2026-11-15T00:00:00Z'}]}]}});
    if (/\/quality\/test-reviews$/.test(url.pathname)) return route.fulfill({json:{can_review:false,can_approve:false,queue:url.pathname.includes('refresh-a')?[{project_id:'refresh-a',project_name:'Browser fixture',evidence_kind:'pipeline_test_run',evidence_id:'repo:run-1',evidence_fingerprint:'a'.repeat(64),title:'GitHub JUnit fixture',source_name:'GitHub Actions JUnit',test_count:2,passed_count:1,failed_count:0,error_count:0,skipped_count:1,recorded_source_at:'2026-10-21T01:00:00Z',latest_decision:null,latest_reviewer:null,latest_recorded_at:null,latest_comment:''}]:[],history:[]}});
    if (/\/traceability-review$/.test(url.pathname)) {
      const gaps = url.searchParams.get('gaps_only') === 'true';
      return route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',calculated_at:'2026-10-21T01:00:00Z',source:'persisted_requirement_criterion_links',summary:{requirements:1,requirements_with_criteria:1,linked_requirements:1,criteria:1,approved_criteria:0,valid_links:1,invalid_links:0,requirements_without_criteria:0,unlinked_criteria:0,coverage_percent:100},requirements:gaps?[]:[{id:'trace-a',title:'Scoped saved requirement',status:'draft',project_id:'refresh-a',project_name:'Browser fixture',updated_at:'2026-10-21T00:00:00Z',criteria:1,approved:0,links:1,invalid_links:0,unlinked_criteria:0,session_id:null}],next_cursor:null,gaps_only:gaps,freshness_available:false,freshness_reason:'No freshness mapping.',read_only:true}});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    assert.equal(await page.getByRole('button',{name:'Run Full Scan'}).count(),0);
    assert.equal(await page.getByRole('button',{name:'Regenerate Stale'}).count(),0);
    await page.getByRole('button',{name:'View test evidence',exact:true}).first().click();
    const dashboardHistory = page.getByRole('dialog',{name:'Test run history'});
    await dashboardHistory.getByText('3 pipeline runs',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dashboardHistory.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    await page.getByRole('button',{name:'Review generated cases',exact:true}).click();
    const dashboardCases = page.getByRole('dialog',{name:'Generated test & automation review'});
    await dashboardCases.getByText('Stale fixture case',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dashboardCases.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    const card = page.locator('article.card').filter({has:page.locator('.card-title').getByText('CI Pipeline Status',{exact:true})});
    await card.getByText('E2E workflow',{exact:true}).waitFor();
    await card.getByText('Failed runs',{exact:true}).waitFor();
    const flaky = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Flaky Test Register',{exact:true})});
    await flaky.getByText('e2e-flaky.xml',{exact:true}).waitFor();
    assert.equal(await flaky.getByRole('button',{name:'Auto-stabilise'}).count(),0);
    assert.equal(await card.getByRole('button',{name:'Trigger Build'}).count(),0);
    const automationCoverage = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Automation Coverage',{exact:true})});
    assert.equal(await automationCoverage.getByRole('button',{name:'Generate Scripts'}).count(),0);
    await automationCoverage.getByRole('button',{name:'Review automation evidence'}).click();
    let automationDialog = page.getByRole('dialog',{name:'Generated test & automation review'});
    await automationDialog.getByRole('heading',{name:'Generate from a QA-approved RI case'}).waitFor();
    const reportSelector = automationDialog.getByLabel('JUnit report for fixture.spec.ts');
    await reportSelector.getByRole('option',{name:'own.xml · 1 unique cases'}).waitFor({state:'attached'});
    assert.equal(await reportSelector.getByRole('option',{name:/foreign.xml/}).count(),0);
    await reportSelector.selectOption('report-a');
    await automationDialog.getByLabel('JUnit test case for fixture.spec.ts').getByRole('option',{name:'Fixture.Case A · passed'}).waitFor({state:'attached'});
    await automationDialog.getByRole('button',{name:'Close'}).click();
    const scripts = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Script Review Queue',{exact:true})});
    assert.equal(await scripts.getByRole('button',{name:'Approve Batch'}).count(),0);
    await scripts.getByRole('button',{name:'Review scripts'}).click();
    let scriptDialog = page.getByRole('dialog',{name:'Generated test & automation review'});
    await scriptDialog.getByRole('heading',{name:'Generate from a QA-approved RI case'}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await scriptDialog.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=dashboard&project-name=Browser+fixture&refresh-controls=1#/dashboard/refresh-a`);
    await card.getByText('E2E workflow',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Refresh evidence'}).click();
    await card.getByText('E2E workflow',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).click();
    await card.getByText('No selected pipeline evidence',{exact:true}).first().waitFor();
    assert.equal(await card.getByText('E2E workflow',{exact:true}).count(),0);
    assert.equal(await flaky.getByText('e2e-flaky.xml',{exact:true}).count(),0);
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=quality&project-name=Browser+fixture&refresh-controls=1#/quality/refresh-a`);
    const qualityCard = page.locator('article.card').filter({has:page.locator('.card-title').getByText('CI Pipeline Status',{exact:true})});
    await page.locator('.top-actions').getByText('Browser fixture',{exact:true}).waitFor();
    await qualityCard.getByText('E2E workflow',{exact:true}).waitFor();
    const qualityActions = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Quality Actions',{exact:true})});
    await qualityActions.getByRole('button',{name:/Test drift/}).click();
    const driftReview = page.getByRole('dialog',{name:'Generated test & automation review'});
    await driftReview.getByText('Stale fixture case',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await driftReview.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=quality&project-name=Browser+fixture&refresh-controls=1#/quality/refresh-a`);
    await qualityCard.getByText('E2E workflow',{exact:true}).waitFor();
    const portfolioRisk = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Portfolio Risk Grade',{exact:true})});
    await portfolioRisk.getByText('High findings · 2',{exact:true}).waitFor();
    const compliance = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Regulatory Compliance',{exact:true})});
    await compliance.getByText('Fixture framework · CTRL-1 · Test control',{exact:true}).waitFor();
    await compliance.getByText('Evidence present · validated report',{exact:true}).waitFor();
    assert.equal(await compliance.getByRole('button',{name:'Assemble Package'}).count(),0);
    await compliance.getByRole('button',{name:'Review control evidence'}).click();
    const complianceDialog=page.getByRole('dialog',{name:'Compliance evidence review'});
    await complianceDialog.getByText('Fixture framework · CTRL-1 · Test control',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');await complianceDialog.waitFor({state:'detached'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=quality&project-name=Browser+fixture&refresh-controls=1#/quality/refresh-a`);
    await qualityCard.getByText('E2E workflow',{exact:true}).waitFor();
    const supplyChain = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Supply Chain Integrity',{exact:true})});
    await supplyChain.getByText('SBOM inventory components',{exact:true}).waitFor();
    await supplyChain.locator('.scan-row').filter({hasText:'SBOM inventory components'}).getByText('3',{exact:true}).waitFor();
    await supplyChain.getByText('Release attestations do not verify every artifact or container image.',{exact:false}).waitFor();
    assert.equal(await supplyChain.getByRole('button',{name:'Verify',exact:true}).count(),0);
    const traceSummary = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Traceability Summary',{exact:true})});
    const uatResults = page.locator('article.card').filter({has:page.locator('.card-title').getByText('UAT Results & Sign-off',{exact:true})});
    const testReviews = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Test Review Record',{exact:true})});
    await testReviews.getByRole('button',{name:'Open Review Queue'}).click();
    const testReviewDialog = page.getByRole('dialog',{name:'Test Result Reviews'});
    await testReviewDialog.getByText('GitHub JUnit fixture',{exact:true}).waitFor();
    await testReviewDialog.getByText('1 skipped',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await testReviewDialog.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=quality&project-name=Browser+fixture&refresh-controls=1#/quality/refresh-a`);
    await qualityCard.getByText('E2E workflow',{exact:true}).waitFor();
    const nonfunctional = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Non-Functional Quality',{exact:true})});
    assert.equal(await nonfunctional.getByRole('button',{name:'Load test unavailable'}).isDisabled(),true);
    assert.equal(await nonfunctional.getByRole('button',{name:'Accessibility scan unavailable'}).isDisabled(),true);
    assert.equal(await nonfunctional.getByRole('button',{name:'Run k6 Scan'}).count(),0);
    assert.equal(await uatResults.getByRole('button',{name:'Request Sign-off'}).count(),0);
    await uatResults.getByRole('button',{name:'Review sign-offs'}).click();
    const uatDialog = page.getByRole('dialog',{name:'User Acceptance Testing'});
    await uatDialog.getByText('No persisted UAT sessions exist for this project yet.').waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await uatDialog.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=quality&project-name=Browser+fixture&refresh-controls=1#/quality/refresh-a`);
    await qualityCard.getByText('E2E workflow',{exact:true}).waitFor();
    await traceSummary.getByRole('button',{name:'Review requirement links'}).click();
    let traceDialog = page.getByRole('dialog',{name:'Freshness and coverage review'});
    await traceDialog.getByRole('heading',{name:'Scoped saved requirement'}).waitFor();
    await traceDialog.getByRole('button',{name:'Close'}).click();
    const traceMatrix = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Traceability Matrix',{exact:true})});
    assert.equal(await traceMatrix.getByRole('button',{name:'View Full Chain'}).count(),0);
    await traceMatrix.getByRole('button',{name:'Export saved traceability'}).click();
    traceDialog = page.getByRole('dialog',{name:'Freshness and coverage review'});
    await traceDialog.getByRole('button',{name:'Export all saved requirements CSV'}).waitFor();
    await traceDialog.getByRole('button',{name:'Close'}).click();
    await traceMatrix.getByRole('button',{name:'Review saved gaps'}).click();
    traceDialog = page.getByRole('dialog',{name:'Freshness and coverage review'});
    await traceDialog.getByText('No matching saved requirements on this page. This is not a freshness or approval verdict.').waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await traceDialog.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=quality&project-name=Browser+fixture&refresh-controls=1#/quality/refresh-a`);
    await qualityCard.getByText('E2E workflow',{exact:true}).waitFor();
    const qualityFlaky = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Flaky Test Register',{exact:true})});
    await qualityFlaky.getByText('e2e-flaky.xml',{exact:true}).waitFor();
    assert.equal(await qualityFlaky.getByRole('button',{name:'Auto-stabilise'}).count(),0);
    const framework = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Framework Health',{exact:true})});
    const healing = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Self-Healing Activity',{exact:true})});
    assert.equal(await healing.getByRole('button',{name:'Healing Log'}).count(),0);
    assert.equal(await healing.getByRole('button',{name:'Review Failed'}).count(),0);
    await framework.getByText('Playwright (TypeScript)',{exact:true}).waitFor();
    await framework.getByText('N/A - no evaluation',{exact:true}).waitFor();
    assert.equal(await framework.getByRole('button',{name:'Upgrade Check'}).count(),0);
    const performance = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Execution Performance',{exact:true})});
    await performance.getByText('Fixture suite - 5 min',{exact:true}).waitFor();
    assert.equal(await performance.getByRole('button',{name:'Tune Workers'}).count(),0);
    await performance.getByRole('button',{name:'Refresh evidence'}).waitFor();
    const qualityScripts = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Script Review Queue',{exact:true})});
    assert.equal(await qualityScripts.getByRole('button',{name:'Approve Batch'}).count(),0);
    const generationQueue = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Script Generation Queue',{exact:true})});
    await generationQueue.getByRole('button',{name:'Review generation jobs'}).waitFor();
    assert.equal(await generationQueue.getByRole('button',{name:'Approve All'}).count(),0);
    await generationQueue.getByRole('button',{name:'Review generation jobs'}).click();
    let generationDialog = page.getByRole('dialog',{name:'Generated test & automation review'});
    await generationDialog.getByRole('heading',{name:'Persisted automation artifacts'}).waitFor();
    await generationDialog.getByText('fixture.spec.ts',{exact:true}).first().waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await generationDialog.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=quality&project-name=Browser+fixture&refresh-controls=1#/quality/refresh-a`);
    await qualityCard.getByText('E2E workflow',{exact:true}).waitFor();
    const coverageMap = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Automation Coverage Map',{exact:true})});
    assert.equal(await coverageMap.getByRole('button',{name:'Generate Missing'}).count(),0);
    await coverageMap.getByRole('button',{name:'Review automation evidence'}).click();
    automationDialog = page.getByRole('dialog',{name:'Generated test & automation review'});
    await automationDialog.getByRole('heading',{name:'Generate from a QA-approved RI case'}).waitFor();
    await automationDialog.getByRole('button',{name:'Close'}).click();
    await qualityScripts.getByRole('button',{name:'Review scripts'}).click();
    scriptDialog = page.getByRole('dialog',{name:'Generated test & automation review'});
    await scriptDialog.getByRole('heading',{name:'Generate from a QA-approved RI case'}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await scriptDialog.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=quality&project-name=Browser+fixture&refresh-controls=1#/quality/refresh-a`);
    await qualityCard.getByText('E2E workflow',{exact:true}).waitFor();
    const driftCard = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Pipeline Drift',{exact:true})});
    assert.equal(await driftCard.getByRole('button',{name:'Sync Pipeline'}).count(),0);
    await driftCard.getByRole('button',{name:'Review test cases'}).click();
    const caseDialog = page.getByRole('dialog',{name:'Generated test & automation review'});
    await caseDialog.getByText('Stale fixture case',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await caseDialog.waitFor({state:'hidden'});
    await page.goto(`${origin}/?view=catalog-audit&role=SDET&section=quality&project-name=Browser+fixture&refresh-controls=1#/quality/refresh-a`);
    await qualityCard.getByText('E2E workflow',{exact:true}).waitFor();
    const generationCard = page.locator('article.card').filter({has:page.locator('.card-title').getByText('AI Test Generation',{exact:true})});
    assert.equal(await generationCard.getByRole('button',{name:'Regenerate Stale'}).count(),0);
    await generationCard.getByRole('button',{name:'Review drafts'}).click();
    await caseDialog.getByText('Stale fixture case',{exact:true}).waitFor();
    await caseDialog.getByRole('button',{name:'Close'}).click();
    assert.equal(await qualityCard.getByRole('button',{name:'Trigger Build'}).count(),0);
    await qualityCard.getByRole('button',{name:'Refresh evidence'}).click();
    await page.getByRole('button',{name:'Refresh fixture project B'}).click();
    await page.locator('.top-actions').getByText('Project B',{exact:true}).waitFor();
    await qualityCard.getByText('No selected pipeline evidence',{exact:true}).first().waitFor();
    assert.equal(await qualityCard.getByText('E2E workflow',{exact:true}).count(),0);
    assert.equal(await qualityFlaky.getByText('e2e-flaky.xml',{exact:true}).count(),0);
    assert.equal(await framework.getByText('Playwright (TypeScript)',{exact:true}).count(),0);
    await portfolioRisk.getByText('High findings · N/A',{exact:true}).waitFor();
    assert.equal(await compliance.getByText('Fixture framework · CTRL-1 · Test control',{exact:true}).count(),0);
    assert.equal(await performance.getByText('Fixture suite - 5 min',{exact:true}).count(),0);
    await supplyChain.locator('.scan-row').filter({hasText:'SBOM inventory components'}).getByText('N/A',{exact:true}).waitFor();
    await supplyChain.locator('.metric-main').getByText('N/A',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture workspace'}).click();
    await page.locator('.top-actions').getByText('All Projects',{exact:true}).waitFor();
  } finally { await context.close(); }
});

async function sbomAttestationFixture(scope='project',mode='verified',role='DevSecOps',section='release',title='SBOM Attestation'){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  const state={mode,hash:'a'.repeat(64),hold:false,releases:[],writes:0,calls:[]};
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'DevSecOps',projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=req.postDataJSON(),mode=state.mode,hash=state.hash;state.calls.push(body);
      if(state.hold)await new Promise(resolve=>{state.releases.push(resolve);state.onHold?.();});
      if(['denied','error'].includes(mode))return route.fulfill({status:mode==='denied'?403:503,json:{detail:'SBOM verification unavailable for this request'}}).catch(()=>{});
      const entry={project_id:body.project_id||'refresh-a',workspace_id:mode==='foreign-row'?'foreign-workspace':body.workspace_id,project_name:'Saved SBOM project',repository:'fixture/repo',tag_name:'recorded-release',release_id:'123',asset_id:'7',asset_name:'saved-fixture.spdx.json',sha256:mode==='malformed'?'invalid':hash,sbom_format:'spdx',format_version:'SPDX-2.3',component_count:1,signer:'https://dotcom.releases.github.com',verified_at:'2026-10-27T04:00:00Z'};
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(row=>({...row,card_instance_id:row.id,
        metric:{value:row.title===title&&mode!=='unavailable'?(mode==='zero'?'0':'1'):'N/A',label:'verified SBOM release assets'},description:'Saved SBOM verification inventory',details:[],
        provenance:{project_id:mode==='wrong-project'?'foreign-project':body.project_id,workspace_id:mode==='wrong-workspace'?'foreign-workspace':body.workspace_id,source:'selected_github_verified_sbom_release_assets'},
        ...(row.title===title&&mode!=='unavailable'?{sbom_attestations:mode==='zero'?[]:[entry],sbom_attestations_total:mode==='zero'?0:1,sbom_attestations_truncated:false}:{})
      }))}}).catch(()=>{});
    }
    if(req.method()!=='GET')state.writes++;
    return route.fulfill({status:503,json:{detail:'No unrelated source supplied'}});
  });
  const query=new URLSearchParams({view:'catalog-audit',role,section,'project-name':scope==='workspace'?'All Projects':'FlowLine','refresh-controls':'1'});
  await page.goto(`${origin}/?${query}#/${section}${scope==='project'?'/refresh-a':''}`);
  // Only SBOM Attestation fails the whole live response on a contract breach; other titles are validated in the review modal.
  const failed=['denied','error'].includes(mode)||title==='SBOM Attestation'&&['wrong-project','wrong-workspace','foreign-row','malformed'].includes(mode);
  await page.locator('.api-seed-status').filter({hasText:failed?'Live metrics unavailable':/mapped API data|mapped source-health data/}).waitFor();
  const open=()=>page.getByRole('button',{name:'Review SBOM attestations',exact:true}).click();
  await open();const dialog=page.getByRole('dialog',{name:'SBOM attestations',exact:true});await dialog.waitFor();
  return {context,page,state,dialog,open};
}

for(const mode of ['verified','unavailable','wrong-project'])
test(`SBOM & Artifact Signing release-manager card reviews SBOM evidence (${mode})`,async()=>{
  const f=await sbomAttestationFixture('project',mode,'Release Manager','release','SBOM & Artifact Signing');
  try{
    if(mode==='verified'){
      await f.dialog.getByText('a'.repeat(64),{exact:true}).waitFor();
      await f.dialog.getByText('1 of 1 verified SBOM release assets shown.',{exact:true}).waitFor();
    }else{
      assert.equal(await f.dialog.getByText('a'.repeat(64),{exact:true}).count(),0);
      if(mode==='unavailable')await f.dialog.getByText('Saved SBOM verification inventory',{exact:true}).waitFor();
      else await f.dialog.getByRole('alert').waitFor();
    }
    assert.equal(await f.page.getByText('Rekor #884291',{exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  }finally{for(const release of f.state.releases)release();await f.context.close();}
});

for(const scope of ['project','workspace'])for(const mode of ['verified','zero','unavailable','denied','error','wrong-project','wrong-workspace','foreign-row','malformed'])
test(`SBOM attestation ${scope} review preserves ${mode} evidence and scope`,async()=>{
  const f=await sbomAttestationFixture(scope,mode);
  try{
    if(mode==='verified'){
      await f.dialog.getByText('a'.repeat(64),{exact:true}).waitFor();
      await f.dialog.getByText('1 of 1 verified SBOM release assets shown.',{exact:true}).waitFor();
      assert.match(await f.dialog.innerText(),/not establish build provenance/);
      assert.equal(await f.dialog.evaluate(el=>el===document.activeElement),true);
    }else if(mode==='zero'){
      await f.dialog.getByText('No verified declared JSON SBOM assets were found in this complete inventory.',{exact:true}).waitFor();
    }else{
      assert.equal(await f.dialog.getByText('a'.repeat(64),{exact:true}).count(),0);
      if(mode==='unavailable')await f.dialog.getByText('Saved SBOM verification inventory',{exact:true}).waitFor();
      else await f.dialog.getByRole('alert').waitFor();
    }
    assert.ok(f.state.calls.some(body=>scope==='project'?body.project_id==='refresh-a':body.project_id===null&&body.workspace_id==='catalog-workspace'));
    assert.equal(f.state.writes,0);
  }finally{for(const release of f.state.releases)release();await f.context.close();}
});

for(const change of ['project B','workspace','persona','subject','environment'])
test(`SBOM attestation pending ${change} closes review and rejects late proof`,async()=>{
  const f=await sbomAttestationFixture();
  try{
    await f.dialog.getByText('a'.repeat(64),{exact:true}).waitFor();
    const held=new Promise(resolve=>{f.state.onHold=resolve;});
    f.state.hold=true;f.state.hash='b'.repeat(64);await f.dialog.getByRole('button',{name:'Refresh SBOM evidence',exact:true}).click();await held;
    await f.dialog.getByText('Loading current SBOM verification evidence...',{exact:true}).waitFor();
    assert.equal(await f.dialog.getByText('a'.repeat(64),{exact:true}).count(),0);
    f.state.hold=false;f.state.hash='c'.repeat(64);
    await f.page.getByRole('button',{name:`Refresh fixture ${change}`,exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});
    for(const release of f.state.releases.splice(0))release();
    await f.page.locator('.api-seed-status').filter({hasText:/mapped API data|mapped source-health data/}).waitFor();
    assert.equal(await f.page.getByText('b'.repeat(64),{exact:true}).count(),0);
    if(change!=='persona'){await f.open();await f.dialog.getByText('c'.repeat(64),{exact:true}).waitFor();}
    assert.equal(f.state.writes,0);
  }finally{for(const release of f.state.releases)release();await f.context.close();}
});

test('SBOM attestation refresh clears old proof on failure and recovers only current evidence',async()=>{
  const f=await sbomAttestationFixture();
  try{
    await f.dialog.getByText('a'.repeat(64),{exact:true}).waitFor();
    f.state.mode='error';await f.dialog.getByRole('button',{name:'Refresh SBOM evidence',exact:true}).click();await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByText('a'.repeat(64),{exact:true}).count(),0);
    f.state.mode='verified';f.state.hash='c'.repeat(64);await f.dialog.getByRole('button',{name:'Refresh SBOM evidence',exact:true}).click();await f.dialog.getByText('c'.repeat(64),{exact:true}).waitFor();
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

async function dashboardRefreshFixture(role='Admin',scope='project',section='dashboard',validIntelligence=false){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  const state={value:'17',mode:'ready',blocked:null,velocity:null,cycle:null,route:null,usage:null,activity:null,stale:{},workflow:{},developmentActions:{},releasePlans:{},releaseInventories:{},releaseGates:{},traceMatrices:{},incidents:{},pipelineDefinitions:{},permissionMatrix:{},syncHistory:{},syncHistoryMode:'ready',driftReports:{},platformEvidence:{},businessSignoffs:{},teamGates:{},sprintCounts:{},hold:false,releases:[],calls:[],health:0,sessions:0,writes:0};
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role,projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=req.postDataJSON(),value=state.value,mode=state.mode,sprintCount=state.sprintCounts[body.project_id];state.calls.push(body);
      if(state.hold)await new Promise(resolve=>{state.releases.push(resolve);state.onHold?.();});
      if(mode!=='ready')return route.fulfill({status:mode==='denied'?403:503,json:{detail:'Refresh inventory unavailable'}}).catch(()=>{});
      const card=row=>({...row,metric:validIntelligence&&row.title==='Risk Assessment'?{value:'N/A',label:'unavailable'}:row.title==='Delivery Timeline'?{value:'1',label:'scheduled work items'}:{value,label:'controlled refresh evidence'},description:validIntelligence&&row.title==='Risk Snapshot'?'Selected dependency alerts only.':validIntelligence&&row.title==='Compliance'?'Evidence presence only; not a compliance determination.':validIntelligence&&row.title==='Story Inbox'?'Selected scope has saved work items.':undefined,status_line:validIntelligence&&row.title==='Risk Snapshot'?'Installed versions are not verified.':undefined,tasks:row.title==='Delivery Timeline'?[{id:'fixture-task',name:'Scoped planned work',start:'2026-11-01',end:'2026-11-06'}]:undefined,details:validIntelligence&&row.title==='Risk Snapshot'?[{label:'Critical findings',value:'0'},{label:'Code Scanning',value:'Unavailable for this repository'}]:validIntelligence&&row.title==='Compliance'?[{label:'Mapped test control',value:'Evidence present'},{label:'Assessment boundary',value:'Evidence presence only'}]:validIntelligence&&row.title==='Delivery Status'?[{label:'Active sprint progress',value:'1/4 current sprint work items completed'},{label:'At-risk sprints',value:'1'},{label:'Release inventory',value:'N/A · no release inventory'},{label:'SLO compliance',value:'N/A · no SLO mapping'}]:validIntelligence&&row.title==='Story Inbox'?[{label:'Selected inventory',value:'4 work items'}]:row.title==='Team Gate'?(state.teamGates[body.project_id]||[]):row.title==='Sprint Health'&&sprintCount?[{label:'Active sprint',value:sprintCount}]:[],provenance:{source:'controlled_fixture',project_id:body.project_id,workspace_id:body.workspace_id,...(row.title==='AI Suggestions'&&state.blocked?{sprint_item_evidence:state.blocked}:{})}});
      const safeCard=row=>{const result=card(row);if(section==='insights'&&['Quality Score','Risk Reduction','Risk Assessment','Strategic Risk Assessment','Org-wide Drift Dashboard'].includes(row.title))result.metric={value:'N/A',label:'unavailable'};if(row.title==='Org-wide Drift Dashboard')Object.assign(result,{description:'Organization-wide drift unavailable.',status_line:'Unavailable'});if(row.title==='Stale Tests')Object.assign(result,state.stale[body.project_id]??{metric:{value:'N/A',label:'stale generated tests'},description:'Run RI analysis first.'});if(row.title==='Workflow Execution Telemetry')Object.assign(result,state.workflow[body.project_id]??{metric:{value:'N/A',label:'pipeline runs'},details:[],description:'No observed runs.'});if(row.title==='Velocity Trends'&&state.velocity)result.velocity_analysis=state.velocity;if(row.title==='SDLC Cycle View'&&state.cycle)result.details=state.cycle;if(row.title==='AI Model Route'&&state.route)Object.assign(result,state.route);if(row.title==='Usage & Billing'&&state.usage)Object.assign(result,state.usage);if(row.title==='Value Realization')Object.assign(result,state.activity??{metric:{value:'N/A',label:'ROI not measured'},details:[]});return result;};
      const scopedCard=row=>{const result=safeCard(row);if(row.title==='Development Actions')Object.assign(result,state.developmentActions[body.project_id]??{metric:{value:'N/A',label:'Actionable findings'},items:[],description:'No current run inventory.'});if(row.title==='Release Plan')Object.assign(result,state.releasePlans[body.project_id]??{metric:{value:'N/A',label:'future releases'},details:[],description:'No current provider release plan.'});if(['Promotion Gate Status','Security Gate Status','Quality Gates'].includes(row.title))Object.assign(result,state.releaseGates[body.project_id]?.[row.title]??{metric:{value:'N/A',label:'evaluated gates'},description:'No current configured gate evaluation.',details:[]});if(row.title==='Freshness & Coverage')Object.assign(result,state.traceMatrices[body.project_id]??{metric:{value:'N/A',label:'requirements linked'},description:'No saved requirements.',details:[]});if(row.title==='Incident Command')Object.assign(result,state.incidents[body.project_id]??{metric:{value:'N/A',label:'active incidents'},description:'Map incident and review types.',details:[]});if(row.title==='Pipeline Definitions')Object.assign(result,state.pipelineDefinitions[body.project_id]??{metric:{value:'N/A',label:'pipeline definitions'},description:'No current pipeline inventory.',details:[]});return result;};
      const releaseCard=row=>{const result=scopedCard(row);if(row.title==='Release Timeline'&&state.releaseInventories[body.project_id])Object.assign(result,state.releaseInventories[body.project_id]);if(row.title==='Permission Matrix'&&state.permissionMatrix[body.project_id])Object.assign(result,state.permissionMatrix[body.project_id]);if(row.title==='Drift Report'&&state.driftReports[body.project_id])Object.assign(result,row.id==='insights-drift-report'?state.driftReports[body.project_id]:{metric:{value:'9',label:'different card instance'},details:[{label:'Other instance',value:'different evidence'}]});if(state.platformEvidence[body.project_id]?.[row.title])Object.assign(result,state.platformEvidence[body.project_id][row.title]);if(row.title==='Business Sign-off'&&state.businessSignoffs[body.project_id])Object.assign(result,state.businessSignoffs[body.project_id]);return result;};
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(row=>({...releaseCard(row),card_instance_id:row.id})),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>releaseCard({title}))]}}).catch(()=>{});
    }
    if(url.pathname.endsWith('/sync-runs')){
      if(state.syncHistoryMode==='denied')return route.fulfill({status:403,json:{detail:'Access denied'}}).catch(()=>{});
      if(state.syncHistoryMode==='error')return route.fulfill({status:503,json:{detail:'Sync history unavailable'}}).catch(()=>{});
      return route.fulfill({json:{runs:state.syncHistory[url.pathname.split('/')[3]]??[]}}).catch(()=>{});
    }
    if(req.method()!=='GET')state.writes++;
    if(url.pathname.endsWith('/ri/archived-stale-tests'))return route.fulfill({json:{project_id:url.pathname.includes('/projects/')?url.pathname.split('/')[3]:null,workspace_id:'catalog-workspace',can_manage:false,truncated:false,items:[]}});
    if(url.pathname.endsWith('/sprint-release-links'))return route.fulfill({json:{project_id:url.pathname.split('/')[3],workspace_id:'catalog-workspace',can_manage:false,sprints:[],releases:[],links:[],sprint_reason:null,release_reason:null,sprints_truncated:false,releases_truncated:false,links_truncated:false}});
    if(url.pathname.endsWith('/traceability-review'))return route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',calculated_at:'2026-10-21T01:00:00Z',source:'persisted_requirement_criterion_links',summary:{requirements:1,requirements_with_criteria:1,linked_requirements:1,criteria:1,approved_criteria:0,valid_links:1,invalid_links:0,requirements_without_criteria:0,unlinked_criteria:0,coverage_percent:100},requirements:[{id:'trace-a',title:'Scoped saved requirement',status:'draft',project_id:'refresh-a',project_name:'FlowLine',updated_at:'2026-10-21T00:00:00Z',criteria:1,approved:0,links:1,invalid_links:0,unlinked_criteria:0,session_id:null}],next_cursor:null,gaps_only:false,freshness_available:false,freshness_reason:'No freshness mapping.',read_only:true}});
    if(url.pathname.endsWith('/release-governance')) return route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',current_user_id:'requester',preferred_approver_role:null,gate_policies:[],gate_evaluations:[],approvers:[],approvals:[],decisions:[],can_manage:true,deployment_options:{release_references:[],target_environments:[],reason:null}}});
    if(url.pathname==='/api/health'){state.health++;return route.fulfill({json:{status:'ok'}});}
    if(url.pathname==='/api/ri/sessions'){
      state.sessions++;
      const held=state.holdSessions;
      if(held)await new Promise(resolve=>{state.releaseSession=resolve;state.onSessionHold?.();});
      else state.onSessionRead?.();
      return route.fulfill({json:held?[{id:'old-subject-session',project_id:'refresh-a',project_name:'FlowLine',title:'Old subject saved session',status:'draft',updated_at:'2026-10-27T04:00:00Z'}]:[]}).catch(()=>{}).finally(()=>{if(held)state.onSessionSettled?.();});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  const query=new URLSearchParams({view:'catalog-audit',role,section,'project-name':scope==='workspace'?'All Projects':'FlowLine','refresh-controls':'1'});
  await page.goto(`${origin}/?${query}#/${section}${scope==='project'?'/refresh-a':''}`);
  const metrics=page.locator('.api-seed-surface .metric-main');
  if(section==='dashboard'||validIntelligence)await metrics.filter({hasText:/^17$/}).first().waitFor();
  return {context,page,state,metrics,refresh:()=>page.getByRole('button',{name:'Refresh live dashboard data',exact:true}).click()};
}

for(const role of ['BA / PO','Developer','QA Engineer','Release Manager','Eng Manager','Stakeholder','Admin'])test(`Notifications ${role} does not present fake alerts or mark-as-read`,async()=>{
  const f=await dashboardRefreshFixture(role);
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Notifications',{exact:true})});
    await card.getByText('The notification inbox and mark-as-read action are not connected.').waitFor();
    assert.doesNotMatch(await card.innerText(),/Mark Read|No notification records/);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Stakeholder risk snapshot exposes source limitations and clears them on project change',async()=>{
  const f=await dashboardRefreshFixture('Stakeholder','project','dashboard',true);
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Risk Snapshot',{exact:true})});
    await card.getByText('Unavailable for this repository',{exact:true}).waitFor();
    assert.match(await card.innerText(),/Selected dependency alerts only/);
    assert.match(await card.innerText(),/Installed versions are not verified/);
    f.state.mode='error';
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await card.getByText('N/A',{exact:false}).first().waitFor();
    assert.doesNotMatch(await card.innerText(),/Unavailable for this repository|Installed versions are not verified/);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Stakeholder compliance shows mapped evidence and clears it on project change',async()=>{
  const f=await dashboardRefreshFixture('Stakeholder','project','dashboard',true);
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Compliance',{exact:true})});
    await card.getByText('Mapped test control',{exact:true}).waitFor();
    assert.match(await card.innerText(),/not a compliance determination/);
    assert.doesNotMatch(await card.innerText(),/SOC 2 Type II|PCI-DSS/);
    f.state.mode='error';
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await card.getByText('N/A',{exact:false}).first().waitFor();
    assert.doesNotMatch(await card.innerText(),/Mapped test control|Evidence present/);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Delivery Status shows independent source details and clears them when scope changes',async()=>{
  const f=await dashboardRefreshFixture('Stakeholder','project','dashboard',true);
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Delivery Status',{exact:true})});
    await card.getByText('1/4 current sprint work items completed',{exact:true}).waitFor();
    assert.match(await card.innerText(),/N\/A · no release inventory/);
    assert.match(await card.innerText(),/N\/A · no SLO mapping/);
    f.state.mode='error';
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await card.getByText('N/A',{exact:false}).first().waitFor();
    assert.doesNotMatch(await card.innerText(),/1\/4 current sprint work items completed/);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Dashboard board actions show read-only import information without suggesting a push',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','workspace');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Push to Board',{exact:true})});
    assert.equal(await card.getByRole('button',{name:'Sync All',exact:true}).count(),0);
    await card.getByRole('button',{name:'Publishing availability',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Saved board connections and imports'});
    await dialog.getByText(/Outbound publishing is unavailable/).waitFor();
    await dialog.getByRole('button',{name:'Connections',exact:true}).click();
    await dialog.getByRole('alert').waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

for(const section of ['dashboard','intelligence'])test(`Refinement and BDD ${section} actions describe their saved-evidence workflows`,async()=>{
  const f=await dashboardRefreshFixture('BA / PO','workspace',section);
  try {
    const card=title=>f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText(title,{exact:true})});
    const refinement=card('Enhancement Queue');
    assert.equal(await refinement.getByRole('button',{name:'Auto-Generate',exact:true}).count(),0);
    await refinement.getByRole('button',{name:'Review saved refinement',exact:true}).click();
    const queue=f.page.getByRole('dialog',{name:'Saved refinement queue'});
    await queue.getByText(/Queue reads never auto-fix/).waitFor();
    await queue.getByRole('button',{name:'Close',exact:true}).click();
    const bdd=card('BDD Scenarios');
    await bdd.getByRole('button',{name:'Review saved scenarios',exact:true}).click();
    const scenarios=f.page.getByRole('dialog',{name:'Saved BDD scenarios'});
    await scenarios.getByText(/Generated specifications are not test executions/).waitFor();
    await scenarios.getByRole('button',{name:'Review generation source',exact:true}).click();
    await queue.getByText(/Queue reads never auto-fix/).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await queue.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Dashboard cards show returned details instead of sample project labels',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','project','dashboard',true);
  try {
    const story=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Story Inbox',{exact:true})});
    await story.getByText('Selected inventory',{exact:true}).waitFor();
    assert.match(await story.innerText(),/4 work items/);
    assert.doesNotMatch(await story.innerText(),/InsightEdge|ERP Upgrade|FlowLine|SQ Talent/);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Shared cards clear old details and sample labels on project switch',async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  try {
    await context.route('**/api/**',async route=>{
      const req=route.request();
      if(new URL(req.url()).pathname!=='/api/cards/live')return route.fulfill({status:503,json:{detail:'Unavailable'}});
      const body=req.postDataJSON(),first=body.project_id==='browser-fixture';
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(row=>({...row,card_instance_id:row.id,metric:{value:first?'4':'N/A',label:'work items'},description:first?'Selected project evidence':'No data for this project',details:first?[{label:'Real inventory',value:'4 work items'}]:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}});
    });
    await page.goto(`${origin}/?view=card-details`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Story Inbox',{exact:true})});
    await card.getByText('Real inventory',{exact:true}).waitFor();
    assert.doesNotMatch(await card.innerText(),/Sample Project|Sample is healthy|Across all 6/);
    await page.getByRole('button',{name:'Change card detail project'}).click();
    await card.getByText('No data for this project',{exact:false}).first().waitFor();
    assert.doesNotMatch(await card.innerText(),/Real inventory|4 work items|Sample Project/);
  } finally { await context.close(); }
});

test('Intelligence cards show selected evidence without sample project labels',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','workspace','intelligence',true);
  try {
    const story=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Story Inbox',{exact:true})});
    await story.getByText('Selected inventory',{exact:true}).waitFor();
    assert.match(await story.innerText(),/Selected scope has saved work items/);
    assert.match(await story.innerText(),/4 work items/);
    assert.doesNotMatch(await story.innerText(),/Across all 6 projects/);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Intelligence cards do not show sample project labels when live data is unavailable',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','workspace','intelligence');
  try {
    const story=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Story Inbox',{exact:true})});
    const readiness=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Completeness Score',{exact:true})});
    await story.getByText('Live API data unavailable',{exact:false}).first().waitFor();
    assert.doesNotMatch(await story.innerText(),/Across all 6 projects/);
    assert.doesNotMatch(await readiness.innerText(),/InsightEdge|ERP Upgrade|FlowLine|SQ Talent/);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    assert.doesNotMatch(await story.innerText(),/Across all 6 projects/);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

for(const section of ['dashboard','intelligence'])test(`Completeness Score ${section} reviews saved readiness and gaps without claiming a fix`,async()=>{
  const f=await dashboardRefreshFixture('BA / PO',section==='intelligence'?'workspace':'project',section);
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Completeness Score',{exact:true})});
    assert.equal(await card.getByRole('button',{name:'Fix Lowest'}).count(),0);
    await card.getByRole('button',{name:'Review refinement gaps',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Requirements readiness review'});
    await dialog.getByText(/Read-only review/).waitFor();
    await dialog.getByText(/Missing analysis is a saved workflow gap/).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Knowledge Base opens saved rule proposals instead of invented learning insights',async()=>{
  const f=await dashboardRefreshFixture('BA / PO');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Knowledge Base',{exact:true})});
    await card.getByRole('button',{name:'Review saved rule proposals',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Saved domain patterns'});
    await dialog.getByText(/not trained models/).waitFor();
    await dialog.getByRole('alert').waitFor();
    assert.doesNotMatch(await dialog.innerText(),/SES-247|247 Total Sessions|Training complete/);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Session Learning opens saved sessions and proposals without a fake retrain',async()=>{
  const context=await browser.newContext(),page=await context.newPage();
  page.setDefaultTimeout(6000);
  try {
    await context.route('**/api/**',async route=>{
      const req=route.request(),path=new URL(req.url()).pathname;
      if(path==='/api/cards/live'){
        const body=req.postDataJSON();
        return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(row=>({...row,card_instance_id:row.id,metric:{value:'N/A',label:'unavailable'},details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}});
      }
      return route.fulfill({status:503,json:{detail:'Saved evidence unavailable'}});
    });
    await page.goto(`${origin}/?view=session-learning`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Session Learning',{exact:true})});
    await card.getByRole('button',{name:'View saved RI sessions',exact:true}).click();
    const history=page.getByRole('dialog',{name:'RI session history'});
    await history.getByRole('alert').waitFor();
    assert.doesNotMatch(await history.innerText(),/AGT-2841|Claude Sonnet/);
    await history.getByRole('button',{name:'Close RI session history'}).click();
    await card.getByRole('button',{name:'Review saved rule proposals',exact:true}).click();
    const patterns=page.getByRole('dialog',{name:'Saved domain patterns'});
    await patterns.getByRole('alert').waitFor();
    assert.doesNotMatch(await patterns.innerText(),/Training complete|Retrain now|AGT-2841/);
  } finally { await context.close(); }
});

test('Compliance tags shows scoped configured frameworks without sample audits or local tag changes',async()=>{
  const f=await dashboardRefreshFixture('BA / PO');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Compliance Tags',{exact:true})});
    await card.getByRole('button',{name:'View configured frameworks',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Configured compliance frameworks'});
    await dialog.getByText('17 controlled refresh evidence',{exact:true}).waitFor();
    await dialog.getByText(/not evidence of compliance/).waitFor();
    assert.equal(await dialog.getByRole('button',{name:'Tag All'}).count(),0);
    assert.equal(await dialog.getByText('ENG-4419',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('Conflict Radar opens saved conflicts instead of invented dependency resolution',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','workspace');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Conflict Radar',{exact:true})});
    await card.getByRole('button',{name:'Review saved conflicts',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Saved conflict review'});
    await dialog.getByText(/not a new conflict scan/).waitFor();
    assert.equal(await dialog.getByText('FlowLine API change impacts InsightEdge integration',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('Channel Monitoring opens scoped Slack aggregates without sample messages or story creation',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','workspace');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Channel Monitoring',{exact:true})});
    await card.getByRole('button',{name:'View Slack activity',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Collaboration Report'});
    await dialog.getByText('17 controlled refresh evidence',{exact:true}).waitFor();
    await dialog.getByText(/Individual channel signals and story creation are not connected/).waitFor();
    assert.equal(await dialog.getByText('#flowline-dev',{exact:true}).count(),0);
    assert.equal(await dialog.getByRole('button',{name:'Create Story'}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    await f.page.goto(`${origin}/?view=catalog-audit&role=BA+%2F+PO&section=intelligence&project-name=All+Projects&refresh-controls=1#/intelligence`);
    const intelligenceCard=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Channel Monitoring',{exact:true})}).first();
    await intelligenceCard.getByRole('button',{name:'View Slack activity',exact:true}).click();
    await f.page.getByRole('dialog',{name:'Collaboration Report'}).getByText(/Individual channel signals and story creation are not connected/).waitFor();
    assert.equal(await intelligenceCard.getByRole('button',{name:'Create Story'}).count(),0);
  } finally { await f.context.close(); }
});

test('BA criteria review shows saved links without sample criteria or pretend batch approval',async()=>{
  const f=await dashboardRefreshFixture('BA / PO');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('AC Review Queue',{exact:true})});
    await card.getByRole('button',{name:'Review saved criteria',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Freshness and coverage review'});
    await dialog.getByText(/does not generate or batch-approve criteria/).waitFor();
    assert.equal(await dialog.getByRole('button',{name:'Batch Approve'}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('BA story inbox opens saved requirements without sample assignments or pretend triage',async()=>{
  const f=await dashboardRefreshFixture('BA / PO');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Story Inbox',{exact:true})});
    await card.getByRole('button',{name:'Review saved requirements',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Freshness and coverage review'});
    await dialog.getByText(/does not assign, triage, approve or publish stories/).waitFor();
    assert.equal(await dialog.getByText('Token approval threshold',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('Artifact traceability opens scoped saved links rather than a sample delivery chain',async()=>{
  const f=await dashboardRefreshFixture('Developer');
  try {
    await f.page.goto(`${origin}/?view=catalog-audit&role=Developer&section=development&project-name=FlowLine&refresh-controls=1#/development/refresh-a`);
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Artifact Traceability',{exact:true})}).first();
    await card.getByRole('button',{name:'Review saved requirement links',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Freshness and coverage review'});
    await dialog.getByText(/do not establish a commit, pull-request/).waitFor();
    assert.equal(await dialog.getByText('MVP Launch',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('QA gate entry opens persisted release governance rather than sample gates',async()=>{
  const f=await dashboardRefreshFixture('QA Engineer');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Sprint QA Gate',{exact:true})});
    assert.equal(await card.getByRole('button',{name:'Fix Blockers',exact:true}).count(),0);
    await card.getByRole('button',{name:'Review separate release gates',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Approvals & decision record'});
    await dialog.waitFor();
    assert.equal(await dialog.getByText('AI Self-test',{exact:true}).count(),0);
    assert.equal(await dialog.getByText('96%',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('Developer brief shows scoped assigned-story evidence without sample fixes',async()=>{
  const f=await dashboardRefreshFixture('Developer');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('My Story',{exact:true})});
    await card.getByRole('button',{name:'Open Dev Brief',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'My Story evidence'});
    await dialog.getByText('17 controlled refresh evidence',{exact:true}).waitFor();
    assert.equal(await dialog.getByRole('button',{name:/auto.fix|merge/i}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('quality scan shortcut opens the scoped scan report',async()=>{
  const f=await dashboardRefreshFixture('QA Engineer','project','quality');
  try {
    await f.page.getByRole('button',{name:'Review scan findings',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Security Scan Results'});
    await dialog.getByText('FlowLine - imported security evidence',{exact:true}).waitFor();
    assert.equal(await f.page.getByText('View Scan Preview',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('QA test queue rejects foreign rows and closes when project or account changes',async()=>{
  const f=await dashboardRefreshFixture('QA Engineer');
  let mode='ready';
  try {
    await f.page.route('**/api/cards/live',async route=>{
      const body=route.request().postDataJSON();
      const card=row=>({...row,card_instance_id:row.id,metric:{value:row.title==='My Test Queue'?(mode==='empty'?'0':'1'):'N/A',label:'open assigned test cases'},
        description:'Current assigned test cases.',details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id},
        ...(row.title==='My Test Queue'?{test_cases:mode==='empty'||mode==='incomplete'?[]:[{id:'4',source_record_id:'case-4',title:mode==='foreign'?'Foreign private case':'Current test case',project:'Same project name',project_id:mode==='foreign'?'refresh-b':body.project_id,workspace_id:mode==='foreign-workspace'?'foreign-workspace':body.workspace_id,status:'Ready',provider:'azure_devops',url:mode==='unsafe'?'https://attacker.example/_workitems/edit/4':'https://dev.azure.com/test/project/_workitems/edit/4'}]}:{})});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>card({title}))]}}).catch(()=>{});
    });
    await f.refresh();
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('My Test Queue',{exact:true})});
    await card.getByText('1',{exact:true}).first().waitFor();
    await card.getByRole('button',{name:'Review All',exact:true}).click();
    let dialog=f.page.getByRole('dialog',{name:'Test coverage and assigned cases'});
    await dialog.getByText('Current test case',{exact:true}).waitFor();
    assert.equal(await dialog.getByRole('link',{name:'4',exact:true}).getAttribute('href'),'https://dev.azure.com/test/project/_workitems/edit/4');
    assert.equal(await dialog.locator('.dm-pill.green').count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture account'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    mode='foreign'; await f.refresh();
    await card.getByText('N/A',{exact:true}).first().waitFor();
    assert.equal(await f.page.getByText('Foreign private case',{exact:true}).count(),0);
    await card.getByRole('button',{name:'Review All',exact:true}).click();
    dialog=f.page.getByRole('dialog',{name:'Test coverage and assigned cases'});
    await dialog.getByText(/test case rows are unavailable/i).waitFor();
    assert.equal(await dialog.getByText('Foreign private case',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    mode='unsafe'; await f.refresh();
    await card.getByText('1',{exact:true}).first().waitFor();
    await card.getByRole('button',{name:'Review All',exact:true}).click();
    dialog=f.page.getByRole('dialog',{name:'Test coverage and assigned cases'});
    await dialog.getByText('Current test case',{exact:true}).waitFor();
    assert.equal(await dialog.getByRole('link',{name:'4',exact:true}).count(),0);
    await dialog.getByText('Provider link unavailable',{exact:true}).waitFor();
    await dialog.getByRole('button',{name:'Close',exact:true}).click();
    for (const invalid of ['incomplete','foreign-workspace']) {
      mode=invalid; await f.refresh();
      await card.getByText('N/A',{exact:true}).first().waitFor();
      assert.equal(await f.page.getByText('Current test case',{exact:true}).count(),0);
    }
    mode='empty'; await f.refresh();
    await card.getByText('0',{exact:true}).first().waitFor();
    await card.getByRole('button',{name:'Review All',exact:true}).click();
    dialog=f.page.getByRole('dialog',{name:'Test coverage and assigned cases'});
    await dialog.getByText('No open test cases are assigned to your account.',{exact:true}).waitFor();
  } finally { await f.context.close(); }
});

test('Developer brief pages personal work items and rejects changed or unsafe evidence',async()=>{
  const f=await dashboardRefreshFixture('Developer');
  let changed=false;
  try {
    f.state.value='23';
    await f.refresh();
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('My Story',{exact:true})});
    await card.getByText('23',{exact:true}).first().waitFor();
    await f.page.route('**/api/cards/my-story-items',async route=>{
      const body=route.request().postDataJSON();
      if(changed)return route.fulfill({status:409,json:{detail:'The assigned work-item inventory changed. Refresh the list to start again.'}});
      const items=Array.from({length:23},(_,i)=>({id:`item-${i}`,project_id:'refresh-a',project_name:'FlowLine',key:`EG-${i+1}`,title:`Story ${i+1}`,status:'Open',provider:'jira',url:i===1?'https://attacker.example/browse/EG-2':`https://example.atlassian.net/browse/EG-${i===2?99:i+1}`}));
      return route.fulfill({json:{available:true,project_id:body.project_id,workspace_id:body.workspace_id,offset:body.offset,limit:body.limit,total:23,revision:'a'.repeat(64),items:items.slice(body.offset,body.offset+body.limit)}});
    });
    await card.getByRole('button',{name:'Open Dev Brief',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'My Story evidence'});
    await dialog.getByText('Showing 1–20 of 23 assigned work items.',{exact:true}).waitFor();
    assert.equal(await dialog.getByRole('link',{name:'EG-1 · Story 1'}).count(),1);
    assert.equal(await dialog.getByRole('link',{name:'EG-2 · Story 2'}).count(),0);
    await dialog.getByText('EG-2 · Story 2 · provider link unavailable',{exact:true}).waitFor();
    await dialog.getByText('EG-3 · Story 3 · provider link unavailable',{exact:true}).waitFor();
    await dialog.getByRole('button',{name:'Next items'}).click();
    await dialog.getByText('Showing 21–23 of 23 assigned work items.',{exact:true}).waitFor();
    await dialog.getByRole('button',{name:'Previous items'}).click();
    await dialog.getByText('Showing 1–20 of 23 assigned work items.',{exact:true}).waitFor();
    changed=true;
    await dialog.getByRole('button',{name:'Next items'}).click();
    await dialog.getByRole('alert').filter({hasText:/inventory changed/}).waitFor();
  } finally { await f.context.close(); }
});

for(const switcher of ['Refresh fixture project B','Refresh fixture workspace','Refresh fixture account']) test(`Developer brief discards a pending assigned-items response after ${switcher}`,async()=>{
  const f=await dashboardRefreshFixture('Developer');
  let release, started;
  const pending=new Promise(resolve=>{started=resolve;});
  try {
    await f.page.route('**/api/cards/my-story-items',async route=>{
      const body=route.request().postDataJSON();
      started(); await new Promise(resolve=>{release=resolve;});
      return route.fulfill({json:{available:true,project_id:body.project_id,workspace_id:body.workspace_id,offset:0,limit:20,total:17,revision:'b'.repeat(64),items:Array.from({length:17},(_,i)=>({id:`old-${i}`,project_id:'refresh-a',project_name:'Old project',key:`OLD-${i}`,title:'Old private item',status:'Open',provider:'jira',url:null}))}}).catch(()=>{});
    });
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('My Story',{exact:true})});
    await card.getByRole('button',{name:'Open Dev Brief',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'My Story evidence'});
    await pending;
    await f.page.getByRole('button',{name:switcher}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    release();
    assert.equal(await f.page.getByText('Old private item',{exact:true}).count(),0);
  } finally { release?.(); await f.context.close(); }
});

test('Developer brief shows an empty personal queue without inventing items',async()=>{
  const f=await dashboardRefreshFixture('Developer');
  try {
    f.state.value='0'; await f.refresh();
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('My Story',{exact:true})});
    await card.getByText('0',{exact:true}).first().waitFor();
    await f.page.route('**/api/cards/my-story-items',async route=>{
      const body=route.request().postDataJSON();
      return route.fulfill({json:{available:true,project_id:body.project_id,workspace_id:body.workspace_id,offset:0,limit:20,total:0,revision:'c'.repeat(64),items:[]}});
    });
    await card.getByRole('button',{name:'Open Dev Brief',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'My Story evidence'});
    await dialog.getByText('No selected work items match this account.',{exact:true}).waitFor();
    assert.equal(await dialog.getByRole('button',{name:'Next items'}).isDisabled(),true);
    assert.equal(await dialog.getByRole('button',{name:'Previous items'}).isDisabled(),true);
  } finally { await f.context.close(); }
});

test('Developer code delivery opens scoped review and health evidence without fake merges',async()=>{
  const f=await dashboardRefreshFixture('Developer');
  try {
    const prs=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('My PRs',{exact:true})});
    await prs.getByRole('button',{name:'View my pull requests',exact:true}).click();
    const review=f.page.getByRole('dialog',{name:'My pull requests'});
    await review.getByText('17 controlled refresh evidence',{exact:true}).waitFor();
    assert.equal(await review.getByRole('button',{name:/merge/i}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await review.waitFor({state:'hidden'});
    const health=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Code Health',{exact:true})});
    await health.getByRole('button',{name:'View Code Health',exact:true}).click();
    const evidence=f.page.getByRole('dialog',{name:'Code health evidence'});
    await evidence.getByText('17 controlled refresh evidence',{exact:true}).waitFor();
    assert.equal(await evidence.getByRole('button',{name:/fix/i}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture workspace'}).dispatchEvent('click');
    await evidence.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('QA traceability actions disclose structural links instead of sample test coverage',async()=>{
  const f=await dashboardRefreshFixture('QA Engineer');
  try {
    await f.page.goto(`${origin}/?view=catalog-audit&role=QA+Engineer&section=quality&project-name=FlowLine&refresh-controls=1#/quality/refresh-a`);
    for (const title of ['AC Test Coverage','Test Traceability']) {
      const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText(title,{exact:true})});
      await card.getByRole('button',{name:'Review saved requirement links',exact:true}).click();
      const dialog=f.page.getByRole('dialog',{name:'Freshness and coverage review'});
      await dialog.getByText(/not established by these records/).waitFor();
      assert.equal(await dialog.getByText('REQ-142',{exact:true}).count(),0);
      assert.equal(await dialog.getByText('AC-142-1',{exact:true}).count(),0);
      await dialog.getByRole('button',{name:'Close'}).click();
    }
  } finally { await f.context.close(); }
});

test('Stakeholder portfolio opens scoped evidence without sample scores or fake exports',async()=>{
  const f=await dashboardRefreshFixture('Stakeholder');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Portfolio Health',{exact:true})});
    await card.getByRole('button',{name:'Portfolio View',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Portfolio health evidence'});
    await dialog.getByText('17 controlled refresh evidence',{exact:true}).waitFor();
    assert.equal(await dialog.getByText('42',{exact:true}).count(),0);
    assert.equal(await dialog.getByText('InsightEdge',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    assert.equal(await card.getByRole('button',{name:'Board pack unavailable',exact:true}).isDisabled(),true);
    assert.equal(await f.page.getByRole('button',{name:'ROI export unavailable',exact:true}).isDisabled(),true);
  } finally { await f.context.close(); }
});

test('QA Lead approval queue opens persisted generated-case review and closes on scope change',async()=>{
  const f=await dashboardRefreshFixture('QA Lead');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText(/approval queue|approval backlog/i)}).first();
    await card.getByRole('button',{name:'Review generated cases',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Generated test & automation review'});
    await dialog.waitFor();
    assert.equal(await dialog.getByText('Token approval flow',{exact:true}).count(),0);
    assert.equal(await dialog.getByRole('button',{name:'Approve All'}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('Security dashboard opens scoped scan evidence instead of sample audits and secrets',async()=>{
  const f=await dashboardRefreshFixture('DevSecOps');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Security & Compliance',{exact:true})});
    await card.getByRole('button',{name:'View scan findings',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Security Scan Results'});
    await dialog.getByText('17 controlled refresh evidence',{exact:true}).waitFor();
    assert.equal(await dialog.getByText('SOC 2 Type II',{exact:true}).count(),0);
    assert.equal(await dialog.getByText('Prod-GH-1',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    assert.equal(await card.getByRole('button',{name:'Rotation unavailable',exact:true}).isDisabled(),true);
    const posture=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Compliance Posture',{exact:true})});
    assert.equal(await posture.getByRole('button',{name:'Remediation unavailable',exact:true}).isDisabled(),true);
  } finally { await f.context.close(); }
});

test('Release dashboard shows scoped pipeline evidence and real governance without sample gates',async()=>{
  const f=await dashboardRefreshFixture('Release Manager');
  try {
    const pipeline=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Release Pipeline',{exact:true})});
    await pipeline.getByRole('button',{name:'View Pipeline',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Release pipeline evidence'});
    await dialog.getByText('17 controlled refresh evidence',{exact:true}).waitFor();
    assert.equal(await dialog.getByText('v2.4.1',{exact:true}).count(),0);
    assert.equal(await dialog.getByText('Manual Gate',{exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    await pipeline.getByRole('button',{name:'Check Gates',exact:true}).click();
    const gates=f.page.getByRole('dialog',{name:'Approvals & decision record'});
    await gates.waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture workspace'}).dispatchEvent('click');
    await gates.waitFor({state:'hidden'});
    assert.equal(await f.page.getByRole('button',{name:'Schedule Release'}).count(),0);
    assert.equal(await f.page.getByRole('button',{name:'Set Rollback'}).count(),0);
  } finally { await f.context.close(); }
});

test('QA dashboard opens scoped execution and generated-case evidence, not pretend scan controls',async()=>{
  const f=await dashboardRefreshFixture('QA Engineer');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Test Coverage',{exact:true})});
    await card.getByRole('button',{name:'View test evidence',exact:true}).click();
    const history=f.page.getByRole('dialog',{name:'Test run history'});
    await history.getByText('17 controlled refresh evidence',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await history.waitFor({state:'hidden'});
    // The pointer is still where "View test evidence" was clicked. Card buttons expand on hover,
    // which can wrap the button row, move the hovered button off the pointer and loop forever,
    // so "Review generated cases" never becomes stable. Park the pointer off the card first.
    await f.page.mouse.move(0,0);
    await card.getByRole('button',{name:'Review generated cases',exact:true}).click();
    const cases=f.page.getByRole('dialog',{name:'Generated test & automation review'});
    await cases.waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture workspace'}).dispatchEvent('click');
    await cases.waitFor({state:'hidden'});
    assert.equal(await f.page.getByRole('button',{name:'Run Full Scan'}).count(),0);
    assert.equal(await f.page.getByRole('button',{name:'Regenerate Stale'}).count(),0);
  } finally { await f.context.close(); }
});

test('Team Gate shows scoped evidence, opens the corresponding release and clears missing or failed data',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager');
  try {
    f.state.teamGates['refresh-a']=[{label:'Test coverage threshold',value:'PASSED · 90% >= 80%'},{label:'Release reference',value:'e2e-release'}];
    await f.refresh();
    const gate=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Team Gate',{exact:true})}).first();
    await gate.getByText('PASSED · 90% >= 80%',{exact:true}).waitFor();
    assert.equal(await gate.getByText('Sprint-plan approval',{exact:true}).count(),0);
    await gate.getByRole('button',{name:'Review release gates',exact:true}).click();
    const governance=f.page.getByRole('dialog',{name:'Approvals & decision record'});
    await governance.getByLabel('Release reference / provider ref').waitFor();
    assert.equal(await governance.getByLabel('Release reference / provider ref').inputValue(),'e2e-release');
    await governance.getByRole('button',{name:'Close release governance'}).click();
    f.state.mode='error';await f.refresh();
    await f.page.locator('.api-seed-status').filter({hasText:/Live metrics unavailable/}).waitFor();
    assert.equal(await gate.getByText('Test coverage threshold',{exact:true}).count(),0);
    f.state.mode='ready';
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await f.page.locator('.api-seed-status').filter({hasText:/mapped API data|mapped source-health data/}).waitFor();
    assert.equal(await gate.getByText('e2e-release',{exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Dashboard sprint label uses scoped current inventory and clears it on failure and project changes',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager');
  try {
    const label=f.page.locator('[data-testid="dashboard-sprint-label"]');
    await label.getByText('Sprint · N/A',{exact:true}).waitFor();
    f.state.sprintCounts['refresh-a']='1 current sprint / iteration';
    await f.refresh();await label.getByText('Sprint · 1 current sprint / iteration',{exact:true}).waitFor();
    f.state.sprintCounts['refresh-a']='2 current sprints / iterations';
    await f.refresh();await label.getByText('Sprint · 2 current sprints / iterations',{exact:true}).waitFor();
    f.state.mode='error';await f.refresh();
    await f.page.locator('.api-seed-status').filter({hasText:/Live metrics unavailable/}).waitFor();
    await label.getByText('Sprint · N/A',{exact:true}).waitFor();
    f.state.mode='ready';f.state.sprintCounts['refresh-b']='3 current sprints / iterations';
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await label.getByText('Sprint · 3 current sprints / iterations',{exact:true}).waitFor();
    assert.equal(await f.page.getByText('2 current sprints / iterations',{exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Dashboard sprint label follows the selected project when a previous read finishes late',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager');
  try {
    const label=f.page.locator('[data-testid="dashboard-sprint-label"]');
    f.state.sprintCounts['refresh-a']='1 current sprint / iteration';
    await f.refresh();await label.getByText('Sprint · 1 current sprint / iteration',{exact:true}).waitFor();
    f.state.sprintCounts['refresh-a']='2 current sprints / iterations';f.state.hold=true;
    const held=new Promise(resolve=>{f.state.onHold=resolve;});
    await f.refresh();await held;
    f.state.hold=false;f.state.sprintCounts['refresh-b']='3 current sprints / iterations';
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await label.getByText('Sprint · 3 current sprints / iterations',{exact:true}).waitFor();
    for(const release of f.state.releases.splice(0))release();
    await f.page.waitForTimeout(250);
    await label.getByText('Sprint · 3 current sprints / iterations',{exact:true}).waitFor();
    assert.equal(f.state.writes,0);
  } finally { for(const release of f.state.releases)release();await f.context.close(); }
});

test('Dashboard sprint label loads sprint support for a persona without a sprint-health card',async()=>{
  const f=await dashboardRefreshFixture('Developer');
  try {
    f.state.sprintCounts['refresh-a']='1 current sprint / iteration';
    await f.refresh();
    await f.page.locator('[data-testid="dashboard-sprint-label"]').getByText('Sprint · 1 current sprint / iteration',{exact:true}).waitFor();
    assert.ok(f.state.calls.some(call=>call.card_titles?.includes('Sprint Health') || call.card_instances?.some(card=>card.title==='Sprint Health')));
  } finally { await f.context.close(); }
});

test('Team sprint evidence actions show scoped live data without sample squads or blockers',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager');
  try {
    await f.page.getByRole('button',{name:'Review sprint blockers',exact:true}).first().click();
    const dialog=f.page.getByRole('dialog',{name:'Team sprint evidence',exact:true});
    await dialog.getByRole('heading',{name:/Sprint Health: 17/}).waitFor();
    await dialog.getByText('Blocked item details are unavailable for the selected sprint evidence.').waitFor();
    assert.doesNotMatch(await dialog.innerText(),/Platform Squad|API Squad|QA Squad|BL-01|8\.4 pts\/day/);
    await dialog.getByRole('button',{name:'Velocity',exact:true}).click();
    await dialog.getByRole('heading',{name:/Team Velocity: 17/}).waitFor();
    await dialog.getByRole('button',{name:'Capacity',exact:true}).click();
    await dialog.getByRole('heading',{name:/Team Capacity: 17/}).waitFor();
    await dialog.getByRole('button',{name:'Close',exact:true}).click();
    await f.page.getByRole('button',{name:'Velocity Report',exact:true}).first().click();
    await dialog.getByRole('heading',{name:/Team Velocity: 17/}).waitFor();
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Team sprint evidence removes blocked items on failed or changed project reads',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager');
  try {
    f.state.value='1';f.state.blocked={blocked_complete:true,blocked_total:1,blocked_items:[{id:'TEST-123',title:'Imported blocker'}]};
    await f.refresh();
    await f.page.getByRole('button',{name:'Review sprint blockers',exact:true}).first().click();
    const dialog=f.page.getByRole('dialog',{name:'Team sprint evidence',exact:true});
    await dialog.getByText('TEST-123 · Imported blocker',{exact:true}).waitFor();
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence',exact:true}).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByText('TEST-123 · Imported blocker',{exact:true}).count(),0);
    f.state.mode='ready';f.state.blocked=null;await dialog.getByRole('button',{name:'Refresh evidence',exact:true}).click();
    await dialog.getByText('Blocked item details are unavailable for the selected sprint evidence.').waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    assert.equal(await dialog.getByText('TEST-123 · Imported blocker',{exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Team sprint evidence shows bounded blocker details and rejects mismatched counts',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager');
  try {
    f.state.value='26';
    f.state.blocked={blocked_complete:false,blocked_total:26,blocked_items:Array.from({length:25},(_,i)=>({id:`TEST-${i}`,title:`Issue ${i}`}))};
    await f.refresh();
    await f.page.getByRole('button',{name:'Review sprint blockers',exact:true}).first().click();
    const dialog=f.page.getByRole('dialog',{name:'Team sprint evidence',exact:true});
    await dialog.getByText('TEST-0 · Issue 0',{exact:true}).waitFor();
    await dialog.getByText('Showing 25 of 26 blocked items.',{exact:true}).waitFor();
    f.state.value='27';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('Blocked item details are unavailable for the selected sprint evidence.').waitFor();
    assert.equal(await dialog.getByText('TEST-0 · Issue 0',{exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Insights Sprint Health opens scoped live evidence and closes on project switch',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager','project','insights');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Sprint Health',{exact:true})}).first();
    await card.getByRole('button',{name:'Review sprint evidence',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Team sprint evidence',exact:true});
    f.state.value='1';f.state.blocked={blocked_complete:true,blocked_total:1,blocked_items:[{id:'ISSUE-1',title:'Imported blocker'}]};
    await dialog.getByRole('button',{name:'Refresh evidence',exact:true}).click();
    await dialog.getByText('ISSUE-1 · Imported blocker',{exact:true}).waitFor();
    assert.ok(f.state.calls.at(-1).card_titles.includes('AI Suggestions'));
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence',exact:true}).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByText('ISSUE-1 · Imported blocker',{exact:true}).count(),0);
    f.state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence',exact:true}).click();
    await dialog.getByText('ISSUE-1 · Imported blocker',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Insights capacity and allocation actions show scoped evidence and recover after a failed refresh',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager','project','insights');
  try {
    for(const title of ['Squad Capacity','Engineer Allocation']){
      const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText(title,{exact:true})}).first();
      await card.getByRole('button',{name:'Review capacity and allocation',exact:true}).click();
      const dialog=f.page.getByRole('dialog',{name:'Team sprint evidence',exact:true});
      await dialog.getByText('Engineer allocation',{exact:true}).waitFor();
      await dialog.getByText('17 controlled refresh evidence',{exact:true}).first().waitFor();
      f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence',exact:true}).click();
      await dialog.getByRole('alert').waitFor();
      assert.equal(await dialog.getByText('17 controlled refresh evidence',{exact:true}).count(),0);
      f.state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence',exact:true}).click();
      await dialog.getByText('Engineer allocation',{exact:true}).waitFor();
      await dialog.getByRole('button',{name:'Close',exact:true}).click();
    }
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Squad Capacity',{exact:true})}).first();
    await card.getByRole('button',{name:'Review capacity and allocation',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Team sprint evidence',exact:true});
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Insights velocity history is scoped and clears on failed reads and project change',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager','project','insights');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Velocity Trends',{exact:true})}).first();
    await card.getByRole('button',{name:'Review velocity history',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Velocity Chart',exact:true});
    await dialog.getByText('No current sprint evidence is available.',{exact:true}).waitFor();
    f.state.velocity={unit:'SP',history_truncated:false,history:[{source:'jira',resource_id:'board-1',sprint_id:'sprint-1',team:'Test Board',name:'Test Sprint',completed_points:5,completed_at:'2026-11-10T10:00:00Z',boundary_basis:'actual close'}],current:{summary:'N/A',sprint_count:0,completed_items:0,carryover_count:0}};
    await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('Jira - Test Board / Test Sprint: 5 SP',{exact:true}).waitFor();
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByText('Jira - Test Board / Test Sprint: 5 SP',{exact:true}).count(),0);
    f.state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('Jira - Test Board / Test Sprint: 5 SP',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

for(const role of ['Eng Manager','Stakeholder'])test(`Delivery Status opens scoped sprint releases for ${role}`,async()=>{
  const f=await dashboardRefreshFixture(role,'project','insights');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Delivery Status',{exact:true})}).first();
    await card.getByRole('button',{name:'Review sprint releases',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Current Sprints',exact:true});
    await dialog.getByText('No sprint-to-release links have been saved.',{exact:true}).waitFor();
    assert.ok(f.state.calls.at(-1).card_titles.includes('Sprint / Release Orchestration') || f.state.calls.at(-1).card_instances.some(row=>row.title==='Sprint / Release Orchestration'));
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('alert').first().waitFor();
    f.state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('No sprint-to-release links have been saved.',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('SDLC cycle phases show selected history and clear on failure and scope changes',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager','project','insights');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('SDLC Cycle View',{exact:true})});
    await card.getByText('Dev · N/A',{exact:true}).waitFor();
    f.state.cycle=[{label:'Requirements',value:'N/A'},{label:'Development',value:'1.5m'},{label:'QA',value:'N/A'},{label:'Release',value:'N/A'},{label:'EGVT-2',value:'2.8m'}];
    await card.getByRole('button',{name:'Review cycle evidence',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Cycle time evidence',exact:true});
    await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('row',{name:'EGVT-2 2.8m'}).waitFor();
    await card.getByText('Dev · 1.5m',{exact:true}).waitFor();
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByText('EGVT-2',{exact:true}).count(),0);
    await card.getByText('Dev · N/A',{exact:true}).waitFor();
    f.state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('row',{name:'EGVT-2 2.8m'}).waitFor();
    f.state.cycle=null;
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    await card.getByText('Dev · N/A',{exact:true}).waitFor();
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('Pipeline Definitions shows scoped workflows and rejects unsafe links',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    const item=(i,url)=>({source_record_id:`record-${i}`,project_id:'refresh-a',workspace_id:'catalog-workspace',provider:'github_actions',name:`Workflow ${i}`,resource:'example/repo',repository:'example/repo',workflow_path:`.github/workflows/test${i}.yml`,metadata:'active',url});
    f.state.pipelineDefinitions['refresh-a']={metric:{value:'4',label:'pipeline definitions'},description:'Current definitions.',details:[],pipeline_definitions:{total:4,truncated:false,items:[item(1,'https://github.com/example/repo/actions/workflows/test1.yml'),item(2,'https://evil.example/example/repo/actions/workflows/test2.yml'),item(3,'https://github.com/example/repo/blob/main/.github/workflows/test3.yml'),item(4,null)]}};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Pipeline Definitions',{exact:true})});
    await card.getByText('Workflow 4',{exact:true}).waitFor();const links=card.getByRole('link',{name:'Open workflow'});assert.equal(await links.count(),2);const link=links.first();assert.equal(await link.getAttribute('href'),'https://github.com/example/repo/actions/workflows/test1.yml');assert.equal(await links.last().getAttribute('href'),'https://github.com/example/repo/blob/main/.github/workflows/test3.yml');
    const popupEvent=f.page.waitForEvent('popup');await link.click();const popup=await popupEvent;await popup.close();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());await card.getByText('No current pipeline inventory.',{exact:true}).waitFor();assert.equal(await card.getByText('Workflow 4',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Pipeline Definitions refuses foreign and incomplete evidence',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    f.state.pipelineDefinitions['refresh-a']={metric:{value:'2',label:'pipeline definitions'},details:[],pipeline_definitions:{total:2,truncated:false,items:[{source_record_id:'foreign',project_id:'another-project',workspace_id:'catalog-workspace',provider:'github_actions',name:'Foreign workflow',resource:'example/repo',repository:'example/repo',workflow_path:'.github/workflows/ci.yml',metadata:'active',url:'https://github.com/example/repo/blob/main/.github/workflows/ci.yml'}]}};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Pipeline Definitions',{exact:true})});
    await card.getByText('Definition details are unavailable; refresh the selected inventory.',{exact:true}).waitFor();assert.equal(await card.getByText('Foreign workflow',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Insights Drift Report uses its own instance when another card shares its title',async()=>{
  const f=await dashboardRefreshFixture('Stakeholder','project','insights');try{
    f.state.driftReports['refresh-a']={metric:{value:'2',label:'open RI conflicts'},description:'Two saved conflicts in this project.',details:[{label:'Saved conflict',value:'Scoped conflict evidence'}]};
    f.state.driftReports['refresh-b']={metric:{value:'N/A',label:'open RI conflicts'},description:'No saved conflicts are available.',details:[]};
    await f.page.reload();const card=f.page.locator('article.card[data-card-id="insights-drift-report"]');
    await card.getByText('2',{exact:true}).waitFor();await card.getByText('Scoped conflict evidence',{exact:true}).waitFor();
    assert.equal(await card.getByText('different evidence',{exact:true}).count(),0);
    assert.ok((await f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Drift Report',{exact:true})}).count())>1);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(el=>el.click());
    await card.getByText('No saved conflicts are available.',{exact:true}).waitFor();assert.equal(await card.getByText('Scoped conflict evidence',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

for (const title of ['Permission Matrix','RBAC Role Management']) test(`${title} opens the scoped read-only API role policy`,async()=>{
  const f=await dashboardRefreshFixture('Admin','project','admin');try{
    f.state.permissionMatrix['refresh-a']={metric:{value:'2',label:'guarded API actions'},details:[{label:'Permission: Review generated tests',value:'QA Engineer, Admin'},{label:'Permission: Manage workspace',value:'Admin'}]};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText(title,{exact:true})});
    const button=card.getByRole('button',{name:'Open Matrix',exact:true});await button.waitFor();await button.click();
    const dialog=f.page.getByRole('dialog',{name:'Current API role policy'});await dialog.getByRole('cell',{name:'QA Engineer, Admin',exact:true}).waitFor();
    await dialog.getByText(/not a completed permissions audit/).waitFor();assert.equal(f.state.writes,0);
    await f.page.keyboard.press('Escape');await dialog.waitFor({state:'detached'});assert.equal(await button.evaluate(el=>document.activeElement===el),true);
    await button.click();await dialog.waitFor();await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(el=>el.click());await dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByText('QA Engineer, Admin',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Permission Matrix does not open with incomplete policy evidence',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','admin');try{
    f.state.permissionMatrix['refresh-a']={metric:{value:'2',label:'guarded API actions'},details:[{label:'Permission: Review generated tests',value:'Admin'}]};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Permission Matrix',{exact:true})});
    const button=card.getByRole('button',{name:'Open Matrix',exact:true});await button.waitFor();assert.equal(await button.isDisabled(),true);
  }finally{await f.context.close();}
});

for(const title of ['Evidence Coverage','Unlinked Evidence','Review & Audit Coverage'])test(`${title} opens scoped project evidence with source availability`,async()=>{
  const f=await dashboardRefreshFixture('Admin','project','intelligence');
  const state={mode:'ready'};
  try{
    await f.context.route('**/api/projects/*/evidence',route=>{
      if(state.mode==='error')return route.fulfill({status:503,json:{detail:'Evidence unavailable'}});
      return route.fulfill({json:{project_id:state.mode==='wrong'?'foreign-project':'refresh-a',workspace_id:'catalog-workspace',artifacts_truncated:true,artifact_next_cursor:'upload-1',retry_after_seconds:null,
        artifacts:[{id:'upload-1',filename:'report.xml',format:'junit',links:[{}]}],
        provider_evidence:[{id:'provider-1',title:'Build run 42',resource_name:'fixture/repo',evidence_kind:'pipeline_run',status:'current',reason:null,links:[]}],
        provider_inventories:[{provider:'github',evidence_kind:'code_scanning',resource_id:'repo',resource_name:'fixture/repo',status:'unavailable',record_count:0,reason:'GitHub Code Scanning is unavailable'}]}});
    });
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText(title,{exact:true})});
    const open=card.getByRole('button',{name:'Review project evidence'});await open.click();
    const dialog=f.page.getByRole('dialog',{name:'Project evidence inventory'});
    await dialog.getByText(/report.xml · junit · 1 requirement link/).waitFor();
    await dialog.getByText(/Build run 42 · fixture\/repo/).waitFor();
    await dialog.getByText(/GitHub Code Scanning is unavailable/).waitFor();
    await dialog.getByText(/More uploaded evidence is available/).waitFor();
    state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('alert').getByText(/Evidence unavailable/).waitFor();assert.equal(await dialog.getByText(/report.xml/).count(),0);
    state.mode='wrong';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('alert').getByText('Evidence inventory did not match the selected project.').waitFor();
    assert.equal(await dialog.getByText(/report.xml/).count(),0);
    state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence'}).click();await dialog.getByText(/report.xml/).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(el=>el.click());await dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByText(/report.xml/).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Workspace evidence inventory asks for a project without making a scoped request',async()=>{
  const f=await dashboardRefreshFixture('Admin','workspace','intelligence');let reads=0;
  try{
    await f.context.route('**/api/projects/*/evidence',route=>{reads++;return route.abort();});
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Evidence Coverage',{exact:true})});
    await card.getByRole('button',{name:'Review project evidence'}).click();
    await f.page.getByRole('dialog',{name:'Project evidence inventory'}).getByText('Select one project to review its evidence inventory.').waitFor();
    assert.equal(reads,0);
  }finally{await f.context.close();}
});

test('Project evidence inventory automatically reloads after a pending sync',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','intelligence');let reads=0;
  try{
    await f.context.route('**/api/projects/*/evidence',route=>{
      reads++;const pending=reads===1;
      return route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',artifacts_truncated:false,artifact_next_cursor:null,retry_after_seconds:pending?1:null,artifacts:[],
        provider_evidence:pending?[]:[{id:'run',title:'Completed run',resource_name:'fixture/repo',evidence_kind:'pipeline_run',status:'current',reason:null,links:[]}],
        provider_inventories:[{provider:'github',evidence_kind:'pipeline_run',resource_id:'repo',resource_name:'fixture/repo',status:pending?'unavailable':'current',record_count:pending?0:1,reason:pending?'Import in progress':null}]}});
    });
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Evidence Coverage',{exact:true})});
    await card.getByRole('button',{name:'Review project evidence'}).click();const dialog=f.page.getByRole('dialog',{name:'Project evidence inventory'});
    await dialog.getByText(/Import in progress/).waitFor();await dialog.getByText(/Completed run/).waitFor();assert.equal(reads,2);
  }finally{await f.context.close();}
});

test('Project evidence inventory pages through all returned provider records',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','intelligence');
  try{
    await f.context.route('**/api/projects/*/evidence',route=>route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',artifacts_truncated:false,artifact_next_cursor:null,retry_after_seconds:null,artifacts:[],provider_inventories:[],
      provider_evidence:Array.from({length:101},(_,i)=>({id:`run-${i}`,title:`Run ${i}`,resource_name:'fixture/repo',evidence_kind:'pipeline_run',status:'current',reason:null,links:[]}))}}));
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Evidence Coverage',{exact:true})});
    await card.getByRole('button',{name:'Review project evidence'}).click();const dialog=f.page.getByRole('dialog',{name:'Project evidence inventory'});
    await dialog.getByText('Showing 1–100 of 101 returned provider records.').waitFor();assert.equal(await dialog.getByText(/^Run 100 ·/).count(),0);
    await dialog.getByRole('button',{name:'Next evidence'}).click();await dialog.getByText('Showing 101–101 of 101 returned provider records.').waitFor();await dialog.getByText(/^Run 100 ·/).waitFor();
    await dialog.getByRole('button',{name:'Previous evidence'}).click();await dialog.getByText(/^Run 0 ·/).waitFor();
  }finally{await f.context.close();}
});

test('Project evidence inventory pages through uploaded reports',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','intelligence');const cursors=[];
  try{
    await f.context.route('**/api/projects/*/evidence**',route=>{
      const cursor=new URL(route.request().url()).searchParams.get('before');cursors.push(cursor);
      return route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',artifacts_truncated:!cursor,artifact_next_cursor:cursor?null:'first-upload',retry_after_seconds:null,
        artifacts:[{id:cursor?'second-upload':'first-upload',filename:cursor?'older.xml':'newer.xml',format:'junit',links:[]}],provider_evidence:[],provider_inventories:[]}});
    });
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Evidence Coverage',{exact:true})});
    await card.getByRole('button',{name:'Review project evidence'}).click();const dialog=f.page.getByRole('dialog',{name:'Project evidence inventory'});
    await dialog.getByText(/newer.xml/).waitFor();await dialog.getByRole('button',{name:'Next uploads'}).click();
    await dialog.getByText(/older.xml/).waitFor();assert.equal(await dialog.getByText(/newer.xml/).count(),0);
    await dialog.getByRole('button',{name:'Previous uploads'}).click();await dialog.getByText(/newer.xml/).waitFor();assert.deepEqual(cursors,[null,'first-upload',null]);
  }finally{await f.context.close();}
});

test('Admin Audit Trail opens scoped evidence and closes when project changes',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','admin');
  try{
    f.state.platformEvidence['refresh-a']={'Audit Trail':{metric:{value:'7',label:'persisted project audit events'},details:[{label:'2026-11-15T08:00:00Z',value:'integration: sync completed'},{label:'Category: IAM events',value:'1'}]}};
    await f.page.reload();
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Audit Trail',{exact:true})});
    const button=card.getByRole('button',{name:'Review recent audit evidence'});
    await button.click();
    const dialog=f.page.getByRole('dialog',{name:'Audit evidence'});
    await dialog.getByRole('cell',{name:'integration: sync completed'}).waitFor();
    await dialog.getByText(/bounded sample, not the complete event history/).waitFor();
    assert.equal(await card.getByRole('button',{name:'Export unavailable'}).isDisabled(),true);
    await f.page.keyboard.press('Escape');await dialog.waitFor({state:'detached'});
    assert.equal(await button.evaluate(el=>document.activeElement===el),true);
    await button.click();await dialog.getByRole('cell',{name:'integration: sync completed'}).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(el=>el.click());
    await dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByText('integration: sync completed',{exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Admin Audit Trail rejects foreign project evidence',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','admin');
  try{
    await f.context.route('**/api/cards/live',async route=>{
      const body=route.request().postDataJSON();
      if(body.card_titles?.length===1 && body.card_titles[0]==='Audit Trail')return route.fulfill({json:{project_id:'other-project',workspace_id:'catalog-workspace',cards:[{title:'Audit Trail',metric:{value:'1',label:'audit events'},details:[{label:'2026-11-15',value:'foreign event'}]}]}});
      return route.fallback();
    });
    await f.page.getByRole('button',{name:'Review recent audit evidence'}).click();
    const dialog=f.page.getByRole('dialog',{name:'Audit evidence'});
    await dialog.getByRole('alert').getByText('Audit evidence did not match the selected scope.').waitFor();
    assert.equal(await dialog.getByText('foreign event').count(),0);
  }finally{await f.context.close();}
});

for(const mode of ['empty','unavailable','error'])test(`Admin Audit Trail handles ${mode} evidence without old rows`,async()=>{
  const f=await dashboardRefreshFixture('Admin','project','admin');
  try{
    f.state.platformEvidence['refresh-a']={'Audit Trail':{metric:{value:'1',label:'audit events'},details:[{label:'2026-11-15',value:'existing event'}]}};
    await f.page.reload();await f.page.getByRole('button',{name:'Review recent audit evidence'}).click();
    const dialog=f.page.getByRole('dialog',{name:'Audit evidence'});await dialog.getByText('existing event',{exact:true}).waitFor();
    if(mode==='error')f.state.mode='error';
    else f.state.platformEvidence['refresh-a']['Audit Trail']=mode==='empty'?{metric:{value:'0',label:'audit events'},details:[]}:{metric:{value:'N/A',label:'audit events'},description:'Audit source unavailable',details:[]};
    await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText(mode==='empty'?'No persisted audit events in the selected scope.':mode==='unavailable'?'Audit source unavailable':/Refresh inventory unavailable/).waitFor();
    assert.equal(await dialog.getByText('existing event',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Admin AI route actions open the shared configuration and refresh cards after saving',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','admin');
  const group={id:'opencode',title:'AI route',description:'Shared route',services:['RI'],fields:[{key:'model',label:'Model',secret:false,configured:true,source:'engos_vault',value:'test-model'},{key:'api_key',label:'API key',secret:true,configured:true,source:'engos_vault'}],setup_url:'',permissions:[],callback_urls:{},status:'ready_to_connect',version:1};
  let saved=0;
  try{
    await f.context.route('**/api/admin/platform-credentials**',async route=>{
      if(route.request().method()==='PUT'){saved++;const values=route.request().postDataJSON().values;assert.equal(values.model,'updated-model');assert.equal('api_key' in values,false);group.fields[0].value=values.model;}
      return route.fulfill({json:{groups:[group],runtime:[]}});
    });
    await f.page.reload();
    await f.page.getByRole('heading',{name:'AI route',exact:true}).waitFor();
    const engine=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('LLM & AI Engine',{exact:true})});
    await engine.getByRole('button',{name:'Configure shared route'}).click();
    assert.equal(await f.page.evaluate(()=>document.activeElement?.id),'platform-ai-route');
    const routing=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('LLM Model Routing',{exact:true})});
    await routing.getByRole('button',{name:'Configure shared route'}).click();
    assert.equal(await f.page.evaluate(()=>document.activeElement?.id),'platform-ai-route');
    assert.equal(await routing.getByRole('button',{name:'Edit',exact:true}).count(),0);
    const before=f.state.calls.length;
    const config=f.page.locator('article.pcc-card').filter({has:f.page.getByRole('heading',{name:'AI route',exact:true})});
    await config.getByLabel('Model').fill('updated-model');
    await Promise.all([f.page.waitForResponse(response=>response.url().endsWith('/api/cards/live') && response.request().method()==='POST'),config.getByRole('button',{name:'Save',exact:true}).click()]);
    await config.getByText(/Saved securely/).waitFor();
    assert.equal(saved,1);assert.ok(f.state.calls.length>before,'card data refreshed after route save');
  }finally{await f.context.close();}
});

test('Admin shared AI route reports platform access denial without granting access',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','admin');
  try{
    await f.context.route('**/api/admin/platform-credentials**',route=>route.fulfill({status:403,json:{detail:'Denied'}}));
    await f.page.reload();
    await f.page.getByRole('alert').filter({hasText:'platform-admin access'}).waitFor();
    const engine=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('LLM & AI Engine',{exact:true})});
    await engine.getByRole('button',{name:'Configure shared route'}).click();
    assert.equal(await f.page.evaluate(()=>document.activeElement?.id),'platform-credentials-title');
    assert.equal(await f.page.locator('article.pcc-card').count(),0);
  }finally{await f.context.close();}
});

test('Admin integration sync history reads project runs and clears on scope change',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','admin');try{
    f.state.syncHistory['refresh-a']=[{id:'run-1',provider:'github',status:'completed',records_seen:12,records_saved:10,error_code:null,started_at:'2026-11-15T12:00:00Z',completed_at:'2026-11-15T12:01:00Z'}];
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Integrations',{exact:true})});const button=card.getByRole('button',{name:'View sync history',exact:true});await button.click();
    const dialog=f.page.getByRole('dialog',{name:'Integration sync history'});await dialog.getByRole('rowheader',{name:'github'}).waitFor();await dialog.getByRole('cell',{name:'10 / 12'}).waitFor();
    assert.equal(f.state.writes,0);await f.page.keyboard.press('Escape');await dialog.waitFor({state:'detached'});assert.equal(await button.evaluate(el=>document.activeElement===el),true);
    await button.click();await dialog.getByRole('rowheader',{name:'github'}).waitFor();await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(el=>el.click());await dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByRole('rowheader',{name:'github'}).count(),0);
  }finally{await f.context.close();}
});

test('Admin platform evidence uses real scoped cards without sample health claims',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','dashboard');try{
    f.state.platformEvidence['refresh-a']={
      'Platform Health':{metric:{value:'Reachable',label:'API and database'},description:'API database probe only.',details:[]},
      'Workspace Overview':{metric:{value:'3',label:'projects'},description:'Saved workspace projects.',details:[]},
      'Workspace Members':{metric:{value:'5',label:'members'},description:'Saved memberships.',details:[{label:'Active members',value:'4'}]},
      'Integrations':{metric:{value:'1',label:'connected integrations'},description:'Current integration records.',details:[{label:'Azure DevOps',value:'Completed'}]}};
    await f.page.reload();await f.page.getByRole('button',{name:'Review platform evidence',exact:true}).click();const dialog=f.page.getByRole('dialog',{name:'Platform health evidence'});
    await dialog.getByText('API database probe only.',{exact:true}).waitFor();await dialog.getByText('Saved workspace projects.',{exact:true}).waitFor();
    assert.doesNotMatch(await dialog.innerText(),/All Systems Nominal|99\.98%|14 days ago/);
    await dialog.getByRole('button',{name:'Users',exact:true}).click();await dialog.getByText('Saved memberships.',{exact:true}).waitFor();await dialog.getByText('4',{exact:true}).waitFor();
    await dialog.getByRole('button',{name:'Integrations',exact:true}).click();await dialog.getByText('Azure DevOps',{exact:true}).waitFor();
    assert.equal(f.state.writes,0);await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(el=>el.click());await dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByText('Current integration records.',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Admin platform evidence clears old values if refresh fails',async()=>{
  const f=await dashboardRefreshFixture('Admin','project','dashboard');try{
    f.state.platformEvidence['refresh-a']={'Platform Health':{metric:{value:'Reachable',label:'API and database'},description:'Previously saved probe.',details:[]}};
    await f.page.reload();await f.page.getByRole('button',{name:'Review platform evidence'}).click();const dialog=f.page.getByRole('dialog',{name:'Platform health evidence'});await dialog.getByText('Previously saved probe.').waitFor();
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();await dialog.getByText('Live evidence is unavailable.').first().waitFor();
    assert.equal(await dialog.getByText('Previously saved probe.').count(),0);assert.doesNotMatch(await dialog.innerText(),/99\.98%|All Systems Nominal/);
  }finally{await f.context.close();}
});

test('Stakeholder Alignment reviews real sign-off evidence without simulated messages',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','project','dashboard');try{
    f.state.businessSignoffs['refresh-a']={metric:{value:'50%',label:'approved of requested sign-offs'},description:'Exact Business Sign-off requests for the latest release.',status_line:'Saved release approvals.',details:[{label:'Approved',value:'1'},{label:'Pending',value:'1'}]};
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Stakeholder Alignment',{exact:true})});
    await card.getByRole('button',{name:'Review sign-off evidence'}).click();const dialog=f.page.getByRole('dialog',{name:'Stakeholder alignment evidence'});
    await dialog.getByText('Exact Business Sign-off requests for the latest release.',{exact:true}).waitFor();await dialog.getByText('50% · approved of requested sign-offs',{exact:true}).waitFor();
    assert.doesNotMatch(await dialog.innerText(),/Sarah Chen|Marcus Lee|Reminder sent|Review scheduled/);assert.equal(await dialog.getByRole('textbox').count(),0);assert.equal(f.state.writes,0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(el=>el.click());await dialog.waitFor({state:'detached'});assert.equal(await f.page.getByText('Exact Business Sign-off requests for the latest release.',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Stakeholder Alignment reports unavailable sign-offs without inventing a roster',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','project','dashboard');try{
    f.state.businessSignoffs['refresh-a']={metric:{value:'N/A',label:'approved of requested sign-offs'},description:'No Business Sign-off requests are recorded.',details:[]};
    await f.page.getByRole('button',{name:'Review sign-off evidence'}).click();const dialog=f.page.getByRole('dialog',{name:'Stakeholder alignment evidence'});
    await dialog.getByText('No Business Sign-off requests are recorded.',{exact:true}).waitFor();await dialog.getByText(/Sending reminders and scheduling stakeholder reviews are not connected/).waitFor();
    assert.equal(await dialog.getByRole('table').count(),0);assert.equal(f.state.writes,0);
    await dialog.getByRole('button',{name:'Open release approvals'}).click();await f.page.getByRole('dialog',{name:'Approvals & decision record'}).waitFor();assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Stakeholder Alignment is available for a project without a demo template',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','project','dashboard');try{
    f.state.businessSignoffs['refresh-b']={metric:{value:'N/A',label:'approved of requested sign-offs'},description:'No sign-offs in this project.',details:[]};
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(el=>el.click());
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Stakeholder Alignment',{exact:true})});
    await card.getByRole('button',{name:'Review sign-off evidence'}).click();
    await f.page.getByRole('dialog',{name:'Stakeholder alignment evidence'}).getByText('No sign-offs in this project.',{exact:true}).waitFor();
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

for(const mode of ['denied','error','malformed','empty'])test(`Admin sync history clears old results on ${mode}`,async()=>{
  const f=await dashboardRefreshFixture('Admin','project','admin');try{
    f.state.syncHistory['refresh-a']=[{id:'run-1',provider:'github',status:'completed',records_seen:1,records_saved:1,error_code:null,started_at:null,completed_at:null}];
    await f.page.getByRole('button',{name:'View sync history'}).click();const dialog=f.page.getByRole('dialog',{name:'Integration sync history'});await dialog.getByRole('rowheader',{name:'github'}).waitFor();
    if(mode==='denied'||mode==='error') f.state.syncHistoryMode=mode;
    if(mode==='empty') f.state.syncHistory['refresh-a']=[];
    if(mode==='malformed') f.state.syncHistory['refresh-a']=[{id:'run-2',provider:'secret',status:'completed',records_seen:-1,records_saved:0,error_code:null,started_at:null,completed_at:null}];
    await dialog.getByRole('button',{name:'Refresh history'}).click();
    if(mode==='empty')await dialog.getByText('No saved sync runs for this project.').waitFor();else await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByRole('table').count(),0);assert.equal(await dialog.getByText('github',{exact:true}).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Incident Command renders scoped provider incidents and direct review links safely',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    f.state.incidents['refresh-a']={metric:{value:'1',label:'active incidents'},description:'Mapped current incidents only.',details:[{label:'Active incidents',value:'1'},{label:'Linked post-incident review coverage',value:'1 of 1 active incidents'}],incident_evidence:{total:1,truncated:false,review_coverage_known:true,items:[{id:'ENG-1',source_record_id:'incident-1',project_id:'refresh-a',workspace_id:'catalog-workspace',title:'Test incident',provider:'jira',state:'In Progress',url:'https://example.atlassian.net/browse/ENG-1',reviews:[{id:'ENG-2',source_record_id:'review-1',title:'Test review',provider:'jira',url:'https://example.atlassian.net/browse/ENG-2'},{id:'ENG-3',source_record_id:'review-2',title:'Untrusted review',provider:'jira',url:'https://evil.example/browse/ENG-3'}],reviews_truncated:false}]}};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Incident Command',{exact:true})});
    const incident=card.getByRole('link',{name:'ENG-1 · Test incident'});await incident.waitFor();assert.equal(await incident.getAttribute('href'),'https://example.atlassian.net/browse/ENG-1');assert.equal(await incident.getAttribute('rel'),'noopener noreferrer');
    assert.equal(await card.getByRole('link',{name:'ENG-2 · Test review'}).getAttribute('href'),'https://example.atlassian.net/browse/ENG-2');await card.getByText(/ENG-3 · Untrusted review · provider link unavailable/).waitFor();
    const popupEvent=f.page.waitForEvent('popup');await card.getByRole('link',{name:'ENG-2 · Test review'}).click();const popup=await popupEvent;await popup.close();
    assert.equal(await card.getByRole('button',{name:'Create Drift Ticket'}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());await card.getByText('Map incident and review types.',{exact:true}).waitFor();assert.equal(await card.getByText(/Test incident/).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Incident Command rejects foreign or inconsistent incident evidence',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    f.state.incidents['refresh-a']={metric:{value:'1',label:'active incidents'},description:'Scoped evidence.',details:[],incident_evidence:{total:1,truncated:false,review_coverage_known:true,items:[{id:'ENG-1',source_record_id:'foreign',project_id:'foreign-project',workspace_id:'catalog-workspace',title:'Foreign incident',provider:'jira',state:'Open',url:'https://example.atlassian.net/browse/ENG-1',reviews:[],reviews_truncated:false}]}};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Incident Command',{exact:true})});
    await card.getByText('Incident details are unavailable; refresh the selected inventory.',{exact:true}).waitFor();assert.equal(await card.getByText(/Foreign incident/).count(),0);
  }finally{await f.context.close();}
});

test('Release traceability reviews saved links without claiming a compliance package',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    f.state.traceMatrices['refresh-a']={metric:{value:'100%',label:'requirements linked'},status_line:'Current saved links',details:[{label:'Requirements',value:'1'},{label:'Requirements with criterion links',value:'1'},{label:'Requirement-to-criterion links',value:'1'}]};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Compliance Package · Traceability Chain',{exact:true})});
    await card.getByText(/Saved structural coverage · 100%/).waitFor();await card.getByText(/does not prove approval/).waitFor();await card.getByText('Package · N/A',{exact:true}).waitFor();
    assert.equal(await card.getByRole('button',{name:'Generate & Sign'}).count(),0);await card.getByRole('button',{name:'Export requirement summary'}).click();
    const dialog=f.page.getByRole('dialog',{name:'Freshness and coverage review'});await dialog.getByRole('heading',{name:'Scoped saved requirement'}).waitFor();await dialog.getByText(/do not constitute a compliance package/).waitFor();
    await dialog.getByRole('button',{name:'Export all saved requirements CSV'}).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());await dialog.waitFor({state:'detached'});
    await card.getByText(/Saved structural coverage · N\/A/).waitFor();assert.equal(await card.getByText(/100%/).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Release gate families show current scoped evaluations and clear on project switch',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    const scoped=(value,label,detail)=>({metric:{value,label:'evaluated gates'},status_line:`${value} for release A`,description:'Current configured evaluation.',details:[detail,{label:'Release reference',value:'release A'}],provenance:{project_id:'refresh-a',workspace_id:'catalog-workspace',record_count:1}});
    f.state.releaseGates['refresh-a']={'Promotion Gate Status':scoped('PASSED','promotion',{label:'Readiness threshold',value:'PASSED · 90% at least 80%'}),'Security Gate Status':scoped('NEEDS DATA','security',{label:'Security findings',value:'NEEDS DATA · no inventory'}),'Quality Gates':scoped('FAILED','quality',{label:'Quality threshold',value:'FAILED · 50% at least 80%'})};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Promotion Gate Status',{exact:true})});
    const promotion=card.getByLabel('Promotion gates'),security=card.getByLabel('Security gates'),quality=card.getByLabel('Quality gates');
    await promotion.getByText(/Readiness threshold · PASSED/).waitFor();await security.getByText(/Security findings · NEEDS DATA/).waitFor();await quality.getByText(/Quality threshold · FAILED/).waitFor();
    assert.equal(await promotion.getByText(/Security findings/).count(),0);assert.equal(await quality.getByText(/Readiness threshold/).count(),0);
    const actions=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Release Actions',{exact:true})});await actions.getByRole('button',{name:'Review gates'}).click();
    await f.page.getByRole('dialog').first().waitFor();await f.page.keyboard.press('Escape');
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());
    await promotion.getByText('No current configured gate evaluation.',{exact:true}).waitFor();assert.equal(await card.getByText(/Readiness threshold|Security findings|Quality threshold/).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Release Timeline reviews scoped records and safe provider links',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    const row=(id,provider,url)=>({source_record_id:`release-${id}`,project_id:'refresh-a',workspace_id:'catalog-workspace',provider,name:`Release ${id}`,status:'Unreleased',resource:'Test source',repository:provider==='github'?'example/repo':null,tag:provider==='github'?`v${id}`:null,url});
    f.state.releaseInventories['refresh-a']={metric:{value:'4',label:'synchronized release records'},description:'Current selected releases.',details:[],release_inventory:{total:4,truncated:false,items:[row(1,'github','https://github.com/example/repo/releases/tag/v1'),row(2,'github','https://evil.example/example/repo/releases/tag/v2'),row(3,'jira',null),row(4,'azure_devops',null)]}};
    await f.page.reload();const card=f.page.locator('article.card[data-card-id="release-provider-timeline"]');
    await card.getByText('Review synchronized releases',{exact:true}).click();await card.getByText('Release 4',{exact:true}).waitFor();
    const link=card.getByRole('link',{name:'Release 1'});assert.equal(await link.getAttribute('href'),'https://github.com/example/repo/releases/tag/v1');assert.equal(await card.getByRole('link',{name:'Release 2'}).count(),0);
    const popupEvent=f.page.waitForEvent('popup');await link.click();const popup=await popupEvent;await popup.close();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());await card.getByText('Review synchronized releases',{exact:true}).waitFor({state:'detached'});assert.equal(await card.getByText('Release 4',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Release Timeline withholds foreign release evidence',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    f.state.releaseInventories['refresh-a']={metric:{value:'1',label:'synchronized release records'},details:[],release_inventory:{total:1,truncated:false,items:[{source_record_id:'foreign',project_id:'other-project',workspace_id:'catalog-workspace',provider:'github',name:'Foreign release',status:'Published',resource:'other',repository:'other/repo',tag:'v1',url:'https://github.com/other/repo/releases/tag/v1'}]}};
    await f.page.reload();const card=f.page.locator('article.card[data-card-id="release-provider-timeline"]');
    await card.getByText('1 synchronized releases',{exact:true}).waitFor();assert.equal(await card.getByText('Review synchronized releases',{exact:true}).count(),0);assert.equal(await card.getByText('Foreign release',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Release Timeline shows scoped provider release plans and clears on project switch',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    f.state.releasePlans['refresh-a']={metric:{value:'1',label:'explicitly scheduled future releases'},description:'A provider planned date is not approval or deployment.',details:[{label:'Version 2099',value:'2099-04-10T00:00:00+00:00'}]};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Release Timeline',{exact:true})});
    await card.getByText('Version 2099',{exact:true}).waitFor();await card.getByText(/not approval or deployment/).waitFor();
    assert.equal(await card.getByRole('button',{name:'Plans · N/A'}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());
    await card.getByText(/No current provider release plan\./).waitFor();assert.equal(await card.getByText('Version 2099',{exact:true}).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Development Actions links only to scoped trusted failed runs and clears on project switch',async()=>{
  const f=await dashboardRefreshFixture('Developer','project','development');try{
    f.state.developmentActions['refresh-a']={metric:{value:'2',label:'failed runs'},description:'Selected failed runs.',items:[
      {title:'Failed scoped run',description:'Run 401',cta:'Review provider run',run_id:'401',provider_code:'github_actions',source_resource:'example/repo',url:'https://github.com/example/repo/actions/runs/401'},
      {title:'Mismatched run',description:'Run 402',cta:'Review provider run',run_id:'402',provider_code:'github_actions',source_resource:'example/repo',url:'https://github.com/other/repo/actions/runs/402'}]};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Development Actions',{exact:true})});
    const link=card.getByRole('link',{name:'Open failed run 401 in provider'});await link.waitFor();
    assert.equal(await link.getAttribute('href'),'https://github.com/example/repo/actions/runs/401');assert.equal(await link.getAttribute('rel'),'noopener noreferrer');
    await card.getByText('Provider link unavailable',{exact:true}).waitFor();assert.equal(await card.getByRole('link').count(),1);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());
    await card.getByText('No current run inventory.',{exact:true}).waitFor();assert.equal(await card.getByRole('link').count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Release workflow telemetry shows observed failure rate and clears it on project switch',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    f.state.workflow['refresh-a']={metric:{value:'4',label:'pipeline runs'},description:'Bounded selected observations.',details:[{label:'Passing runs',value:'2'},{label:'Failed runs',value:'1'},{label:'Cancelled runs',value:'1'},{label:'Observed failure rate',value:'33.3% · 1 failed of 3 decisive observed runs'}],workflow_runs:{total:4,truncated:false,items:['1','2','3','4'].map(id=>({source_record_id:`record-${id}`,id,title:`Run ${id}`,project:'FlowLine',provider:'github_actions',resource:'example/repo',status:'completed',result:id==='1'?'failure':'success',updated_at:'2026-11-15T00:00:00Z',source_resource:'example/repo',url:id==='1'?'https://github.com/example/repo/actions/runs/1':id==='2'?'https://evil.example/example/repo/actions/runs/2':null}))}};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Workflow Execution Telemetry',{exact:true})});
    await card.getByText(/33\.3% · 1 failed of 3 decisive observed runs/).waitFor();
    await card.getByText(/provider windows can be bounded/).waitFor();await card.getByText('Cost · N/A',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review observed runs'}).click();const dialog=f.page.getByRole('dialog',{name:'Workflow execution evidence'});
    await dialog.getByRole('cell',{name:/Run 1 · 1/}).waitFor();await dialog.getByText('failure',{exact:true}).waitFor();
    const link=dialog.getByRole('link',{name:'Open Run 1 run 1 in provider'});assert.equal(await link.getAttribute('href'),'https://github.com/example/repo/actions/runs/1');
    assert.equal(await dialog.getByRole('link',{name:'Open Run 2 run 2 in provider'}).count(),0);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    await card.getByText('Observed failure rate · N/A',{exact:true}).waitFor();
    assert.equal(await card.getByText(/33\.3%/).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Release workflow telemetry withholds an inconsistent run list',async()=>{
  const f=await dashboardRefreshFixture('Release Manager','project','release');try{
    f.state.workflow['refresh-a']={metric:{value:'2',label:'pipeline runs'},description:'Test evidence.',details:[{label:'Observed failure rate',value:'N/A · unknown outcome'}],workflow_runs:{total:2,truncated:false,items:[]}};
    await f.page.reload();const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Workflow Execution Telemetry',{exact:true})});
    await card.getByText(/N\/A · unknown outcome/).waitFor();await card.getByRole('button',{name:'Review observed runs'}).click();
    const dialog=f.page.getByRole('dialog',{name:'Workflow execution evidence'});await dialog.getByText(/run list does not match/).waitFor();
    assert.equal(await dialog.getByRole('table',{name:'Runs in the selected imported windows'}).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Insights drift dashboard reviews scoped stale tests without claiming organization-wide drift',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager','project','insights');try{
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Org-wide Drift Dashboard',{exact:true})});
    f.state.stale['refresh-a']={metric:{value:'1',label:'stale generated tests'},description:'Requirement source changed; implementation drift is not measured.',stale_case_evidence:{total:1,truncated:false,items:[{id:'case-a',title:'Scoped stale case',requirement:'Scoped requirement',criterion:'Current criterion',project:'FlowLine',source_session_id:null,source_fingerprint:'a'.repeat(64)}]}};
    await card.getByRole('button',{name:'Refresh evidence'}).click();
    await card.getByText('1 stale generated tests',{exact:false}).waitFor();
    await card.getByText(/does not measure organization-wide or implementation drift/).waitFor();
    assert.equal(await card.getByRole('button',{name:/Resolve Drifts|Bulk Fix/}).count(),0);
    await card.getByRole('button',{name:'Review stale tests'}).click();
    const dialog=f.page.getByRole('dialog',{name:'Stale test evidence'});
    await dialog.getByRole('cell',{name:'Scoped stale case',exact:true}).waitFor();
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();await dialog.getByRole('alert').first().waitFor();
    assert.equal(await dialog.getByRole('cell',{name:'Scoped stale case',exact:true}).count(),0);
    f.state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence'}).click();await dialog.getByRole('cell',{name:'Scoped stale case',exact:true}).waitFor();
    f.state.stale['refresh-a'].stale_case_evidence.total=2;
    await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText(/saved stale-test rows do not match/).waitFor();
    await card.getByText('N/A stale generated tests',{exact:false}).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});await card.getByText('N/A stale generated tests',{exact:false}).waitFor();
    assert.equal(await card.getByText('1 stale generated tests',{exact:false}).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Insights drift dashboard supports the selected workspace and rejects foreign evidence',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager','workspace','insights');try{
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Org-wide Drift Dashboard',{exact:true})});
    f.state.stale[null]={metric:{value:'0',label:'stale generated tests'},description:'Workspace requirement-source comparison.',stale_case_evidence:{total:0,truncated:false,items:[]}};
    await card.getByRole('button',{name:'Refresh evidence'}).click();await card.getByText('0 stale generated tests',{exact:false}).waitFor();
    await card.getByText('RI source drift · selected workspace',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review stale tests'}).click();const dialog=f.page.getByRole('dialog',{name:'Stale test evidence'});
    await dialog.getByText('No stale generated tests were found in the complete saved inventory.').waitFor();
    f.state.stale[null].provenance={project_id:null,workspace_id:'foreign-workspace',source:'controlled_fixture'};
    await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('No stale test evidence is available for this scope.').waitFor();
    await card.getByText('N/A stale generated tests',{exact:false}).waitFor();assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Insights drift Ask RI keeps scoped source evidence separate from organization-wide drift',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager','project','insights');try{
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Org-wide Drift Dashboard',{exact:true})});
    f.state.stale['refresh-a']={metric:{value:'1',label:'stale generated tests'},description:'Scoped source drift.',stale_case_evidence:{total:1,truncated:false,items:[{id:'case-a',title:'Scoped stale case',requirement:'Scoped requirement',criterion:'Current criterion',project:'FlowLine',source_session_id:null,source_fingerprint:'a'.repeat(64)}]}};
    await card.getByRole('button',{name:'Refresh evidence'}).click();await card.getByText('1 stale generated tests',{exact:false}).waitFor();
    await card.getByRole('button',{name:/Ask RI/}).click();const context=f.page.getByRole('region',{name:'Selected card context'});
    await context.waitFor();assert.match(await context.innerText(),/Organization-wide drift remains unavailable/);assert.match(await context.innerText(),/Scoped stale case/);
    await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());
    await card.getByText('N/A stale generated tests',{exact:false}).waitFor();await card.getByRole('button',{name:/Ask RI/}).click();
    await context.waitFor();assert.match(await context.innerText(),/Stale generated test list is unavailable or inconsistent/);assert.doesNotMatch(await context.innerText(),/Scoped stale case/);
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Value Realization shows scoped saved session activity without inventing ROI or adoption',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager','project','insights');try{
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Value Realization',{exact:true})});
    f.state.activity={metric:{value:'N/A',label:'ROI not measured'},description:'Saved requirement-session messages only; deleted messages and users are not captured.',details:[{label:'Saved user messages (30 days)',value:'7'},{label:'Saved RI replies (30 days)',value:'5'},{label:'Sessions with saved messages (30 days)',value:'2'}]};
    f.state.usage={metric:{value:'24',label:'provider-reported tokens'},description:'Usage records may include failed attempts.',details:[{label:'Recorded provider usage events',value:'3'}]};
    await card.getByRole('button',{name:'Refresh activity'}).click();
    await card.getByText('7',{exact:true}).waitFor();await card.getByText('5',{exact:true}).waitFor();
    await card.getByText('ROI not measured',{exact:true}).waitFor();assert.equal(await card.getByRole('button',{name:'Export ROI'}).count(),0);
    await card.getByRole('button',{name:'Review provider usage'}).click();const dialog=f.page.getByRole('dialog',{name:'AI route and usage'});
    await dialog.getByText('Recorded provider usage events',{exact:true}).waitFor();await dialog.getByText(/records may include failed attempts/i).first().waitFor();
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();await dialog.getByRole('alert').waitFor();
    assert.equal(await card.getByText('7',{exact:true}).count(),0);
    f.state.mode='ready';f.state.activity=null;await f.page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());await dialog.waitFor({state:'hidden'});
    assert.equal(await card.getByText('7',{exact:true}).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('AI Model Route displays scoped provider usage and clears stale evidence',async()=>{
  const f=await dashboardRefreshFixture('Eng Manager','project','insights');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('AI Model Route',{exact:true})});
    await card.getByRole('button',{name:'Route Details',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'AI route and usage',exact:true});
    f.state.route={metric:{value:'test-model',label:'configured model'},description:'Server route',details:[{label:'Provider',value:'Test provider'},{label:'Credential status',value:'Configured server-side'},{label:'Fallback',value:'N/A · no fallback is configured'}]};
    f.state.usage={metric:{value:'24',label:'provider-reported tokens'},description:'Recorded responses',details:[{label:'Total tokens',value:'24'},{label:'Provider-reported cost',value:'N/A · provider did not report cost'},{label:'Token counts reported',value:'1 of 1 responses'}]};
    await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('Test provider',{exact:true}).waitFor();
    await card.getByText('24',{exact:true}).waitFor();
    await card.getByText('N/A · provider did not report cost',{exact:true}).waitFor();
    await dialog.getByRole('button',{name:'Usage',exact:true}).click();
    await dialog.getByText('1 of 1 responses',{exact:true}).waitFor();
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByText('1 of 1 responses',{exact:true}).count(),0);
    f.state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('1 of 1 responses',{exact:true}).waitFor();
    f.state.route=null;f.state.usage=null;
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    assert.equal(await card.getByText('24',{exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

for(const [role,title] of [['Eng Manager','AI Cost Centre'],['Stakeholder','AI Budget']])
test(`${title} opens scoped AI usage and rejects stale reads`,async()=>{
  const f=await dashboardRefreshFixture(role,'project','insights');
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText(title,{exact:true})}).first();
    await card.getByRole('button',{name:'Review AI usage',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'AI route and usage',exact:true});
    f.state.usage={metric:{value:'24',label:'provider-reported tokens'},description:'Recorded responses',details:[{label:'Total tokens',value:'24'},{label:'Provider-reported cost',value:'N/A · provider did not report cost'}]};
    await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('N/A · provider did not report cost',{exact:true}).waitFor();
    await dialog.getByText('24 provider-reported tokens',{exact:true}).waitFor();
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByText('24 provider-reported tokens',{exact:true}).count(),0);
    f.state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('24 provider-reported tokens',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('QA Lead dashboard opens scoped usage evidence and clears it after project switch',async()=>{
  const f=await dashboardRefreshFixture('QA Lead');
  try {
    f.state.usage={metric:{value:'24',label:'provider-reported tokens'},description:'Recorded responses',details:[{label:'Total tokens',value:'24'},{label:'Provider-reported cost',value:'N/A · provider did not report cost'}]};
    await f.refresh();
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('AI Spend & Budget',{exact:true})});
    await card.getByRole('button',{name:'Review AI usage',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'AI route and usage',exact:true});
    await dialog.getByText('24 provider-reported tokens',{exact:true}).waitFor();
    await dialog.getByText('N/A · provider did not report cost',{exact:true}).waitFor();
    f.state.mode='error';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByText('24 provider-reported tokens',{exact:true}).count(),0);
    f.state.mode='ready';await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('24 provider-reported tokens',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Refresh fixture project B',exact:true}).evaluate(element=>element.click());
    await dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

for(const role of ['Developer','BA / PO','QA Engineer','QA Lead','SDET','Release Manager','DevSecOps','Eng Manager','Stakeholder','Admin','Super Admin'])for(const scope of ['project','workspace'])
test(`Dashboard refresh ${role} ${scope} updates cards and recovers from denied and failed reads`,async()=>{
  const f=await dashboardRefreshFixture(role,scope);
  try{
    const first=f.state.calls.length,health=f.state.health,sessions=f.state.sessions;
    f.state.value='29';await f.refresh();
    await f.metrics.filter({hasText:/^29$/}).first().waitFor();
    assert.ok(f.state.calls.length>first,'Refresh must request current card evidence');
    assert.ok(f.state.health>health,'Refresh must still check live health');
    if(sessions)assert.ok(f.state.sessions>sessions,'Refresh must still fetch scoped RI sessions');
    assert.equal(await f.metrics.filter({hasText:/^17$/}).count(),0);
    for(const mode of ['denied','error']){
      f.state.mode=mode;await f.refresh();
      await f.page.locator('.api-seed-status').filter({hasText:'Live metrics unavailable'}).waitFor();
      assert.equal(await f.metrics.filter({hasText:/^(17|29)$/}).count(),0);
      f.state.mode='ready';await f.refresh();await f.metrics.filter({hasText:/^29$/}).first().waitFor();
    }
    assert.ok(f.state.calls.every(body=>scope==='project'?body.project_id==='refresh-a':body.project_id===null&&body.workspace_id==='catalog-workspace'));
    assert.equal(f.state.writes,0);
  }finally{for(const release of f.state.releases)release();await f.context.close();}
});

for(const change of ['project B','workspace','persona','subject','environment','repeated refresh'])
test(`Dashboard refresh pending ${change} rejects old card evidence`,async()=>{
  const f=await dashboardRefreshFixture();
  try{
    const held=new Promise(resolve=>{f.state.onHold=resolve;});
    f.state.hold=true;f.state.value='83';await f.refresh();await held;
    await f.page.waitForFunction(()=>document.querySelector('.api-seed-status')?.textContent?.includes('Loading project metrics'));
    assert.ok(f.state.releases.length,'Hold the old refresh response before switching');
    assert.equal(await f.metrics.filter({hasText:/^17$/}).count(),0,'Old metric clears while loading');
    const sessions=f.state.sessions;
    f.state.hold=false;f.state.value='41';
    if(change==='repeated refresh')await f.refresh();
    else await f.page.getByRole('button',{name:`Refresh fixture ${change}`,exact:true}).click();
    await f.metrics.filter({hasText:/^41$/}).first().waitFor();
    for(const release of f.state.releases.splice(0))release();
    await f.page.waitForTimeout(100);
    assert.equal(await f.metrics.filter({hasText:/^(17|83)$/}).count(),0,'Late old response cannot overwrite the new scope');
    if(change==='project B')assert.equal(f.state.calls.at(-1).project_id,'refresh-b');
    if(change==='workspace')assert.equal(f.state.calls.at(-1).project_id,null);
    if(change==='persona')assert.equal(f.state.calls.at(-1).role,'Developer');
    if(change==='subject')assert.ok(f.state.sessions>sessions,'Saved sessions must also reload for a changed authenticated subject');
    assert.equal(f.state.writes,0);
  }finally{for(const release of f.state.releases)release();await f.context.close();}
});

test('Dashboard refresh pending subject drops late saved sessions',async()=>{
  const f=await dashboardRefreshFixture();
  try{
    const held=new Promise(resolve=>{f.state.onSessionHold=resolve;});
    f.state.holdSessions=true;await f.refresh();await held;
    f.state.holdSessions=false;
    const read=new Promise(resolve=>{f.state.onSessionRead=resolve;});
    await f.page.getByRole('button',{name:'Refresh fixture subject',exact:true}).click();await read;
    await f.page.getByText('No persisted RI sessions are available yet.',{exact:true}).waitFor();
    const settled=new Promise(resolve=>{f.state.onSessionSettled=resolve;});
    f.state.releaseSession();await settled;
    await f.page.evaluate(()=>new Promise(requestAnimationFrame));
    assert.equal(await f.page.getByText('Old subject saved session',{exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  }finally{f.state.releaseSession?.();await f.context.close();}
});

for(const role of ['Admin','Super Admin'])for(const scope of ['project','workspace'])for(const mode of ['healthy','degraded','unavailable','denied'])
test(`System Status ${role} ${scope} renders ${mode} probe details without stale health`,async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  const state={mode,writes:0,calls:[]};
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role,projects:[{id:'status-project',slug:'status-project',name:'FlowLine',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=req.postDataJSON();state.calls.push(body);
      if(state.mode==='denied')return route.fulfill({status:403,json:{detail:'Scope is not authorized'}});
      const available=state.mode!=='unavailable';
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(row=>({...row,card_instance_id:row.id,
        metric:{value:row.title==='System Status'&&available?(state.mode==='healthy'?'Healthy':'Degraded'):'N/A',label:state.mode==='healthy'?'API + PostgreSQL + Redis reachable':'API + PostgreSQL reachable; Redis queue/cache unavailable'},
        details:row.title==='System Status'&&available?[
          {label:'API health',value:'Reachable'},{label:'Database health',value:'SELECT 1 passed'},
          {label:'Redis queue/cache',value:state.mode==='healthy'?'PING passed':'Unavailable'},
          {label:'Integration sync',value:'N/A'},{label:'Usage telemetry',value:'N/A'}]:[],
        description:available?'API, database and configured Redis probe only':'The database query could not be verified',
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id,source:'request_service_health_probe'}}))}});
    }
    if(req.method()!=='GET')state.writes++;
    if(url.pathname==='/api/ri/sessions')return route.fulfill({json:[]});
    return route.fulfill({status:503,json:{detail:'No unrelated source configured in fixture'}});
  });
  try{
    const query=new URLSearchParams({view:'catalog-audit',role,section:'dashboard','project-name':scope==='workspace'?'All Projects':'FlowLine'});
    await page.goto(`${origin}/?${query}#/dashboard${scope==='project'?'/status-project':''}`);
    const card=page.locator('article.card').filter({has:page.getByText('System Status',{exact:true})});
    await card.waitFor();
    if(mode==='denied')await page.locator('.api-seed-status').filter({hasText:'Live metrics unavailable'}).waitFor();
    else await page.locator('.api-seed-status').filter({hasText:/mapped API data|mapped source-health data/}).waitFor();
    const text=await card.innerText();
    assert.equal(await card.locator('.metric-row').evaluate(el=>el.scrollWidth<=el.clientWidth+1),true,'System Status health summary must fit its card width');
    assert.match(text,/Integration sync\s+N\/A/);assert.match(text,/Usage telemetry\s+N\/A/);
    if(['healthy','degraded'].includes(mode)){
      assert.match(text,/API health\s+Reachable/);assert.match(text,/Database health\s+SELECT 1 passed/);
      assert.match(text,mode==='healthy'?/Redis queue\/cache\s+PING passed/:/Redis queue\/cache\s+Unavailable/);
    }else{assert.match(text,/API health\s+N\/A/);assert.match(text,/Database health\s+N\/A/);assert.doesNotMatch(text,/Reachable|SELECT 1 passed|PING passed|Healthy/);}
    assert.ok(state.calls.some(body=>scope==='project'?body.project_id==='status-project':body.project_id===null&&body.workspace_id==='catalog-workspace'));
    if(mode==='healthy'){
      state.mode='denied';await page.reload();
      await page.locator('.api-seed-status').filter({hasText:'Live metrics unavailable'}).waitFor();
      const refreshed=await page.locator('article.card').filter({has:page.getByText('System Status',{exact:true})}).innerText();
      assert.doesNotMatch(refreshed,/Reachable|SELECT 1 passed|PING passed|Healthy/);
    }
    assert.equal(state.writes,0);
  }finally{await context.close();}
});

for(const role of ['Developer','DevSecOps','Admin','Super Admin'])for(const scope of ['project','workspace'])for(const mode of ['zero','findings','unknown','missing','denied','error'])
test(`Policy Findings ${role} ${scope} preserves ${mode} source details and clears stale values`,async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  const state={mode,writes:0,calls:[]},stamp='2026-10-27T04:00:00+00:00';
  const unknown='N/A - 2 open alerts have unmapped severity';
  const untrusted='N/A - SARIF upload time is not a trusted scan time';
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role,projects:[{id:'findings-project',slug:'findings-project',name:'FlowLine',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=req.postDataJSON();state.calls.push(body);
      if(['denied','error'].includes(state.mode))return route.fulfill({status:state.mode==='denied'?403:503,json:{detail:'Finding inventory unavailable for this request'}});
      const available=state.mode!=='missing',values=state.mode==='zero'?['0','0','0']:state.mode==='unknown'?[unknown,unknown,unknown]:['1','2','3'];
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(row=>({...row,card_instance_id:row.id,
        metric:{value:row.title==='Policy Findings'&&available?(state.mode==='zero'?'0':state.mode==='unknown'?'2':'6'):'N/A',label:'open findings in selected complete inventory'},
        details:row.title==='Policy Findings'&&available?[
          ...['Critical findings','High findings','Medium / low findings'].map((label,i)=>({label,value:values[i]})),
          {label:'Latest scan observed',value:state.mode==='unknown'?untrusted:stamp}]:[],
        description:available?'Current selected source evidence; no general compliance verdict':'No complete selected finding inventory',
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id,source:'selected_security_inventory'}}))}});
    }
    if(req.method()!=='GET')state.writes++;
    if(url.pathname==='/api/ri/sessions')return route.fulfill({json:[]});
    return route.fulfill({status:503,json:{detail:'No unrelated inventory supplied'}});
  });
  const readCard=()=>page.locator('article.card').filter({has:page.getByText('Policy Findings',{exact:true})});
  try{
    const query=new URLSearchParams({view:'catalog-audit',role,section:'dashboard','project-name':scope==='workspace'?'All Projects':'FlowLine'});
    await page.goto(`${origin}/?${query}#/dashboard${scope==='project'?'/findings-project':''}`);
    await readCard().waitFor();
    await page.locator('.api-seed-status').filter({hasText:['denied','error'].includes(mode)?'Live metrics unavailable':/mapped API data|mapped source-health data/}).waitFor();
    const rows=await readCard().locator('.line-item').evaluateAll(rows=>Object.fromEntries(rows.map(row=>[row.children[0].textContent,row.children[1].textContent])));
    const expected=mode==='zero'?['0','0','0']:mode==='findings'?['1','2','3']:mode==='unknown'?[unknown,unknown,unknown]:['N/A','N/A','N/A'];
    assert.deepEqual(['Critical findings','High findings','Medium / low findings'].map(label=>rows[label]),expected);
    assert.equal(rows['Latest scan observed'],mode==='unknown'?untrusted:['zero','findings'].includes(mode)?stamp:'N/A');
    assert.ok(!Object.hasOwn(rows,'Last scan'));
    assert.equal(await readCard().locator('.line-item').evaluateAll(rows=>rows.every(row=>row.scrollWidth<=row.clientWidth+1)),true,'Finding counts, reasons and timestamps must fit the card');
    assert.ok(state.calls.some(body=>scope==='project'?body.project_id==='findings-project':body.project_id===null&&body.workspace_id==='catalog-workspace'));
    if(mode==='findings'){
      state.mode='denied';await page.reload();await page.locator('.api-seed-status').filter({hasText:'Live metrics unavailable'}).waitFor();
      const cleared=await readCard().locator('.line-item').evaluateAll(rows=>rows.map(row=>row.children[1].textContent));
      assert.deepEqual(cleared,['N/A','N/A','N/A','N/A']);
    }
    assert.equal(state.writes,0);
  }finally{await context.close();}
});

async function riHistoryFixture(mode='ready',entry='View Full Log',hold=null){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const stamp='2026-10-25T10:00:00+00:00';
  const rows=Array.from({length:mode==='paged'?53:mode==='empty'?0:2},(_,i)=>({id:`session-${i}`,title:`Recorded RI ${i}`,project_id:'browser-fixture',
    project_name:'Browser fixture',workspace_id:'workspace-fixture',status:i===1?'archived':'active',requirement_id:`requirement-${i}`,
    created_at:stamp,updated_at:stamp,message_count:i===0?3:0,analysis_run_count:mode==='paged'?55:i===0?2:0}));
  const state={writes:0,hold,release:()=>{},notify:()=>{}};
  const held=new Promise(resolve=>{state.notify=resolve;});
  const delay=async kind=>{if(state.hold===kind){state.notify();await new Promise(resolve=>{state.release=resolve;});}};
  await context.route('**/api/**',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname;
    if(path.endsWith('/cards/live')){const body=request.postDataJSON();return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,
      cards:(body.card_instances||[]).map(row=>({...row,card_instance_id:row.id,metric:{value:String(row.title==='Active Sessions'?rows.filter(s=>s.status==='active').length:rows.length),label:'RI sessions'},ri_sessions:[],details:[],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}});}
    if(request.method()!=='GET')state.writes++;
    const match=path.match(/\/api\/(projects|workspaces)\/([^/]+)\/ri-session-history(?:\/([^/]+))?(?:\/(activity))?$/);
    if(!match)return route.fulfill({json:{providers:[],connections:[],actions:[]}});
    const root={workspace_id:mode==='wrong'?'foreign-workspace':'workspace-fixture',workspace_name:'Fixture workspace',project_id:match[1]==='projects'?match[2]:null,scope_name:'Browser fixture',read_only:true};
    if(mode==='error')return route.fulfill({status:503,json:{detail:'RI session inventory unavailable'}});
    if(match[4]){
      await delay('activity');const section=url.searchParams.get('section')||'analysis';
      const items=Array.from({length:mode==='paged'?55:2},(_,i)=>section==='analysis'?{id:`activity-${i}`,status:i===1?'failed':'completed',created_at:stamp,completed_at:stamp}
        :{id:`activity-${i}`,action:'ri.analysis.completed',actor_name:'Recorded actor',entity_type:'analysis_run',entity_id:`run-${i}`,created_at:stamp});
      const start=url.searchParams.has('before')?50:0;
      return route.fulfill({json:{...root,session_id:mode==='wrong-activity'?'other-session':match[3],section,total:items.length,items:items.slice(start,start+50),next_cursor:items.length>50&&!start?items[49].id:null}});
    }
    if(match[3]){
      await delay('detail');const row=rows.find(row=>row.id===match[3])||rows[0];
      return route.fulfill({json:{...root,session:{...row,project_id:mode==='wrong-detail'?'foreign-project':row.project_id},requirement:{id:row.requirement_id,title:'Recorded requirement',status:'draft'}}});
    }
    await delay('inventory');const filter=url.searchParams.get('state')||'all',filtered=filter==='active'?rows.filter(row=>row.status==='active'):rows;
    const start=url.searchParams.has('before')?50:0;
    return route.fulfill({json:{...root,state:filter,total:mode==='invalid'?-1:rows.length,active_total:rows.filter(row=>row.status==='active').length,
      filtered_total:filtered.length,sessions:filtered.slice(start,start+50),next_cursor:filtered.length>50&&!start?filtered[49].id:null}});
  });
  await page.goto(`${origin}/?view=development&reports=1&ri-history=1`);
  await page.getByRole('button',{name:entry,exact:true}).last().click();
  const dialog=page.getByRole('dialog',{name:'RI session history'});await dialog.waitFor();
  if(hold==='inventory')await held;
  if(hold!=='inventory')await dialog.getByRole('button',{name:'Refresh session history',exact:true}).waitFor({state:'visible'});
  return {context,page,dialog,state};
}
test('RI session history opens both native card actions with recorded totals and no sample agents',async()=>{
  for(const entry of ['View Full Log','View All Sessions']){
    const f=await riHistoryFixture('ready',entry);
    try{
      await f.dialog.getByText('2 saved sessions; 1 with saved active status. Counts cover the full scope; the list is paginated.',{exact:true}).waitFor();
      await f.dialog.getByRole('button',{name:'Inspect Recorded RI 0',exact:true}).click();
      await f.dialog.getByRole('heading',{name:'Recorded RI 0',exact:true}).waitFor();
      await f.page.waitForFunction(()=>document.activeElement?.getAttribute('aria-label')==='Recorded RI session detail');
      assert.equal(await f.dialog.getByRole('article',{name:'Recorded RI session detail'}).evaluate(el=>el===document.activeElement),true);
      await f.dialog.getByText('2 recorded analysis runs; 2 loaded.',{exact:true}).waitFor();
      await f.dialog.getByLabel('Recorded activity',{exact:true}).selectOption('audit');
      await f.dialog.getByText('2 recorded audit events; 2 loaded.',{exact:true}).waitFor();
      assert.ok(!(await f.dialog.innerText()).includes('Claude Sonnet'));assert.equal(f.state.writes,0);
      assert.equal(await f.page.getByText(/This card is preview-only/).count(),0);
    }finally{await f.context.close();}
  }
});
test('RI session history pages inventories and activity while summary totals remain complete',async()=>{
  const f=await riHistoryFixture('paged');
  try{
    await f.dialog.getByText('50 of 53 RI sessions loaded',{exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Load older RI sessions',exact:true}).click();
    await f.dialog.getByText('53 of 53 RI sessions loaded',{exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Inspect Recorded RI 52',exact:true}).click();
    await f.dialog.getByText('55 recorded analysis runs; 50 loaded.',{exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Load older session activity',exact:true}).click();
    await f.dialog.getByText('55 recorded analysis runs; 55 loaded.',{exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Session summary',exact:true}).click();
    await f.dialog.getByText('Not measured by this session inventory.',{exact:true}).waitFor();assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
test('RI session history reopens the selected saved requirement workspace without model calls',async()=>{
  const f=await riHistoryFixture();
  try{
    await f.dialog.getByRole('button',{name:'Inspect Recorded RI 0',exact:true}).click();
    await f.dialog.getByRole('button',{name:'Open saved RI workspace',exact:true}).click();
    await f.dialog.waitFor({state:'detached'});
    const scope=await f.page.getByLabel('RI history selected scope').innerText();
    assert.match(scope,/"session":"session-0"/);assert.match(scope,/"project":"browser-fixture"/);assert.match(scope,/"view":"intelligence"/);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
for(const mode of ['empty','error','wrong','invalid','wrong-detail','wrong-activity'])test(`RI session history handles ${mode} without sample or foreign data`,async()=>{
  const f=await riHistoryFixture(mode);
  try{
    if(mode==='empty')await f.dialog.getByText('No RI sessions in this scope.',{exact:true}).waitFor();
    else if(['wrong-detail','wrong-activity'].includes(mode)){await f.dialog.getByRole('button',{name:'Inspect Recorded RI 0',exact:true}).click();await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Recorded RI 0',exact:true}).count(),0);}
    else await f.dialog.getByRole('alert').waitFor();
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
for(const button of ['Select Project B','Select workspace','Change persona','Change account','Change environment','Change report subject','Change report authentication'])
  for(const pending of ['inventory','detail','activity'])test(`RI session history rejects pending ${pending} after ${button}`,async()=>{
    const f=await riHistoryFixture('ready','View Full Log',pending==='inventory'?'inventory':null);
    try{
      if(pending!=='inventory'){
        await f.dialog.getByRole('button',{name:'Inspect Recorded RI 0',exact:true}).waitFor();
        const started=new Promise(resolve=>{f.state.notify=resolve;});f.state.hold=pending;
        await f.dialog.getByRole('button',{name:'Inspect Recorded RI 0',exact:true}).click();await started;
      }
      await f.page.getByRole('button',{name:button,exact:true}).evaluate(el=>el.click());
      await f.dialog.waitFor({state:'detached'});f.state.release();await f.page.waitForTimeout(100);
      assert.equal(await f.dialog.count(),0);assert.equal(await f.page.getByRole('heading',{name:'Recorded RI 0',exact:true}).count(),0);assert.equal(f.state.writes,0);
    }finally{f.state.release();await f.context.close();}
  });

async function executiveReportFixture(mode='ready',entry='Evidence reports') {
  const context=await browser.newContext({acceptDownloads:true}),page=await context.newPage();
  page.setDefaultTimeout(5000);
  const reportId='11111111-1111-4111-8111-111111111111',scheduleId='22222222-2222-4222-8222-222222222222';
  const state={mode,writes:[],downloads:0,hold:null,release:()=>{},notify:()=>{},reports:[],schedules:[]};
  const stamp='2026-10-25T09:32:03+00:00';
  const makeReport=(projectId='browser-fixture',title='Saved Report A',note='Original scoped report note')=>{
    const sections=Array.from({length:12},(_,index)=>({title:`Evidence ${index}`,value:index===0?'0':index===2?'99.9%':'N/A',label:'observed',
      available:index===0||index===2,description:'Source-backed observation',reason:index===0||index===2?'':'Source unavailable',metric_id:'observed',
      details:[],additional_details:0,provenance:{source:'fixture_source',formula:'observed source count'}}));
    const report={id:reportId,workspace_id:'workspace-fixture',project_id:projectId,title,created_at:stamp,fingerprint:'a'.repeat(64),
      scope_name:projectId?'Browser fixture':'Fixture workspace - All Projects',measured_sections:2,total_sections:12,schedule_id:null,scheduled_for:null};
    return {...report,snapshot:{version:'evidence-summary-v1',workspace_id:report.workspace_id,project_id:projectId,scope_name:report.scope_name,
      project_slug:projectId,workspace_name:'Fixture workspace',started_at:stamp,captured_at:stamp,created_by_name:'Fixture manager',title,note,
      measured_sections:2,total_sections:12,sections,measurement_limit:'Saved observations; missing data remains unavailable. Not a forecast or approval.'}};
  };
  if(mode!=='empty')state.reports=[makeReport()];
  const hold=async(kind)=>{if(state.hold===kind){state.notify();await new Promise(resolve=>{state.release=resolve;});}};
  page.on('download',()=>state.downloads++);
  await context.route('**/api/**',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname;
    if(path.endsWith('/cards/live')){
      const body=request.postDataJSON();return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,
        cards:(body.card_instances??[]).map(item=>({...item,card_instance_id:item.id,metric:{value:item.title==='Executive Summary'?String(state.reports.length):'N/A',label:'saved evidence summaries'},
          description:'Scoped source evidence',details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}});
    }
    const match=path.match(/\/api\/(projects|workspaces)\/([^/]+)\/(executive-reports|report-schedules)(?:\/([^/]+))?(?:\/(pdf|status))?$/);
    if(!match)return route.fulfill({json:{actions:[],assignees:[]}});
    const projectId=match[1]==='projects'?decodeURIComponent(match[2]):null;
    const root={workspace_id:'workspace-fixture',project_id:projectId,can_manage:state.mode!=='readonly'};
    if(state.mode==='error')return route.fulfill({status:503,json:{detail:'Report store unavailable'}});
    if(request.method()!=='GET')state.writes.push({path,body:request.postDataJSON()});
    if(match[3]==='report-schedules'){
      if(request.method()==='GET')return route.fulfill({json:{...root,schedules:state.schedules,truncated:false}});
      const body=request.postDataJSON();
      if(match[5]==='status')state.schedules=state.schedules.map(row=>({...row,status:body.status,version:row.version+1}));
      else state.schedules=[{...body,id:scheduleId,workspace_id:root.workspace_id,project_id:projectId,scope_name:'Browser fixture',
        status:'active',version:body.version?body.version+1:1,last_run_at:null,retry_after:null,last_error:null}];
      return route.fulfill({status:request.method()==='POST'?201:200,json:state.schedules[0]});
    }
    if(match[5]==='pdf'){
      await hold('pdf');return route.fulfill({contentType:'application/pdf',body:'%PDF-1.7\nFixture-only download response.'});
    }
    if(request.method()==='POST'){
      await hold('write');const body=request.postDataJSON();const report=makeReport(projectId,body.title,body.note);
      state.reports=[report];return route.fulfill({status:201,json:report});
    }
    if(match[4]){
      await hold('read');const report=structuredClone(state.reports[0]);
      if(state.mode==='wrong')report.project_id='foreign-project';
      if(state.mode==='invalid')report.snapshot.measured_sections=12;
      return route.fulfill({json:report});
    }
    return route.fulfill({json:{...root,reports:state.reports,total:state.reports.length,next_cursor:null}});
  });
  await page.goto(`${origin}/?view=${entry==='Board Report dashboard'?'report-dashboard':'insights'}&reports=1`);
  if(entry==='Evidence reports')await page.getByRole('button',{name:entry,exact:true}).click();
  else if(entry==='Board Report dashboard')await page.getByRole('button',{name:'View evidence reports',exact:true}).click();
  else await page.getByRole('article').filter({has:page.locator('.card-title').getByText('Executive Summary',{exact:true})}).last().getByRole('button',{name:entry,exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'Executive evidence reports'});
  await dialog.waitFor();
  if(mode==='error')await dialog.getByRole('alert').waitFor();
  else await dialog.getByText(/saved reports in this scope/).waitFor();
  return {context,page,state,dialog,reportId,makeReport};
}

test('Sprint QA Gate shows scoped sprint context without a gate verdict',async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);let writes=0;
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'QA Engineer',projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(),first=body.project_id==='refresh-a';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:'N/A',label:'sprint QA gate'},description:'Sprint-bound QA policy and evidence are required.',status_line:'Sprint context only',details:row.title==='Sprint QA Gate'?(first?[{label:'Current sprint',value:'jira · Fixture sprint'},{label:'Blocked unfinished work',value:'1'}]:[{label:'Sprint evidence',value:'N/A · no current sprint'}]):[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances??[]).map(card),...(body.card_titles??[]).filter(title=>!(body.card_instances??[]).some(row=>row.title===title)).map(title=>card({title}))]}});
    }
    if(request.method()!=='GET')writes++;
    return route.fulfill({status:503,json:{detail:'Unavailable'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=QA+Engineer&section=dashboard&project-name=FlowLine&refresh-controls=1#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Sprint QA Gate',{exact:true})});
    await card.getByText('jira · Fixture sprint',{exact:true}).waitFor();
    await card.getByText('Blocked unfinished work',{exact:true}).waitFor();
    assert.match(await card.innerText(),/N\/A/);
    assert.equal(await card.getByRole('button',{name:'Review separate release gates'}).count(),1);
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await card.getByText('N/A · no current sprint',{exact:true}).waitFor();
    assert.equal(await card.getByText('jira · Fixture sprint',{exact:true}).count(),0);
    assert.equal(writes,0);
  } finally {await context.close();}
});

test('Recent Executions shows scoped run evidence and opens test history',async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);let writes=0;
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'QA Engineer',projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(),first=body.project_id==='refresh-a';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:first?'2':'N/A',label:'completed test runs'},description:first?'Current selected test runs.':'No current test runs.',status_line:first?'Selected inventory':'Evidence unavailable',details:first&&row.title==='Recent Executions'?[{label:'Recent run 1 · Fixture CI',value:'github_actions · passed 8 · failed 1'},{label:'Recent run 2 · Fixture prior',value:'github_actions · passed 7 · failed 2'}]:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances??[]).map(card),...(body.card_titles??[]).filter(title=>!(body.card_instances??[]).some(row=>row.title===title)).map(title=>card({title}))]}});
    }
    if(request.method()!=='GET')writes++;
    return route.fulfill({status:503,json:{detail:'Unavailable'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=QA+Engineer&section=dashboard&project-name=FlowLine&refresh-controls=1#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Recent Executions',{exact:true})});
    await card.getByText('Recent run 1 · Fixture CI',{exact:true}).waitFor();
    await card.getByText('Recent run 2 · Fixture prior',{exact:true}).waitFor();
    assert.doesNotMatch(await card.innerText(),/No second execution record|Self-healed/);
    await card.getByRole('button',{name:'View test history'}).click();
    await page.getByRole('dialog',{name:'Test run history'}).getByRole('button',{name:'Refresh evidence'}).waitFor();
    await page.getByRole('dialog',{name:'Test run history'}).getByText('Recent run 2 · Fixture prior',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await page.getByRole('dialog',{name:'Test run history'}).waitFor({state:'detached'});
    await card.getByText('No current test runs.',{exact:true}).waitFor();
    assert.equal(await card.getByText('Recent run 1 · Fixture CI',{exact:true}).count(),0);
    assert.equal(writes,0);
  } finally {await context.close();}
});

test('Release dashboard shows scoped promotion evaluations and reported environment health',async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);let writes=0;
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Release Manager',projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(),first=body.project_id==='refresh-a';
      const evidence={
        'Promotion Gates':[{label:'Promotion readiness',value:'PASSED · 90% at least 80%'},{label:'Release reference',value:'E2E release'}],
        'Release Checklist':[{label:'Release reference',value:'E2E release'},{label:'Matching recorded decision',value:'HOLD'}],
        'Environment Health':[{label:'Targets with reported health',value:'1'},{label:'Fixture target · health',value:'Healthy'}],
        'Release Pipeline':[{label:'Pipeline',value:'Fixture pipeline'}],
        'Upcoming Releases':[{label:'Fixture planned release',value:'2030-02-01T00:00:00+00:00'}],
        'Release Blockers':[{label:'Fixture failed gate',value:'FAILED · 20% at least 80%'}],
        'Deployment Sync':[{label:'Selected target',value:'Fixture deployment target'},{label:'Sync status',value:'Synced'}],
      };
      const card=row=>({...row,card_instance_id:row.id,metric:{value:first?(row.title==='Promotion Gates'?'PASSED':'1'):'N/A',label:'observed evidence'},description:first?'Selected source evidence; not an approval.':'No selected source evidence',status_line:'Current evaluation',details:first?(evidence[row.title]??[]):[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances??[]).map(card),...(body.card_titles??[]).filter(title=>!(body.card_instances??[]).some(row=>row.title===title)).map(title=>card({title}))]}});
    }
    if(request.method()!=='GET')writes++;
    return route.fulfill({status:503,json:{detail:'Unavailable'}});
  });
  try {
    const query=new URLSearchParams({view:'catalog-audit',role:'Release Manager',section:'dashboard','project-name':'FlowLine','refresh-controls':'1'});
    await page.goto(`${origin}/?${query}#/dashboard/refresh-a`);
    const card=title=>page.locator('article.card').filter({has:page.locator('.card-title').getByText(title,{exact:true})});
    await card('Promotion Gates').getByText('Promotion readiness',{exact:true}).waitFor();
    await card('Promotion Gates').getByText('E2E release',{exact:true}).waitFor();
    await card('Environment Health').getByText('Fixture target · health',{exact:true}).waitFor();
    await card('Release Checklist').getByText('Matching recorded decision',{exact:true}).waitFor();
    await card('Release Checklist').getByText('HOLD',{exact:true}).waitFor();
    assert.match(await card('Release Checklist').innerText(), /1 · observed evidence/);
    assert.equal(await card('Release Checklist').getByRole('button',{name:'Review Gates'}).count(),1);
    for (const [title,text] of [['Release Pipeline','Fixture pipeline'],['Upcoming Releases','Fixture planned release'],['Release Blockers','Fixture failed gate'],['Deployment Sync','Fixture deployment target']]) {
      await card(title).getByText(text,{exact:true}).waitFor();
    }
    assert.doesNotMatch(await card('Release Blockers').innerText(),/No persisted release gate decisions are available/);
    assert.doesNotMatch(await card('Deployment Sync').innerText(),/No deployment or promotion records are available for analysis/);
    assert.doesNotMatch(await card('Promotion Gates').innerText(),/Manual Approval/);
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await card('Promotion Gates').getByText('No selected source evidence',{exact:true}).waitFor();
    assert.equal(await card('Promotion Gates').getByText('E2E release',{exact:true}).count(),0);
    assert.equal(await card('Environment Health').getByText('Fixture target · health',{exact:true}).count(),0);
    assert.equal(await card('Release Checklist').getByText('HOLD',{exact:true}).count(),0);
    for (const [title,text] of [['Release Pipeline','Fixture pipeline'],['Upcoming Releases','Fixture planned release'],['Release Blockers','Fixture failed gate'],['Deployment Sync','Fixture deployment target']]) {
      assert.equal(await card(title).getByText(text,{exact:true}).count(),0);
    }
    assert.equal(writes,0);
  } finally {await context.close();}
});

test('Developer cards show scoped returned evidence and clear it on project change',async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);let writes=0;
  const evidence={
    'My Story':[{label:'ENG-7 · Scoped story',value:'In progress · Matched signed-in account'}],
    'Code Health':[{label:'Quality gate',value:'Passed'}],
    'AI Route & Telemetry':[{label:'Provider',value:'Test provider'},{label:'Cost telemetry',value:'N/A'}],
    'My PRs':[{label:'PR #7 · Scoped review',value:'test/repository · authored'}],
    'Review Requests':[{label:'PR #8 · Requested review',value:'test/repository · review requested'}],
    'Upcoming':[{label:'Window (UTC)',value:'Fixture next 30 days'},{label:'ENG-7',value:'Due 2026-11-20'}],
  };
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Developer',projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(),first=body.project_id==='refresh-a';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:first?'1':'N/A',label:'selected evidence'},description:first?'Current scoped evidence':'No selected source evidence',status_line:'Current inventory',details:first?evidence[row.title]??[]:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances??[]).map(card),...(body.card_titles??[]).filter(title=>!(body.card_instances??[]).some(row=>row.title===title)).map(title=>card({title}))]}});
    }
    if(request.method()!=='GET')writes++;
    return route.fulfill({status:503,json:{detail:'Unavailable'}});
  });
  try {
    const query=new URLSearchParams({view:'catalog-audit',role:'Developer',section:'dashboard','project-name':'FlowLine','refresh-controls':'1'});
    await page.goto(`${origin}/?${query}#/dashboard/refresh-a`);
    const card=title=>page.locator('article.card').filter({has:page.locator('.card-title').getByText(title,{exact:true})});
    for(const [title,details] of Object.entries(evidence))await card(title).getByText(details[0].label,{exact:true}).waitFor();
    await card('Upcoming').getByText('1',{exact:true}).waitFor();
    assert.equal(await card('Review Requests').getByRole('button',{name:'Start Review'}).count(),0);
    await card('Review Requests').getByRole('button',{name:'View review queue'}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await card('Upcoming').getByText('No selected source evidence',{exact:true}).waitFor();
    for(const [title,details] of Object.entries(evidence))assert.equal(await card(title).getByText(details[0].label,{exact:true}).count(),0);
    assert.equal(writes,0);
  } finally {await context.close();}
});

for(const role of ['BA / PO','Eng Manager'])test(`${role} Sprint Progress displays real counts and clears scoped evidence`,async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);let writes=0;
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role,projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(),first=body.project_id==='refresh-a';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:first&&row.title==='Sprint Progress'?'1/3':'N/A',label:'current sprint work items completed'},description:first?'Selected sprint inventory':'No selected sprint evidence',status_line:'',details:first&&row.title==='Sprint Progress'?[{label:'Stories completed',value:'1'},{label:'In progress',value:'1'},{label:'Blocked',value:'0'},{label:'Not started',value:'1'},{label:'Stories approved',value:'N/A · no persisted story-approval state'}]:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances??[]).map(card),...(body.card_titles??[]).filter(title=>!(body.card_instances??[]).some(row=>row.title===title)).map(title=>card({title}))]}});
    }
    if(request.method()!=='GET')writes++;
    return route.fulfill({status:503,json:{detail:'Unavailable'}});
  });
  try {
    const query=new URLSearchParams({view:'catalog-audit',role,section:'dashboard','project-name':'FlowLine','refresh-controls':'1'});
    await page.goto(`${origin}/?${query}#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Sprint Progress',{exact:true})});
    await card.getByText('1/3',{exact:true}).waitFor();
    await card.getByText('Stories completed',{exact:true}).waitFor();
    await card.getByText('N/A · no persisted story-approval state',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review sprint evidence'}).click();
    const dialog=page.getByRole('dialog',{name:'Team sprint evidence'});
    await dialog.getByText('Stories completed',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    await card.getByText('No selected sprint evidence',{exact:true}).waitFor();
    assert.equal(await card.getByText('1/3',{exact:true}).count(),0);
    assert.equal(writes,0);
  } finally {await context.close();}
});

for (const [role,title] of [['BA / PO','Design & BA Sync'],['Eng Manager','Team Standup Sync'],['Developer','Design & Dev Sync']]) test(`${title} reviews scoped saved transcripts without inventing meeting actions`,async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);let writes=0;
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role,projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(),first=body.project_id==='refresh-a';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:first?'1':'N/A',label:'uploaded text transcripts'},description:first?'Saved project text transcripts; proposals require review.':'No saved meeting evidence',status_line:'',details:first&&row.title===title?[{label:'uploaded',value:'1'},{label:'completed',value:'0'}]:[],provenance:{source:'persisted_meeting_transcripts',project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances??[]).map(card)}});
    }
    if(url.pathname==='/api/projects/refresh-a/meeting-transcripts')return route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',transcripts:[{id:'meeting-a',project_id:'refresh-a',workspace_id:'catalog-workspace',filename:'disposable.txt',status:'uploaded',characters:40,signal_count:0,error:null,created_at:'2026-10-21T00:00:00Z',updated_at:'2026-10-21T00:00:00Z'}],next_cursor:null,model_route:{ready:false,host:'',model:'',fingerprint:''}}});
    if(url.pathname==='/api/ri/sessions')return route.fulfill({json:[]});
    if(request.method()!=='GET')writes++;
    return route.fulfill({status:503,json:{detail:'Unavailable'}});
  });
  try {
    const query=new URLSearchParams({view:'catalog-audit',role,section:'dashboard','project-name':'FlowLine','refresh-controls':'1'});
    await page.goto(`${origin}/?${query}#/dashboard/refresh-a`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText(title,{exact:true})});
    await card.getByText('uploaded',{exact:true}).waitFor();
    await card.getByText(/does not establish meeting type/).waitFor();
    assert.doesNotMatch(await card.innerText(),/Assign Actions|Draft Stories/);
    await card.getByRole('button',{name:'Review saved transcripts'}).click();
    const dialog=page.getByRole('dialog',{name:'Meeting intelligence'});
    await dialog.getByRole('button',{name:'disposable.txt',exact:true}).waitFor();
    assert.equal(await dialog.getByRole('checkbox').isChecked(),false);
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    await card.getByText('No saved meeting evidence',{exact:true}).waitFor();
    assert.equal(await card.getByText('uploaded',{exact:true}).count(),0);
    assert.equal(writes,0);
  } finally {await context.close();}
});

test('BA readiness and traceability show scoped API details and clear on project change',async()=>{
  const context=await browser.newContext(),page=await context.newPage();
  page.setDefaultTimeout(6000);let writes=0;
  await context.route('**/*',async route=>{
    const request=route.request(),url=new URL(request.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'BA / PO',projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=request.postDataJSON(),first=body.project_id==='refresh-a';
      const card=row=>({...row,card_instance_id:row.id,metric:{value:first?'50%':'N/A',label:row.title==='Traceability'?'1 of 2 requirements linked':'ready requirements'},description:first?'Saved requirement evidence':'No requirements',status_line:'',
        details:!first?[]:row.title==='Traceability'?[{label:'Requirements with criterion links',value:'1'},{label:'Requirement-to-criterion links',value:'3'}]:row.title==='Requirements Readiness'?[{label:'Ready requirements',value:'1 / 2'},{label:'With testable acceptance criteria',value:'2 / 2'}]:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances??[]).map(card)}});
    }
    if(request.method()!=='GET')writes++;
    return route.fulfill({status:503,json:{detail:'Unavailable'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=BA+%2F+PO&section=dashboard&project-name=FlowLine&refresh-controls=1#/dashboard/refresh-a`);
    const card=title=>page.locator('article.card').filter({has:page.locator('.card-title').getByText(title,{exact:true})});
    await card('Traceability').getByText('Requirement-to-criterion links',{exact:true}).waitFor();
    await card('Requirements Readiness').getByText('With testable acceptance criteria',{exact:true}).waitFor();
    assert.match(await card('Traceability').innerText(),/1 of 2 requirements linked/);
    await page.getByRole('button',{name:'Refresh fixture project B'}).dispatchEvent('click');
    await card('Traceability').getByText('No requirements',{exact:true}).waitFor();
    assert.equal(await card('Traceability').getByText('Requirement-to-criterion links',{exact:true}).count(),0);
    assert.equal(await card('Requirements Readiness').getByText('With testable acceptance criteria',{exact:true}).count(),0);
    assert.equal(writes,0);
  } finally {await context.close();}
});

test('Stakeholder cycle evidence shows scoped samples and clears on project change',async()=>{
  const context=await browser.newContext(),page=await context.newPage();
  page.setDefaultTimeout(5000);
  let writes=0;
  await context.route('**/api/**',async route=>{
    const request=route.request(),path=new URL(request.url()).pathname;
    if(request.method()!=='GET' && !path.endsWith('/cards/live'))writes++;
    if(path.endsWith('/cards/live')){
      const body=request.postDataJSON(),missing=body.project_id==='project-b';
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,
        cards:(body.card_instances??[]).map(item=>({...item,card_instance_id:item.id,
          metric:{value:item.title==='SDLC Velocity'&&!missing?'1.5m':'N/A',label:'average cycle time'},
          description:missing?'No complete work item history':'Observed completed cycles',status_line:'',
          details:item.title==='SDLC Velocity'&&!missing?[{label:'Development',value:'1m'},{label:'Completed work items',value:'1'},{label:'EGVT-2',value:'1.5m'}]:[],
          provenance:{project_id:body.project_id,workspace_id:body.workspace_id,source:'selected_work_item_status_history',formula:'Observed complete cycles'}}))}});
    }
    return route.fulfill({json:{actions:[],assignees:[]}});
  });
  try {
    await page.goto(`${origin}/?view=report-dashboard`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('SDLC Velocity',{exact:true})});
    await card.getByText('1.5m',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review cycle evidence'}).click();
    let dialog=page.getByRole('dialog',{name:'Cycle time evidence'});
    await dialog.getByRole('row',{name:'EGVT-2 1.5m'}).waitFor();
    await dialog.getByText(/not a historical trend or forecast/).waitFor();
    await page.getByRole('button',{name:'Change report project'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
    await card.getByText('No complete work item history',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review cycle evidence'}).click();
    dialog=page.getByRole('dialog',{name:'Cycle time evidence'});
    await dialog.getByText('No complete work item history',{exact:true}).waitFor();
    assert.equal(await dialog.getByText('EGVT-2',{exact:true}).count(),0);
    assert.equal(writes,0);
    await page.keyboard.press('Escape');await dialog.waitFor({state:'hidden'});
  } finally {await context.close();}
});

test('Stakeholder Board Report opens saved evidence and closes on scope change',async()=>{
  const f=await executiveReportFixture('readonly','Board Report dashboard');
  try {
    await f.dialog.getByText('Your workspace role can read saved reports but cannot create or schedule them.').waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'New snapshot'}).count(),0);
    await f.dialog.getByRole('button',{name:'Open Saved Report A'}).click();
    await f.dialog.getByRole('heading',{name:'Evidence 0: 0 observed'}).waitFor();
    await f.dialog.getByRole('heading',{name:'Evidence 1: N/A observed'}).waitFor();
    await f.page.getByRole('button',{name:'Change report project'}).dispatchEvent('click');
    await f.dialog.waitFor({state:'hidden'});
    assert.equal(f.state.writes.length,0);
  } finally { await f.context.close(); }
});

test('Executive evidence reports preserve zero, unavailable values and private PDF export',async()=>{
  const f=await executiveReportFixture();
  try{
    await f.dialog.getByRole('button',{name:'Open Saved Report A',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'Saved Report A',exact:true}).waitFor();
    await f.dialog.getByRole('heading',{name:'Evidence 0: 0 observed',exact:true}).waitFor();
    await f.dialog.getByRole('heading',{name:'Evidence 1: N/A observed',exact:true}).waitFor();
    await f.dialog.getByText('2/12 measured sections. Unavailable sections are not zero.',{exact:true}).waitFor();
    const [download]=await Promise.all([f.page.waitForEvent('download'),f.dialog.getByRole('button',{name:'Download PDF',exact:true}).click()]);
    assert.equal(download.suggestedFilename(),`engos-report-${f.reportId}.pdf`);assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
test('Executive evidence reports generate real API snapshots through the existing Generate PDF action',async()=>{
  const f=await executiveReportFixture('empty','Generate PDF');
  try{
    await f.dialog.getByLabel('Report title',{exact:true}).fill('New source snapshot');
    await f.dialog.getByLabel('Author note (optional)',{exact:true}).fill('Reviewed source limits.');
    const [download]=await Promise.all([f.page.waitForEvent('download'),f.dialog.getByRole('button',{name:'Save snapshot and download PDF',exact:true}).click()]);
    assert.equal(download.suggestedFilename(),`engos-report-${f.reportId}.pdf`);
    await f.dialog.getByRole('heading',{name:'New source snapshot',exact:true}).waitFor();
    assert.equal(f.state.writes.length,1);assert.equal(f.state.writes[0].body.title,'New source snapshot');
    assert.equal('role' in f.state.writes[0].body,false);assert.match(f.state.writes[0].body.request_id,/^[0-9a-f-]{36}$/);
    assert.equal(await f.page.getByText(/This card is preview-only/).count(),0);
  }finally{await f.context.close();}
});
test('Executive evidence reports schedule and pause internal snapshots without outbound delivery',async()=>{
  const f=await executiveReportFixture('ready','Schedule');
  try{
    await f.dialog.getByLabel('Scheduled report title',{exact:true}).fill('Weekly evidence capture');
    await f.dialog.getByRole('button',{name:'Save report schedule',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'Weekly evidence capture',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Pause Weekly evidence capture',exact:true}).click();
    await f.dialog.getByRole('button',{name:'Resume Weekly evidence capture',exact:true}).waitFor();
    assert.equal(f.state.schedules[0].status,'paused');assert.equal(f.state.writes.length,2);
    assert.ok(f.state.writes.every(row=>!row.path.includes('email')));
  }finally{await f.context.close();}
});
for(const mode of ['empty','readonly','error','wrong','invalid'])test(`Executive evidence reports handle ${mode} without showing mismatched snapshots`,async()=>{
  const f=await executiveReportFixture(mode);
  try{
    if(mode==='empty')await f.dialog.getByText('No reports have been saved in this scope.',{exact:true}).waitFor();
    else if(mode==='readonly'){assert.equal(await f.dialog.getByRole('button',{name:'New snapshot',exact:true}).count(),0);await f.dialog.getByText(/cannot create or schedule/).waitFor();}
    else if(mode==='error')await f.dialog.getByRole('alert').getByText('Report store unavailable',{exact:true}).waitFor();
    else{await f.dialog.getByRole('button',{name:'Open Saved Report A',exact:true}).click();await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByText('Original scoped report note',{exact:true}).count(),0);}
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
for(const button of ['Select Project B','Select workspace','Change persona','Change account','Change environment','Change report subject','Change report authentication'])
  for(const pending of ['read','write','pdf'])test(`Executive evidence reports reject pending ${pending} after ${button}`,async()=>{
    const f=await executiveReportFixture();
    try{
      if(pending==='pdf'){
        await f.dialog.getByRole('button',{name:'Open Saved Report A',exact:true}).click();
        await f.dialog.getByRole('heading',{name:'Saved Report A',exact:true}).waitFor();
      }
      const started=new Promise(resolve=>{f.state.notify=resolve;});f.state.hold=pending;
      if(pending==='write'){
        await f.dialog.getByRole('button',{name:'New snapshot',exact:true}).click();
        await f.dialog.getByRole('button',{name:'Save snapshot only',exact:true}).click();
      }else await f.dialog.getByRole('button',{name:pending==='read'?'Open Saved Report A':'Download PDF',exact:true}).click();
      await started;
      await f.page.getByRole('button',{name:button,exact:true}).evaluate(el=>el.click());
      await f.dialog.waitFor({state:'detached'});f.state.release();await f.page.waitForTimeout(100);
      assert.equal(await f.dialog.count(),0);assert.equal(f.state.downloads,0);
      assert.equal(await f.page.getByText('Original scoped report note',{exact:true}).count(),0);
      if(pending==='write')assert.match(f.state.writes[0].path,/\/projects\/browser-fixture\/executive-reports$/);
    }finally{f.state.release();await f.context.close();}
  });

async function roadmapFixture(mode='ready',workspace=false,entry=false){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const row={id:'initiative-1',project_id:'browser-fixture',project_name:'Browser fixture',workspace_id:'workspace-fixture',version:1,
    title:'Saved roadmap initiative',owner_id:'owner',owner_name:'Fixture owner',owner_available:true,
    strategic_outcome:'Reduce duplicate entry',outcome_reference:'https://example.com/strategy',priority:'high',position:1,
    target_start:'2026-11-01',target_end:'2026-12-01',status:'planned',created_at:'2026-10-25T00:00:00Z',updated_at:'2026-10-25T00:00:00Z'};
  const state={mode,writes:0,rows:['saved','readonly','history','bad-history','pending-history','paged'].includes(mode)||workspace?[row]:[],pending:null,mutation:null};
  const readReady=new Promise(resolve=>state.notifyRead=resolve),writeReady=new Promise(resolve=>state.notifyWrite=resolve);
  const historyReady=new Promise(resolve=>state.notifyHistory=resolve);
  await page.route(/\/api\/(?:projects|workspaces)\/[^/]+\/roadmap(?:\/[^?]*)?(?:\?.*)?$/,async route=>{
    const request=route.request(),url=new URL(request.url());
    if(['POST','PUT'].includes(request.method())){
      state.writes++;state.lastWrite=request.postDataJSON();
      if(state.mode==='pending-write')await new Promise(resolve=>{state.mutation=resolve;state.notifyWrite();});
      if(state.mode==='conflict')return route.fulfill({status:409,json:{detail:'Initiative changed. Refresh before editing.'}});
      Object.assign(row,state.lastWrite,{version:request.method()==='POST'?1:state.lastWrite.version+1});
      state.rows=[row];return route.fulfill({status:request.method()==='POST'?201:200,json:{...row,project_id:state.mode==='bad-write'?'foreign':row.project_id}});
    }
    if(url.pathname.endsWith('/history')){
      if(state.mode==='pending-history')await new Promise(resolve=>{state.historyPending=resolve;state.notifyHistory();});
      return route.fulfill({json:{project_id:state.mode==='bad-history'?'foreign':'browser-fixture',initiative_id:row.id,
        revisions:[{version:row.version,changed_by:'owner',created_at:'2026-10-25T00:00:00Z',snapshot:row}],next_before_version:null}});
    }
    if(state.mode==='pending-read')await new Promise(resolve=>{state.pending=resolve;state.notifyRead();});
    if(state.mode==='error')return route.fulfill({status:503,json:{detail:'Roadmap inventory unavailable'}});
    const summary=Object.fromEntries(['planned','active','completed','cancelled'].map(status=>[status,state.rows.filter(row=>row.status===status).length]));
    return route.fulfill({json:{project_id:state.mode==='foreign'?'foreign':workspace?null:'browser-fixture',workspace_id:'workspace-fixture',
      source:state.mode==='wrong-contract'?'preview':'persisted_product_roadmap',can_manage:!workspace&&state.mode!=='readonly',
      initiatives:state.mode==='malformed'?[{id:'invalid'}]:state.rows,total:state.rows.length,summary,
      members:workspace?[]:[{id:'owner',name:'Fixture owner',role:'Developer'}],next_cursor:state.mode==='paged'&&!url.searchParams.has('after')?row.id:null,
      calculated_at:'2026-10-25T00:00:00Z'}});
  });
  await page.goto(entry?`${origin}/?view=insights`:`${origin}/?view=traceability-review&roadmap=1${workspace?'&workspace=1':''}`);
  await page.getByRole('button',{name:entry?'Product roadmap':'Open product roadmap',exact:true}).first().click();
  return {context,page,state,readReady,writeReady,historyReady,dialog:page.getByRole('dialog',{name:'Product roadmap',exact:true})};
}
async function fillRoadmap(f){
  await f.dialog.getByLabel('Initiative title',{exact:true}).fill('Disposable scoped initiative');
  await f.dialog.getByLabel('Owner',{exact:true}).selectOption('owner');
  await f.dialog.getByLabel('Strategic outcome',{exact:true}).fill('Reduce duplicate entry');
  await f.dialog.getByLabel('Strategy or outcome reference (HTTPS)',{exact:true}).fill('https://example.com/strategy');
  await f.dialog.getByLabel('Target start',{exact:true}).fill('2026-11-01');
  await f.dialog.getByLabel('Target end',{exact:true}).fill('2026-12-01');
}
test('Product roadmap records a digital-transformation initiative with a measured outcome',async()=>{
  const f=await roadmapFixture('ready',false,true);try{
    await f.dialog.getByLabel('Initiative type',{exact:true}).selectOption('digital_transformation');
    await fillRoadmap(f);
    const save=f.dialog.getByRole('button',{name:'Save initiative',exact:true});
    assert.equal(await save.isDisabled(),true);
    await f.dialog.getByLabel('Outcome measure',{exact:true}).fill('Cards with real data');
    await f.dialog.getByLabel('Unit',{exact:true}).fill('cards');
    await f.dialog.getByLabel('Baseline',{exact:true}).fill('0');
    await f.dialog.getByLabel('Target',{exact:true}).fill('50');
    await f.dialog.getByLabel('Actual (leave blank until measured)',{exact:true}).fill('12');
    await save.click();
    await f.dialog.getByText('Digital transformation / Cards with real data: baseline 0 to target 50 cards; actual 12.',{exact:true}).waitFor();
    assert.equal(f.state.lastWrite.kind,'digital_transformation');
    assert.deepEqual([f.state.lastWrite.baseline_value,f.state.lastWrite.target_value,f.state.lastWrite.actual_value],[0,50,12]);
    await f.dialog.getByRole('button',{name:'Edit initiative Disposable scoped initiative',exact:true}).click();
    await f.dialog.getByLabel('Initiative type',{exact:true}).selectOption('product');
    await f.dialog.getByRole('button',{name:'Save initiative',exact:true}).click();
    await f.dialog.getByText(/Version 2 \/ planned/).waitFor();
    assert.equal(f.state.lastWrite.kind,'product');assert.equal(f.state.lastWrite.outcome_metric,null);assert.equal(f.state.lastWrite.actual_value,null);
  }finally{await f.context.close();}
});
test('Product roadmap real Insights entry saves scoped initiative, edits and reopens persisted history',async()=>{
  const f=await roadmapFixture('ready',false,true);try{
    await fillRoadmap(f);await f.dialog.getByRole('button',{name:'Save initiative',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'Browser fixture / Disposable scoped initiative',exact:true}).waitFor();
    await f.dialog.getByText('1 non-cancelled recorded initiatives; 0 cancelled.',{exact:true}).waitFor();
    assert.equal(f.state.lastWrite.owner_id,'owner');assert.match(f.state.lastWrite.request_id,/^[a-f0-9-]{36}$/);
    await f.dialog.getByRole('button',{name:'Edit initiative Disposable scoped initiative',exact:true}).click();
    await f.dialog.getByLabel('Target end',{exact:true}).fill('2026-12-16');
    await f.dialog.getByLabel('Recorded status',{exact:true}).selectOption('cancelled');
    await f.dialog.getByRole('button',{name:'Save initiative',exact:true}).click();
    await f.dialog.getByText(/Version 2 \/ cancelled/).waitFor();assert.equal(f.state.writes,2);assert.equal(f.state.lastWrite.target_end,'2026-12-16');
    await f.dialog.getByText('0 non-cancelled recorded initiatives; 1 cancelled.',{exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Version history for Disposable scoped initiative',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'Version 2 / cancelled',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Close product roadmap',exact:true}).click();
    await f.page.getByRole('button',{name:'Product roadmap',exact:true}).click();
    await f.dialog.getByText(/Version 2 \/ cancelled/).waitFor();
    assert.doesNotMatch(await f.dialog.innerText(),/3-year strategic plan defined|AI enhancements, mobile expansion/);
  }finally{await f.context.close();}
});
for(const mode of ['foreign','wrong-contract','malformed','error','readonly','paged','bad-history'])test(`Product roadmap ${mode} remains scoped and honest`,async()=>{
  const f=await roadmapFixture(mode);try{
    if(['foreign','wrong-contract','malformed','error'].includes(mode))await f.dialog.getByRole('alert').waitFor();
    else await f.dialog.getByText(/recorded initiatives, including cancelled/).waitFor();
    if(mode==='readonly')assert.equal(await f.dialog.getByRole('button',{name:'Save initiative',exact:true}).count(),0);
    if(mode==='paged'){await f.dialog.getByRole('button',{name:'Next initiatives',exact:true}).click();await f.dialog.getByText(/recorded initiatives, including cancelled/).waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Next initiatives',exact:true}).count(),0);}
    if(mode==='bad-history'){await f.dialog.getByRole('button',{name:'Version history for Saved roadmap initiative',exact:true}).click();await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Initiative version history',exact:true}).count(),0);}
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
test('Product roadmap workspace history is read-only and refresh failure removes old records',async()=>{
  const f=await roadmapFixture('saved',true);try{
    await f.dialog.getByRole('heading',{name:'Browser fixture / Saved roadmap initiative',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Save initiative',exact:true}).count(),0);
    f.state.mode='error';await f.dialog.getByRole('button',{name:'Refresh roadmap',exact:true}).click();
    await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Browser fixture / Saved roadmap initiative',exact:true}).count(),0);
  }finally{await f.context.close();}
});
for(const mode of ['conflict','bad-write'])test(`Product roadmap ${mode} retains draft without automatic retry`,async()=>{
  const f=await roadmapFixture(mode);try{
    await fillRoadmap(f);await f.dialog.getByRole('button',{name:'Save initiative',exact:true}).click();
    await f.dialog.getByRole('alert').waitFor();assert.equal(f.state.writes,1);
    assert.equal(await f.dialog.getByLabel('Initiative title',{exact:true}).inputValue(),'Disposable scoped initiative');
  }finally{await f.context.close();}
});
for(const boundary of ['project','workspace','persona','account','subject','environment','authentication'])for(const operation of ['read','write'])test(`Product roadmap pending ${operation} is discarded after ${boundary} switch`,async()=>{
  const f=await roadmapFixture(operation==='read'?'pending-read':'pending-write');try{
    if(operation==='write'){await fillRoadmap(f);await f.dialog.getByRole('button',{name:'Save initiative',exact:true}).click();await f.writeReady;}
    else await f.readReady;
    await f.page.getByRole('button',{name:`Change roadmap ${boundary}`,exact:true}).click();
    await f.dialog.waitFor({state:'hidden'});(operation==='read'?f.state.pending:f.state.mutation)();
    assert.equal(await f.page.getByRole('heading',{name:'Browser fixture / Disposable scoped initiative',exact:true}).count(),0);
  }finally{await f.context.close();}
});
for(const boundary of ['project','workspace','persona','account','subject','environment','authentication'])test(`Product roadmap pending version history is discarded after ${boundary} switch`,async()=>{
  const f=await roadmapFixture('pending-history');try{
    await f.dialog.getByRole('button',{name:'Version history for Saved roadmap initiative',exact:true}).click();await f.historyReady;
    await f.page.getByRole('button',{name:`Change roadmap ${boundary}`,exact:true}).click();await f.dialog.waitFor({state:'hidden'});
    f.state.historyPending();assert.equal(await f.page.getByRole('heading',{name:'Initiative version history',exact:true}).count(),0);
  }finally{await f.context.close();}
});

async function exceptionFixture(mode='ready',workspace=false,entry=false){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const policy={name:'Recorded security gate',family:'security',source:'security_findings',operator:'at_most',threshold:0};
  const state={mode,writes:0,rows:[],pending:null,mutation:null};
  const row={id:'exception-1',project_id:'browser-fixture',workspace_id:'workspace-fixture',project_name:'Browser fixture',policy,policy_fingerprint:'a'.repeat(64),
    requested_by:'requester',owner_id:'owner',approver_id:'reviewer',release_reference:'fixture-release',rationale:'Saved exception rationale',
    expires_at:'2027-01-01T00:00:00Z',status:'pending',effective_status:'pending',decision_note:'',decided_at:null,revocation_note:'',revoked_by:null,revoked_at:null,
    created_at:'2026-10-01T00:00:00Z',can_decide:mode==='reviewer',can_revoke:!workspace&&mode!=='reviewer'};
  if(['reviewer','approved','expired','policy_changed','paged'].includes(mode)){
    if(['approved','expired','policy_changed'].includes(mode)){row.status='approved';row.effective_status=mode;row.decision_note='Independent saved approval';row.decided_at='2026-10-02T00:00:00Z';}
    state.rows=[row];
  }
  await page.route(/\/api\/(?:projects|workspaces)\/[^/]+\/policy-exceptions(?:\/[^?]*)?(?:\?.*)?$/,async route=>{
    const url=new URL(route.request().url());
    if(route.request().method()==='POST'){
      state.writes++;state.lastWrite=route.request().postDataJSON();
      if(state.mode==='pending-write')await new Promise(resolve=>state.mutation=resolve);
      if(state.mode==='conflict')return route.fulfill({status:409,json:{detail:'Policy changed or request already submitted. Refresh history.'}});
      if(url.pathname.endsWith('/decision')){row.status=state.lastWrite.decision;row.effective_status=row.status;row.decision_note=state.lastWrite.note;row.decided_at='2026-10-24T00:00:00Z';row.can_decide=false;}
      else if(url.pathname.endsWith('/revocation')){row.status='revoked';row.effective_status='revoked';row.revocation_note=state.lastWrite.note;row.revoked_by='requester';row.revoked_at='2026-10-24T00:00:00Z';row.can_revoke=false;}
      else{Object.assign(row,state.lastWrite,{can_decide:false,status:'pending',effective_status:'pending'});}
      state.rows=[row];return route.fulfill({status:201,json:{...row,workspace_id:mode==='bad-write'?'foreign':row.workspace_id}});
    }
    if(state.mode==='pending-read')await new Promise(resolve=>state.pending=resolve);
    if(state.mode==='error')return route.fulfill({status:503,json:{detail:'Exception inventory unavailable'}});
    const summary=Object.fromEntries(['pending','approved','rejected','revoked','expired','policy_changed','authority_unavailable'].map(key=>[key,state.rows.filter(row=>row.effective_status===key).length]));
    return route.fulfill({json:{project_id:mode==='foreign'?'foreign':workspace?null:'browser-fixture',workspace_id:'workspace-fixture',source:mode==='wrong-contract'?'preview':'persisted_gate_policy_exceptions',
      can_request:!workspace&&mode!=='readonly',read_only:workspace,policies:mode==='no-policy'?[]:[{policy,fingerprint:'a'.repeat(64)}],
      members:workspace?[]:[{id:'owner',name:'Owner',role:'Developer'},{id:'reviewer',name:'Independent reviewer',role:'Release Manager'}],reviewer_ids:workspace||mode==='no-reviewer'?[]:['reviewer'],
      exceptions:mode==='malformed'?[{id:'bad'}]:state.rows,summary,total:state.rows.length,next_cursor:mode==='paged'&&!url.searchParams.has('after')?'next-record':null,calculated_at:'2026-10-24T00:00:00Z'}});
  });
  await page.goto(entry?`${origin}/?view=release`:`${origin}/?view=traceability-review&exceptions=1${workspace?'&workspace=1':''}`);
  await page.getByRole('button',{name:entry?'Policy exceptions':'Open policy exceptions',exact:true}).first().click();
  return {context,page,state,dialog:page.getByRole('dialog',{name:'Policy exceptions',exact:true})};
}
async function fillException(f){
  await f.dialog.getByLabel('Configured gate policy',{exact:true}).selectOption('a'.repeat(64));
  await f.dialog.getByLabel('Accountable owner',{exact:true}).selectOption('owner');
  await f.dialog.getByLabel('Independent reviewer',{exact:true}).selectOption('reviewer');
  await f.dialog.getByLabel('Exception rationale',{exact:true}).fill('Disposable request; no gate bypass.');
}
test('Policy exception real Release entry records one exact scoped request and reopens history',async()=>{
  const f=await exceptionFixture('ready',false,true);try{
    await fillException(f);await f.dialog.getByRole('button',{name:'Request independent review',exact:true}).dblclick();
    await f.dialog.getByRole('article').getByText('Disposable request; no gate bypass.',{exact:true}).waitFor();
    await f.dialog.getByRole('article').getByText('Policy snapshot: security / security findings at most 0.',{exact:true}).waitFor();
    await f.dialog.getByRole('article').getByText('Owner: Owner (Developer); assigned reviewer: Independent reviewer (Release Manager); requester: Member requester.',{exact:true}).waitFor();
    assert.equal(f.state.writes,1);assert.equal(f.state.lastWrite.policy_fingerprint,'a'.repeat(64));assert.equal(f.state.lastWrite.owner_id,'owner');assert.equal(f.state.lastWrite.approver_id,'reviewer');
    assert.equal(f.state.lastWrite.release_reference,null);assert.ok(Date.parse(f.state.lastWrite.expires_at)>Date.now());
    assert.match(await f.dialog.innerText(),/never bypasses? gates|never bypass gates/);assert.equal(await f.dialog.getByRole('button',{name:'Record approval',exact:true}).count(),0);
    await f.dialog.getByRole('button',{name:'Refresh exceptions',exact:true}).click();await f.dialog.getByRole('article').getByText('Disposable request; no gate bypass.',{exact:true}).waitFor();
    const backdrop=await f.dialog.evaluate(element=>{const rect=element.parentElement.getBoundingClientRect();return {x:rect.x,y:rect.y,width:rect.width,height:rect.height};});const viewport=f.page.viewportSize();
    assert.ok(Math.abs(backdrop.x)<1&&Math.abs(backdrop.y)<1&&Math.abs(backdrop.width-viewport.width)<1&&Math.abs(backdrop.height-viewport.height)<1);
    await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
  }finally{await f.context.close();}
});
for(const mode of ['foreign','wrong-contract','malformed','error','readonly','no-policy','no-reviewer','expired','policy_changed','paged'])test(`Policy exception ${mode} remains honest and scoped`,async()=>{
  const f=await exceptionFixture(mode);try{
    if(['foreign','wrong-contract','malformed','error'].includes(mode))await f.dialog.getByRole('alert').waitFor();
    else{
      await f.dialog.getByText(/recorded requests/).waitFor();
      if(mode==='paged'){await f.dialog.getByRole('button',{name:'Next exceptions page',exact:true}).click();await f.dialog.getByText(/recorded requests/).waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Next exceptions page',exact:true}).count(),0);}
      if(['expired','policy_changed'].includes(mode)){assert.match(await f.dialog.getByRole('article').innerText(),/expired|policy changed/);assert.equal(await f.dialog.getByRole('button',{name:'Record approval',exact:true}).count(),0);}
    }
    if(!['expired','policy_changed','paged'].includes(mode))assert.equal(await f.dialog.getByRole('button',{name:'Request independent review',exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
test('Policy exception assigned reviewer records a decision and revocation retains its history',async()=>{
  const f=await exceptionFixture('reviewer',false,true);try{
    await f.dialog.getByLabel('Decision or withdrawal note for exception-1',{exact:true}).fill('Independent fixture review');
    await f.dialog.getByRole('button',{name:'Record approval',exact:true}).click();await f.dialog.getByRole('article').getByText('Decision 2026-10-24T00:00:00Z: Independent fixture review',{exact:true}).waitFor();
    assert.equal(f.state.lastWrite.decision,'approved');assert.equal(f.state.writes,1);
  }finally{await f.context.close();}
  const g=await exceptionFixture('approved');try{
    await g.dialog.getByLabel('Decision or withdrawal note for exception-1',{exact:true}).fill('Withdraw the disposable request');
    await g.dialog.getByRole('button',{name:'Withdraw or revoke',exact:true}).click();await g.dialog.getByText(/Withdrawn\/revoked .*Withdraw the disposable request/).waitFor();
    assert.match(await g.dialog.innerText(),/Independent saved approval/);assert.equal(g.state.writes,1);
  }finally{await g.context.close();}
});
test('Policy exception workspace history is read-only and refresh failure removes old notes',async()=>{
  const f=await exceptionFixture('expired',true);try{
    await f.dialog.getByRole('article').getByText('Saved exception rationale',{exact:true}).waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Withdraw or revoke',exact:true}).count(),0);
    f.state.mode='error';await f.dialog.getByRole('button',{name:'Refresh exceptions',exact:true}).click();await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByText('Saved exception rationale',{exact:true}).count(),0);
  }finally{await f.context.close();}
});
test('Policy exception owner cannot remain selected as their own independent reviewer',async()=>{
  const f=await exceptionFixture();try{
    await fillException(f);await f.dialog.getByLabel('Accountable owner',{exact:true}).selectOption('reviewer');
    assert.equal(await f.dialog.getByLabel('Independent reviewer',{exact:true}).inputValue(),'');
    assert.equal(await f.dialog.getByLabel('Independent reviewer',{exact:true}).getByRole('option',{name:'Independent reviewer / Release Manager',exact:true}).count(),0);
    assert.equal(await f.dialog.getByRole('button',{name:'Request independent review',exact:true}).isEnabled(),false);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
for(const mode of ['conflict','bad-write'])test(`Policy exception ${mode} retains draft and never retries automatically`,async()=>{
  const f=await exceptionFixture(mode);try{
    await fillException(f);await f.dialog.getByRole('button',{name:'Request independent review',exact:true}).click();await f.dialog.getByRole('alert').waitFor();
    assert.equal(f.state.writes,1);assert.equal(await f.dialog.getByLabel('Exception rationale',{exact:true}).inputValue(),'Disposable request; no gate bypass.');
  }finally{await f.context.close();}
});
for(const boundary of ['project','workspace','persona','account','subject','environment','authentication'])for(const operation of ['read','write'])test(`Policy exception pending ${operation} is discarded after ${boundary} switch`,async()=>{
  const f=await exceptionFixture(operation==='read'?'pending-read':'pending-write');try{
    if(operation==='write'){await fillException(f);await f.dialog.getByRole('button',{name:'Request independent review',exact:true}).click();}
    else await f.dialog.getByText('Loading exception history...',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:`Change exception ${boundary}`,exact:true}).click();await f.dialog.waitFor({state:'detached'});
    const finish=operation==='read'?f.state.pending:f.state.mutation;assert.ok(finish);finish();assert.equal(await f.page.getByText('Disposable request; no gate bypass.',{exact:true}).count(),0);
  }finally{f.state.pending?.();f.state.mutation?.();await f.context.close();}
});

async function retrospectiveFixture(mode='ready',workspace=false,entry=false){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const state={mode,writes:0,rows:[],pending:null,mutation:null};
  const release={id:'release-1',source_record_id:'release-1',resource_id:'repo-1',fingerprint:'a'.repeat(64),provider:'github',title:'Test v1',published_at:'2026-01-01T00:00:00+00:00'};
  await page.route('**/api/**/release-reviews*',async route=>{
    const url=new URL(route.request().url());
    if(route.request().method()==='POST'){
      state.writes++;const payload=route.request().postDataJSON();state.lastWrite=payload;
      if(state.mode==='pending-write')await new Promise(resolve=>state.mutation=resolve);
      if(state.mode==='save-error')return route.fulfill({status:409,json:{detail:'Review already recorded or source changed. Refresh before trying again.'}});
      state.rows=[{id:'review-saved',project_id:'browser-fixture',project_name:'Browser fixture',release,source_current:true,window_start:payload.window_start,window_end:payload.window_end,outcome:payload.outcome,summary:payload.summary,follow_up:payload.follow_up,created_by:'reviewer',created_at:'2026-10-24T00:00:00+00:00'}];
      return route.fulfill({status:201,json:{id:'review-saved',project_id:'browser-fixture',workspace_id:'workspace-fixture'}});
    }
    if(state.mode==='pending-read')await new Promise(resolve=>state.pending=resolve);
    if(state.mode==='error')return route.fulfill({status:503,json:{detail:'Saved review inventory unavailable.'}});
    const reviews=state.mode==='historical'?[{id:'old',project_id:'browser-fixture',project_name:'Browser fixture',release,source_current:false,window_start:'2026-01-02T00:00:00Z',window_end:'2026-01-03T00:00:00Z',outcome:'follow_up',summary:'Historical saved observation',follow_up:'Historical follow-up',created_by:'reviewer',created_at:'2026-01-04T00:00:00Z'}]:state.rows;
    return route.fulfill({json:{project_id:state.mode==='foreign'?'foreign':workspace?null:'browser-fixture',workspace_id:'workspace-fixture',can_record:!workspace&&state.mode!=='readonly',source:state.mode==='wrong-contract'?'preview':'persisted_release_retrospectives',reviews:state.mode==='malformed'?[{id:'bad'}]:reviews,total:reviews.length,next_cursor:state.mode==='paged'&&!url.searchParams.has('after')?'next-review':null,releases:state.mode==='empty'||workspace?[]:[release],release_total:state.mode==='empty'||workspace?0:1,releases_truncated:false,source_reason:state.mode==='empty'?'No completed selected release inventory.':workspace?'Select one project.':null,calculated_at:'2026-10-24T00:00:00Z'}});
  });
  await page.goto(entry?`${origin}/?view=release`:`${origin}/?view=traceability-review&retrospectives=1${workspace?'&workspace=1':''}`);
  await page.getByRole('button',{name:entry?'Post-release reviews':'Open post-release reviews',exact:true}).first().click();
  const dialog=page.getByRole('dialog',{name:'Post-release reviews',exact:true});
  return {context,page,state,dialog};
}

async function fillRetrospective(f){
  await f.dialog.getByLabel('Published release',{exact:true}).selectOption('release-1');
  await f.dialog.getByLabel('Review summary',{exact:true}).fill('Observed disposable test behavior.');
  await f.dialog.getByLabel('Follow-up notes',{exact:true}).fill('Review the test outcome with its owner.');
}

test('Post-release review saves exact release and observation window, reloads persisted history and never claims approval',async()=>{
  const f=await retrospectiveFixture();try{
    await fillRetrospective(f);await f.dialog.getByRole('button',{name:'Save review',exact:true}).dblclick();
    await f.dialog.getByRole('article').getByText('Observed disposable test behavior.',{exact:true}).waitFor();
    assert.equal(f.state.writes,1);assert.equal(f.state.lastWrite.source_record_id,'release-1');assert.equal(f.state.lastWrite.source_fingerprint,'a'.repeat(64));
    assert.ok(Date.parse(f.state.lastWrite.window_start)>=Date.parse('2026-01-01T00:00:00Z'));
    assert.ok(Date.parse(f.state.lastWrite.window_end)-Date.parse(f.state.lastWrite.window_start)<=90*86400000);
    await f.dialog.getByRole('button',{name:'Refresh reviews',exact:true}).click();await f.dialog.getByRole('article').getByText('Observed disposable test behavior.',{exact:true}).waitFor();
    assert.match(await f.dialog.innerText(),/do not approve a release/);assert.equal(f.state.writes,1);
    await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByRole('button',{name:'Open post-release reviews',exact:true}).evaluate(element=>element===document.activeElement),true);
  }finally{await f.context.close();}
});
test('Post-release review preserves explicitly edited observation dates',async()=>{
  const f=await retrospectiveFixture();try{
    await fillRetrospective(f);
    await f.dialog.getByLabel('Observation start',{exact:true}).fill('2026-01-02T09:15');
    await f.dialog.getByLabel('Observation end',{exact:true}).fill('2026-01-03T17:45');
    const expected=await f.page.evaluate(()=>({start:new Date('2026-01-02T09:15').toISOString(),end:new Date('2026-01-03T17:45').toISOString()}));
    await f.dialog.getByRole('button',{name:'Save review',exact:true}).click();
    await f.dialog.getByRole('article').getByText('Observed disposable test behavior.',{exact:true}).waitFor();
    assert.equal(f.state.writes,1);assert.equal(f.state.lastWrite.window_start,expected.start);assert.equal(f.state.lastWrite.window_end,expected.end);
    assert.match(await f.dialog.getByRole('article').innerText(),new RegExp(expected.start.replace(/[.*+?^${}()|[\]\\]/g,'\\$&')));
  }finally{await f.context.close();}
});
for(const mode of ['foreign','wrong-contract','malformed','error','empty','readonly','historical','paged'])test(`Post-release review ${mode} is honest and does not grant a fake edit`,async()=>{
  const f=await retrospectiveFixture(mode);try{
    if(['foreign','wrong-contract','malformed','error'].includes(mode)){
      await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByLabel('Review summary',{exact:true}).count(),0);
    }else if(mode==='empty'||mode==='readonly'){
      await f.dialog.getByText(/saved review records/).waitFor();assert.equal(await f.dialog.getByLabel('Review summary',{exact:true}).count(),0);
    }else if(mode==='historical')await f.dialog.getByText('Historical saved observation',{exact:true}).waitFor();
    else{await f.dialog.getByRole('button',{name:'Next reviews page',exact:true}).click();await f.dialog.getByText(/saved review records/).waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Next reviews page',exact:true}).count(),0);}
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
test('Post-release review workspace is read-only and refresh failure clears old records',async()=>{
  const f=await retrospectiveFixture('historical',true);try{
    await f.dialog.getByText('Historical saved observation',{exact:true}).waitFor();assert.equal(await f.dialog.getByLabel('Review summary',{exact:true}).count(),0);
    f.state.mode='error';await f.dialog.getByRole('button',{name:'Refresh reviews',exact:true}).click();await f.dialog.getByRole('alert').waitFor();assert.doesNotMatch(await f.dialog.innerText(),/Historical saved observation/);
  }finally{await f.context.close();}
});
test('Post-release review save conflict retains notes and never retries automatically',async()=>{
  const f=await retrospectiveFixture('save-error');try{
    await fillRetrospective(f);await f.dialog.getByRole('button',{name:'Save review',exact:true}).click();await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByLabel('Review summary',{exact:true}).inputValue(),'Observed disposable test behavior.');assert.equal(f.state.writes,1);
  }finally{await f.context.close();}
});
test('Post-release review is accessible from the real Release view for a custom project',async()=>{
  const f=await retrospectiveFixture('ready',false,true);try{
    await f.dialog.getByRole('heading',{name:'Record a review',exact:true}).waitFor();await fillRetrospective(f);
    const box=await f.dialog.boundingBox(),viewport=f.page.viewportSize();assert.ok(box&&box.x>=0&&box.y>=0&&box.x+box.width<=viewport.width+1&&box.y+box.height<=viewport.height+1,'The whole review dialog must fit inside the viewport');
    const backdrop=await f.dialog.evaluate(element=>{const rect=element.parentElement.getBoundingClientRect();return {x:rect.x,y:rect.y,width:rect.width,height:rect.height};});
    assert.ok(Math.abs(backdrop.x)<1&&Math.abs(backdrop.y)<1&&Math.abs(backdrop.width-viewport.width)<1&&Math.abs(backdrop.height-viewport.height)<1,'The review backdrop must cover the viewport rather than render inline');
    await f.dialog.getByRole('button',{name:'Save review',exact:true}).click();await f.dialog.getByRole('article').getByText('Observed disposable test behavior.',{exact:true}).waitFor();assert.equal(f.state.writes,1);
  }finally{await f.context.close();}
});
for(const boundary of ['project','workspace','persona','account','subject','environment','authentication'])for(const operation of ['read','write'])test(`Post-release review pending ${operation} is discarded after ${boundary} change`,async()=>{
  const f=await retrospectiveFixture(operation==='read'?'pending-read':'pending-write');try{
    if(operation==='write'){await fillRetrospective(f);await f.dialog.getByRole('button',{name:'Save review',exact:true}).click();}
    else await f.dialog.getByText('Loading saved reviews...',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:`Change review ${boundary}`,exact:true}).click();await f.dialog.waitFor({state:'detached'});
    const finish=operation==='read'?f.state.pending:f.state.mutation;assert.ok(finish);finish();
    assert.equal(await f.page.getByText('Observed disposable test behavior.',{exact:true}).count(),0);
  }finally{f.state.pending?.();f.state.mutation?.();await f.context.close();}
});
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const providers = [
  ['github', 'GitHub', 'https://github.com/apps/engos-test/installations/new'],
  ['slack', 'Slack', 'https://slack.com/oauth/v2/authorize'],
  ['jira', 'Jira', 'https://auth.atlassian.com/authorize'],
  ['azure_devops', 'Azure DevOps', 'https://login.microsoftonline.com/fixture/oauth2/v2.0/authorize'],
];
let browser, server, origin;

async function boardFixture(mode='ready',workspace=false){
  const context=await browser.newContext(),page=await context.newPage(),state={reads:0,writes:0,release:null};page.setDefaultTimeout(5000);
  await page.route('**/api/**',async route=>{
    if(route.request().method()!=='GET'){state.writes++;return route.fulfill({status:405,json:{detail:'Read only fixture'}});}
    const url=new URL(route.request().url());if(!url.pathname.endsWith('/board-review'))return route.fulfill({json:[]});
    state.reads++;if(mode==='delay')await new Promise(resolve=>{state.release=resolve;});
    if(mode==='error'||mode==='refresh-error'&&state.reads>1)return route.fulfill({status:503,json:{detail:'Saved board report unavailable'}});
    const section=url.searchParams.get('section'),history=section==='history';
    const row={id:'saved-record',project_id:mode==='wrong-row'?'foreign':'browser-fixture',project_name:url.searchParams.has('after')?'Second board project':'Saved board project',provider:'jira',status:history?'failed':'connected',has_error:history,account_name:'Test board account',selected_resources:2,last_verified_at:'2026-10-24T00:00:00Z',last_sync_at:null,records_seen:4,records_saved:2,started_at:'2026-10-24T00:00:00Z',completed_at:'2026-10-24T00:01:00Z'};
    return route.fulfill({json:{project_id:mode==='wrong-scope'?'foreign':workspace?null:'browser-fixture',workspace_id:'workspace-fixture',read_only:true,outbound_enabled:mode==='wrong-policy',section,source:'persisted_board_imports',calculated_at:'2026-10-24T00:00:00Z',items:mode==='empty'?[]:[row],total:mode==='empty'?0:2,next_cursor:url.searchParams.has('after')||mode==='empty'?null:'saved-record'}});
  });
  await page.goto(`${origin}/?view=traceability-review&boards=1${workspace?'&workspace=1':''}`);await page.getByRole('button',{name:'Open saved traceability',exact:true}).click();
  return {context,page,state,dialog:page.getByRole('dialog',{name:'Saved board connections and imports',exact:true})};
}
for(const workspace of [false,true])test(`Board report ${workspace?'workspace':'project'} shows saved connections, failed inbound imports and pages without simulated pushes`,async()=>{
  const f=await boardFixture('ready',workspace);try{
    await f.dialog.getByRole('heading',{name:'Saved board project / Jira',exact:true}).waitFor();assert.match(await f.dialog.innerText(),/Selected resources: 2/);assert.doesNotMatch(await f.dialog.innerText(),/acmecorpgroup|118 ms|Webhook confirmed|All stories pushed/);
    await f.dialog.getByRole('button',{name:'Next page',exact:true}).click();await f.dialog.getByRole('heading',{name:'Second board project / Jira',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Import history',exact:true}).click();await f.dialog.getByText('Import record: saved-record.',{exact:false}).waitFor();assert.match(await f.dialog.innerText(),/Saved status: failed/);assert.match(await f.dialog.innerText(),/Records seen: 4; records saved: 2/);
    await f.dialog.getByRole('button',{name:'Publishing availability',exact:true}).click();await f.dialog.getByText('Outbound publishing is unavailable.',{exact:false}).waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Push All',exact:false}).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
for(const mode of ['empty','wrong-scope','wrong-row','wrong-policy','error','refresh-error'])test(`Board report ${mode} clears old board data`,async()=>{
  const f=await boardFixture(mode);try{
    if(mode==='refresh-error'){await f.dialog.getByRole('heading',{name:'Saved board project / Jira'}).waitFor();await f.dialog.getByRole('button',{name:'Refresh board report'}).click();}
    if(mode==='empty')await f.dialog.getByText('No saved board records on this page.').waitFor();else await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByRole('heading',{name:'Saved board project / Jira'}).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
for(const change of ['project','workspace','persona','account','subject','environment','authentication'])test(`Board report pending data cannot leak after ${change} change`,async()=>{
  const f=await boardFixture('delay');try{
    await f.dialog.getByRole('status').waitFor();for(let i=0;i<100&&!f.state.release;i++)await new Promise(resolve=>setTimeout(resolve,10));assert.ok(f.state.release);
    await f.page.getByRole('button',{name:`Change trace ${change}`,exact:true}).click();await f.dialog.waitFor({state:'hidden'});f.state.release();assert.equal(await f.page.getByRole('heading',{name:'Saved board project / Jira'}).count(),0);
  }finally{f.state.release?.();await f.context.close();}
});
test('Board workspace connection settings selects the real project without a provider write',async()=>{
  const f=await boardFixture('ready',true);try{
    await f.dialog.getByRole('button',{name:'Open connection settings for Saved board project',exact:true}).click();await f.dialog.waitFor({state:'hidden'});
    const scope=JSON.parse(await f.page.getByLabel('Traceability active scope').innerText());assert.equal(scope.project,'browser-fixture');assert.equal(scope.view,'projectsettings');assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

async function patternFixture(mode='ready',workspace=false){
  const context=await browser.newContext(),page=await context.newPage(),state={reads:0,writes:0,release:null};page.setDefaultTimeout(5000);
  await page.route('**/api/**',async route=>{
    if(route.request().method()!=='GET'){state.writes++;return route.fulfill({status:405,json:{detail:'Read only fixture'}});}
    const url=new URL(route.request().url());if(!url.pathname.endsWith('/domain-pattern-review'))return route.fulfill({json:[]});
    state.reads++;if(mode==='delay')await new Promise(resolve=>{state.release=resolve;});
    if(mode==='error'||mode==='refresh-error'&&state.reads>1)return route.fulfill({status:503,json:{detail:'Saved patterns unavailable'}});
    const row={id:'pattern-1',project_id:mode==='wrong-row'?'foreign':'browser-fixture',requirement_id:'r1',requirement_title:'Saved requirement',acceptance_criterion_id:'c1',analysis_run_id:'run1',title:url.searchParams.has('after')?'Second saved rule':'Saved disabled account rule',rule:'Disabled accounts cannot establish a session.',category:'security',status:'proposed',stale:true,created_at:'2026-10-24T00:00:00Z'};
    return route.fulfill({json:{project_id:mode==='wrong-scope'?'foreign':workspace?null:'browser-fixture',workspace_id:'workspace-fixture',read_only:true,calculated_at:'2026-10-24T00:00:00Z',card:{metric:{value:mode==='unavailable'?'N/A':'0'},description:'Saved model rule proposals',details:mode==='malformed'?null:[{label:'Stale extracted patterns',value:'1'}],provenance:{source:'persisted_ri_generated_domain_patterns'}},patterns:mode==='empty'||mode==='unavailable'?[]:[row],total:mode==='unavailable'?null:mode==='empty'?0:2,next_cursor:url.searchParams.has('after')||mode==='empty'||mode==='unavailable'?null:'pattern-1'}});
  });
  await page.goto(`${origin}/?view=traceability-review&patterns=1${workspace?'&workspace=1':''}${mode==='train'?'&train=1':''}`);
  await page.getByRole('button',{name:'Open saved traceability',exact:true}).click();
  return {context,page,state,dialog:page.getByRole('dialog',{name:'Saved domain patterns',exact:true})};
}
for(const workspace of [false,true])test(`Domain patterns ${workspace?'workspace':'project'} report shows saved rule proposals and pages without invented confidence or training`,async()=>{
  const f=await patternFixture('ready',workspace);try{
    await f.dialog.getByRole('heading',{name:'Saved disabled account rule',exact:true}).waitFor();
    assert.match(await f.dialog.innerText(),/Disabled accounts cannot establish a session/);assert.match(await f.dialog.innerText(),/proposed.*stale source/);
    assert.doesNotMatch(await f.dialog.innerText(),/BR-FP-012|96%|14 stories|Training complete/);
    await f.dialog.getByRole('button',{name:'Next page',exact:true}).click();await f.dialog.getByRole('heading',{name:'Second saved rule',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'First page',exact:true}).click();await f.dialog.getByRole('heading',{name:'Saved disabled account rule',exact:true}).waitFor();assert.equal(f.state.writes,0);
    await f.dialog.press('Escape');await f.dialog.waitFor({state:'hidden'});
  }finally{await f.context.close();}
});
for(const mode of ['empty','unavailable','wrong-scope','wrong-row','malformed','error','refresh-error'])test(`Domain patterns ${mode} clears old rules and remains honest`,async()=>{
  const f=await patternFixture(mode);try{
    if(mode==='refresh-error'){await f.dialog.getByRole('heading',{name:'Saved disabled account rule'}).waitFor();await f.dialog.getByRole('button',{name:'Refresh saved patterns'}).click();}
    if(['empty','unavailable'].includes(mode))await f.dialog.getByText('No validated saved pattern inventory on this page.',{exact:false}).waitFor();else await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByRole('heading',{name:'Saved disabled account rule'}).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
for(const change of ['project','workspace','persona','account','subject','environment','authentication'])test(`Domain patterns pending read cannot leak after ${change} change`,async()=>{
  const f=await patternFixture('delay');try{
    await f.dialog.getByRole('status').waitFor();for(let attempt=0;attempt<100&&!f.state.release;attempt++)await new Promise(resolve=>setTimeout(resolve,10));assert.ok(f.state.release);
    await f.page.getByRole('button',{name:`Change trace ${change}`,exact:true}).click();await f.dialog.waitFor({state:'hidden'});f.state.release();
    assert.equal(await f.page.getByRole('heading',{name:'Saved disabled account rule'}).count(),0);assert.equal(f.state.writes,0);
  }finally{f.state.release?.();await f.context.close();}
});
for(const entry of ['train','sources'])test(`Domain patterns ${entry} entry uses real saved requirements without a training or validation POST`,async()=>{
  const f=await patternFixture(entry==='train'?'train':'ready');try{
    if(entry==='sources'){await f.dialog.getByRole('heading',{name:'Saved disabled account rule'}).waitFor();await f.dialog.getByRole('button',{name:'Review extraction sources',exact:true}).click();}
    await f.page.getByRole('dialog',{name:'Saved refinement queue',exact:true}).waitFor();assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

async function bddFixture(mode='ready',workspace=false){
  const context=await browser.newContext(),page=await context.newPage(),state={reads:0,writes:0,release:null};
  await page.route('**/api/**',async route=>{
    if(route.request().method()!=='GET'){state.writes++;return route.fulfill({status:405,json:{detail:'Read only fixture'}});}
    const url=new URL(route.request().url());
    if(!url.pathname.endsWith('/bdd-review'))return route.fulfill({json:[]});
    state.reads++;
    if(mode==='delay')await new Promise(resolve=>{state.release=resolve;});
    if(mode==='error'||mode==='refresh-error'&&state.reads>1)return route.fulfill({status:503,json:{detail:'Saved scenarios unavailable'}});
    const row={id:'bdd-1',project_id:mode==='wrong-row'?'foreign':'browser-fixture',requirement_id:'r1',requirement_title:'Saved requirement',acceptance_criterion_id:'c1',analysis_run_id:'run1',title:url.searchParams.has('after')?'Second saved scenario':'Saved disabled account scenario',given:'a disabled account',when:'sign-in is attempted',then:'access is refused',status:'draft',stale:true,created_at:'2026-10-24T00:00:00Z'};
    return route.fulfill({json:{project_id:mode==='wrong-scope'?'foreign':workspace?null:'browser-fixture',workspace_id:'workspace-fixture',read_only:true,calculated_at:'2026-10-24T00:00:00Z',card:{metric:{value:mode==='unavailable'?'N/A':'0'},description:'Only validated saved specifications',details:mode==='malformed'?null:[{label:'Stale generated scenarios',value:'1'}],provenance:{source:'persisted_ri_generated_bdd_scenarios'}},scenarios:mode==='empty'||mode==='unavailable'?[]:[row],total:mode==='unavailable'?null:mode==='empty'?0:2,next_cursor:url.searchParams.has('after')||mode==='empty'||mode==='unavailable'?null:'bdd-1'}});
  });
  await page.goto(`${origin}/?view=traceability-review&bdd=1${workspace?'&workspace=1':''}`);
  await page.getByRole('button',{name:'Open saved traceability',exact:true}).click();
  return {context,page,state,dialog:page.getByRole('dialog',{name:'Saved BDD scenarios',exact:true})};
}
for(const workspace of [false,true])test(`Saved BDD ${workspace?'workspace':'project'} clauses, stale status and pagination never imply execution`,async()=>{
  const f=await bddFixture('ready',workspace);try{
    await f.dialog.getByRole('heading',{name:'Saved disabled account scenario',exact:true}).waitFor();
    assert.match(await f.dialog.innerText(),/a disabled account/);assert.match(await f.dialog.innerText(),/stale source/);
    assert.doesNotMatch(await f.dialog.innerText(),/Token Approval|FP-112|Passing|2 hours ago/);
    await f.dialog.getByRole('button',{name:'Next page',exact:true}).click();await f.dialog.getByRole('heading',{name:'Second saved scenario',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'First page',exact:true}).click();await f.dialog.getByRole('heading',{name:'Saved disabled account scenario',exact:true}).waitFor();
    assert.equal(f.state.writes,0);
    await f.dialog.press('Escape');await f.dialog.waitFor({state:'hidden'});
  }finally{await f.context.close();}
});
for(const mode of ['empty','unavailable','wrong-scope','wrong-row','malformed','error','refresh-error'])test(`Saved BDD ${mode} fails honestly without sample values`,async()=>{
  const f=await bddFixture(mode);try{
    if(mode==='refresh-error'){await f.dialog.getByRole('heading',{name:'Saved disabled account scenario'}).waitFor();await f.dialog.getByRole('button',{name:'Refresh saved scenarios'}).click();}
    if(['empty','unavailable'].includes(mode))await f.dialog.getByText('No validated saved scenarios on this page.',{exact:false}).waitFor();else await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByRole('heading',{name:'Saved disabled account scenario'}).count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});
for(const change of ['project','workspace','persona','account','subject','environment','authentication'])test(`Saved BDD late read cannot leak after ${change} change`,async()=>{
  const f=await bddFixture('delay');try{
    await f.dialog.getByRole('status').waitFor();
    for(let attempt=0;attempt<100&&!f.state.release;attempt++)await new Promise(resolve=>setTimeout(resolve,10));
    assert.ok(f.state.release,'The delayed BDD request did not start.');
    await f.page.getByRole('button',{name:`Change trace ${change}`,exact:true}).click();await f.dialog.waitFor({state:'hidden'});f.state.release();
    assert.equal(await f.page.getByRole('heading',{name:'Saved disabled account scenario'}).count(),0);assert.equal(f.state.writes,0);
  }finally{f.state.release?.();await f.context.close();}
});
test('Saved BDD generation entry opens actual saved requirements without a synthetic generation or POST',async()=>{
  const f=await bddFixture();try{
    await f.dialog.getByRole('heading',{name:'Saved disabled account scenario'}).waitFor();
    await f.dialog.getByRole('button',{name:'Review generation source',exact:true}).click();
    await f.page.getByRole('dialog',{name:'Saved refinement queue',exact:true}).waitFor();
    assert.equal(f.state.writes,0);assert.equal(await f.page.getByRole('button',{name:'Generate Gherkin Scenarios',exact:true}).count(),0);
  }finally{await f.context.close();}
});

async function refinementFixture(mode='ready',workspace=false){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const state={reads:[],writes:[],delay:0,source:' ',corrected:false};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url());if(req.method()!=='GET')state.writes.push({path:url.pathname,method:req.method()});
    const summary={id:'saved-session',title:'Manual refinement source',project_id:'browser-fixture',project_name:'Browser fixture',workspace_id:'workspace-fixture',status:'active',updated_at:'2026-10-24T00:00:00Z'};
    if(url.pathname==='/api/ri/sessions')return route.fulfill({json:[summary]});
    if(url.pathname==='/api/ri/sessions/saved-session')return route.fulfill({json:{...summary,requirement:{id:'r1',title:'Manual refinement source',description:state.source,status:'draft'},acceptance_criteria:[],conflicts:[],analysis_runs:[],generated_test_cases:[]}});
    if(url.pathname==='/api/ri/requirements/r1'&&req.method()==='PUT'){state.source=req.postDataJSON().description;state.corrected=true;return route.fulfill({json:{drift_detected:0,drift_resolved:0}});}
    if(url.pathname.endsWith('/analysis'))return route.fulfill({status:503,json:{detail:'Configured model unavailable - fixture failure'}});
    if(!url.pathname.endsWith('/refinement-review'))return route.fulfill({json:[]});
    state.reads.push(url);if(state.delay)await new Promise(resolve=>setTimeout(resolve,state.delay));
    if(mode==='error')return route.fulfill({status:503,json:{detail:'Saved refinement unavailable'}});
    const gaps=url.searchParams.get('gaps_only')==='true',paged=url.searchParams.has('after');
    const row={id:paged?'r2':'r1',title:paged?'Second saved source':'Manual refinement source',status:'draft',project_id:mode==='wrong-row'?'foreign':'browser-fixture',project_name:'Browser fixture',session_id:'saved-session',updated_at:'2026-10-24T00:00:00Z',gaps:state.corrected?['RI analysis not completed']:['Missing title or narrative','RI analysis not completed']};
    return route.fulfill({json:{project_id:mode==='wrong-scope'?'foreign':url.pathname.includes('/projects/')?'browser-fixture':null,workspace_id:'workspace-fixture',source:'persisted_ri_enhancement_queue_v1',calculated_at:'2026-10-24T01:00:00Z',read_only:true,gaps_only:gaps,summary:{requirements:mode==='empty'?0:3,queued:mode==='empty'?0:2,missing_narrative:mode==='empty'||state.corrected?0:1,missing_criteria:mode==='empty'?0:1,missing_analysis:mode==='empty'?0:2,with_open_conflicts:0},requirements:mode==='empty'?[]:gaps?[row]:[{...row,gaps:[]}],next_cursor:mode!=='empty'&&gaps&&!paged?'r1':null}});
  });
  await page.goto(`${origin}/?view=traceability-review&refinement=1${workspace?'&workspace=1':''}`);
  await page.getByRole('button',{name:'Open saved traceability',exact:true}).click();
  return {context,page,state,dialog:page.getByRole('dialog',{name:'Saved refinement queue',exact:true})};
}
for(const workspace of [false,true])test(`Refinement ${workspace?'workspace':'project'} queue reads persisted gaps and pages without canned fixes`,async()=>{
  const f=await refinementFixture('ready',workspace);try{
    await f.dialog.getByRole('heading',{name:'Manual refinement source',exact:true}).waitFor();
    assert.equal(f.state.reads[0].pathname,workspace?'/api/workspaces/workspace-fixture/refinement-review':'/api/projects/browser-fixture/refinement-review');
    assert.doesNotMatch(await f.dialog.innerText(),/JIRA-8841|2.4 min|Ready to Sync|Traceability confirmed/);
    assert.equal(await f.dialog.getByRole('button',{name:/Auto-Fix|Approve All|Push Enhanced/}).count(),0);
    await f.dialog.getByRole('button',{name:'Next page',exact:true}).click();await f.dialog.getByRole('heading',{name:'Second saved source',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'All saved requirements',exact:true}).click();await f.dialog.getByText('The recorded structural checks are met; approval, source freshness and test execution remain separate.',{exact:true}).waitFor();
    assert.equal(f.state.reads.at(-1).searchParams.has('after'),false);assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
for(const mode of ['empty','error','wrong-scope','wrong-row'])test(`Refinement ${mode} does not invent records`,async()=>{
  const f=await refinementFixture(mode);try{
    if(mode==='empty')await f.dialog.getByText('No matching saved requirements on this page. This is not proof of semantic quality or completed review.',{exact:true}).waitFor();
    else {await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Manual refinement source',exact:true}).count(),0);}
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
for(const workspace of [false,true])test(`Refinement ${workspace?'workspace':'project'} source opens real RI editor, persists explicit edits and does not fake analysis`,async()=>{
  const f=await refinementFixture('ready',workspace);try{
    await f.dialog.getByRole('button',{name:'Review Manual refinement source in RI',exact:true}).click();
    const editor=f.page.getByRole('dialog',{name:'Refinement source editor',exact:true});await editor.getByRole('heading',{name:'Manual refinement source',exact:true}).waitFor();
    assert.equal(f.state.writes.length,0);assert.equal(await f.page.getByLabel('Traceability selected session').innerText(),'saved-session');
    await editor.getByRole('button',{name:'Edit source',exact:true}).click();await editor.getByLabel('Description',{exact:true}).fill('Explicit saved test narrative');await editor.getByRole('button',{name:'Save source',exact:true}).click();
    await editor.getByText('Explicit saved test narrative',{exact:true}).waitFor();assert.equal(f.state.source,'Explicit saved test narrative');
    await editor.getByRole('button',{name:'Analyze with RI',exact:true}).click();await editor.getByText('Configured model unavailable - fixture failure',{exact:true}).waitFor();
    assert.equal(await editor.getByText('Acceptance criterion approved and linked to its requirement.',{exact:true}).count(),0);
    await editor.getByRole('button',{name:'Back to saved queue',exact:true}).click();await f.dialog.getByRole('heading',{name:'Manual refinement source',exact:true}).waitFor();
    assert.equal(await f.dialog.getByText('Missing title or narrative',{exact:true}).count(),0);assert.ok((await f.dialog.innerText()).includes('RI analysis not completed'));
    assert.deepEqual(f.state.writes.map(row=>row.method),['PUT','POST']);
  }finally{await f.context.close();}
});
test('Refinement refresh clears old values and Escape restores focus',async()=>{
  const f=await refinementFixture();try{
    await f.dialog.getByRole('heading',{name:'Manual refinement source',exact:true}).waitFor();f.state.delay=250;await f.dialog.getByRole('button',{name:'Refresh saved queue',exact:true}).click();
    await f.dialog.getByText('Reading saved refinement records...', {exact:true}).waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Manual refinement source',exact:true}).count(),0);
    await f.dialog.getByRole('heading',{name:'Manual refinement source',exact:true}).waitFor();await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByRole('button',{name:'Open saved traceability',exact:true}).evaluate(el=>el===document.activeElement),true);
  }finally{await f.context.close();}
});
for(const boundary of ['project','workspace','persona','account','subject','environment','authentication'])test(`Refinement pending queue and source close on ${boundary} change`,async()=>{
  for(const editorOpen of [false,true]){const f=await refinementFixture();try{
    await f.dialog.getByRole('heading',{name:'Manual refinement source',exact:true}).waitFor();
    if(editorOpen){await f.dialog.getByRole('button',{name:'Review Manual refinement source in RI',exact:true}).click();await f.page.getByRole('dialog',{name:'Refinement source editor'}).getByRole('heading',{name:'Manual refinement source',exact:true}).waitFor();}
    else {f.state.delay=250;await f.dialog.getByRole('button',{name:'Refresh saved queue',exact:true}).click();}
    await f.page.getByRole('button',{name:`Change trace ${boundary}`,exact:true}).click();await f.page.getByRole('dialog').waitFor({state:'detached'});await f.page.waitForTimeout(300);assert.equal(await f.page.getByRole('dialog').count(),0);
  }finally{await f.context.close();}}
});

async function conflictFixture(mode='ready',workspace=false){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const state={reads:[],writes:[],delay:0};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url());if(req.method()!=='GET')state.writes.push(url.pathname);
    if(!url.pathname.endsWith('/conflict-review'))return route.fulfill({json:[]});
    state.reads.push(url);if(state.delay)await new Promise(resolve=>setTimeout(resolve,state.delay));
    if(mode==='error')return route.fulfill({status:503,json:{detail:'Saved conflicts unavailable'}});
    const status=url.searchParams.get('status'),resolved=status==='resolved',paged=url.searchParams.has('after');
    const row={id:paged?'c2':'c1',requirement_id:'r1',requirement_title:'Saved conflict source',project_id:mode==='wrong-row'?'foreign':'browser-fixture',project_name:'Browser fixture',session_id:'saved-conflict-session',related_requirement_id:null,summary:resolved?'Resolved saved conflict':paged?'Second saved conflict':'Manual saved conflict',severity:'high',status:resolved?'resolved':'open',recommendation:'Review exact saved evidence',analysis_input_status:['current','changed_or_unknown','not_recorded'].includes(mode)?mode:undefined,resolution:resolved?'Explicit agreed test resolution':null,created_at:'2026-10-24T00:00:00Z',resolved_at:resolved?'2026-10-24T01:00:00Z':null};
    return route.fulfill({json:{project_id:mode==='wrong-scope'?'foreign':workspace?null:'browser-fixture',workspace_id:'workspace-fixture',source:'persisted_ri_conflicts',calculated_at:'2026-10-24T01:00:00Z',read_only:true,status,summary:{total:mode==='empty'?0:3,open:mode==='empty'?0:2,resolved:mode==='empty'?0:1,other:0},conflicts:mode==='empty'?[]:[row],next_cursor:!paged&&!resolved&&mode!=='empty'?'c1':null}});
  });
  await page.goto(`${origin}/?view=traceability-review&conflicts=1${workspace?'&workspace=1':''}`);
  await page.getByRole('button',{name:'Open saved traceability',exact:true}).click();
  return {context,page,state,dialog:page.getByRole('dialog',{name:'Saved conflict review',exact:true})};
}
test('Insights conflict cards open scoped saved evidence without claiming impact or drift',async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  const reads=[];
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.pathname.endsWith('/cards/live')){
      const body=req.postDataJSON();const requested=[...(body.card_instances??[]),...(body.card_titles??[]).map(title=>({title}))];
      return route.fulfill({json:{project_id:body.project_id,workspace_id:'workspace-fixture',cards:requested.filter(row=>['Blast Radius Analysis','Drift Report'].includes(row.title)).map(row=>({...row,id:row.id??row.title,metric:{value:'1',label:'open RI conflicts'},description:'Saved RI conflicts only.',details:[{label:'High conflict',value:'Manual saved conflict'}],provenance:{project_id:body.project_id,workspace_id:'workspace-fixture'}}))}});
    }
    if(url.pathname.endsWith('/executive-actions'))return route.fulfill({json:{actions:[],assignees:[],can_assign:false,viewer_user_id:'fixture',truncated:false,assignees_truncated:false}});
    if(url.pathname.endsWith('/conflict-review')){
      reads.push(url.pathname);return route.fulfill({json:{project_id:'browser-fixture',workspace_id:'workspace-fixture',source:'persisted_ri_conflicts',calculated_at:'2026-10-24T01:00:00Z',read_only:true,status:'open',summary:{total:1,open:1,resolved:0,other:0},conflicts:[{id:'c1',requirement_id:'r1',requirement_title:'Saved source',project_id:'browser-fixture',project_name:'Browser fixture',session_id:null,related_requirement_id:null,summary:'Manual saved conflict',severity:'high',status:'open',recommendation:'',resolution:null,created_at:'2026-10-24T00:00:00Z',resolved_at:null}],next_cursor:null}});
    }
    return route.fulfill({json:[]});
  });
  try{
    await page.goto(`${origin}/?view=risk-reduction&entry=native`);
    for(const title of ['Blast Radius Analysis','Drift Report']){
      const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText(title,{exact:true})});
      await card.getByText('open RI conflicts',{exact:true}).waitFor();
      await card.getByText(title==='Drift Report'?/Requirement-to-implementation drift: N\/A/:/Cross-project blast radius: N\/A/).waitFor();
      assert.equal(await card.getByRole('button',{name:/Quarantine|Generate New|View Graph/}).count(),0);
      await card.getByRole('button',{name:'Review saved conflicts'}).click();
      const dialog=page.getByRole('dialog',{name:'Saved conflict review'});await dialog.getByRole('heading',{name:'Manual saved conflict'}).waitFor();
      await dialog.getByRole('button',{name:'Close'}).click();
    }
    assert.deepEqual(reads,['/api/projects/browser-fixture/conflict-review','/api/projects/browser-fixture/conflict-review']);
    await page.getByRole('button',{name:'Review saved conflicts'}).first().click();
    await page.getByRole('dialog',{name:'Saved conflict review'}).waitFor();
    await page.getByRole('button',{name:'Select reduction project B'}).dispatchEvent('click');
    await page.getByRole('dialog',{name:'Saved conflict review'}).waitFor({state:'detached'});
  }finally{await context.close();}
});
test('Insights compliance review pages workspace mappings and rejects foreign or late responses',async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  const state={mode:'ready',delay:0,reads:[]};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.pathname.endsWith('/cards/live'))return route.fulfill({json:{project_id:req.postDataJSON().project_id,workspace_id:'workspace-fixture',cards:[]}});
    if(url.pathname.endsWith('/executive-actions'))return route.fulfill({json:{actions:[],assignees:[],can_assign:false,viewer_user_id:'fixture',truncated:false,assignees_truncated:false}});
    if(url.pathname.endsWith('/compliance-review')){
      state.reads.push(url.pathname);if(state.delay)await new Promise(resolve=>setTimeout(resolve,state.delay));
      const workspace=url.pathname.includes('/workspaces/'),second=url.searchParams.has('after');
      const project=workspace?(second?'project-b':'browser-fixture'):'browser-fixture';
      return route.fulfill({json:{workspace_id:state.mode==='foreign'?'other':'workspace-fixture',project_id:workspace?null:project,source:'project_compliance_control_mappings_and_selected_evidence',read_only:true,boundary:'Evidence presence only; not a certification.',calculated_at:'2026-11-15T00:00:00Z',next_cursor:workspace&&!second?'browser-fixture':null,
        projects:[{project_id:project,project_name:second?'Second project':'Browser fixture',metric:{value:'1',label:'mapped controls with evidence'},description:'Saved mapping',controls:[{framework:'Test',control_id:second?'B':'A',title:second?'Second control':'First control',source:'SARIF',evidence_present:true,source_count:1,observed_at:null}]}]}}).catch(()=>{});
    }
    return route.fulfill({json:[]}).catch(()=>{});
  });
  try{
    await page.goto(`${origin}/?view=risk-reduction&entry=native`);
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Compliance Package',{exact:true})});
    await card.getByRole('button',{name:'Review control evidence'}).click();const dialog=page.getByRole('dialog',{name:'Compliance evidence review'});
    await dialog.getByText('Test · A · First control').waitFor();assert.equal(await card.getByRole('button',{name:'Package unavailable'}).isDisabled(),true);
    await dialog.getByRole('button',{name:'Close'}).click();
    await page.getByRole('button',{name:'Select reduction workspace'}).click();
    await card.getByRole('button',{name:'Review control evidence'}).click();await dialog.getByText('Test · A · First control').waitFor();
    await dialog.getByRole('button',{name:'Next page'}).click();await dialog.getByText('Test · B · Second control').waitFor();
    assert.equal(await dialog.getByText('Test · A · First control').count(),0);
    await dialog.getByRole('button',{name:'Close'}).click();state.mode='foreign';
    await card.getByRole('button',{name:'Review control evidence'}).click();await dialog.getByRole('alert').getByText(/did not match/).waitFor();
    assert.equal(await dialog.getByText('Test · A · First control').count(),0);
    await dialog.getByRole('button',{name:'Close'}).click();state.mode='ready';state.delay=300;
    await card.getByRole('button',{name:'Review control evidence'}).click();
    await page.getByRole('button',{name:'Select reduction project B'}).dispatchEvent('click');await dialog.waitFor({state:'detached'});
    await page.waitForTimeout(350);assert.equal(await page.getByRole('dialog',{name:'Compliance evidence review'}).count(),0);
    assert.ok(state.reads.includes('/api/workspaces/workspace-fixture/compliance-review'));
  }finally{await context.close();}
});
async function aiRecommendationsFixture(mode='ready',entry='generic') {
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const scope={project_id:'browser-fixture',workspace_id:'workspace-fixture'};
  const state={row:{...scope,id:'rec-1',source_type:'requirement',sprint_source:null,suggestion:'Review the conflicting rule',status:'proposed',version:1,source_current:mode!=='stale',
    requirement_title:mode==='stale'?null:'Test requirement',requirement_description:mode==='stale'?null:'Disposable test description',conflict_summary:mode==='stale'?null:'Contradictory test rules',related_requirement:mode==='stale'?null:{title:'Other requirement',description:'Other test rule'},session_id:mode==='stale'?null:'session-1',reviews:[],created_at:'2026-10-27T08:00:00Z'},writes:[],hold:false,started:null,release:null};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.pathname.endsWith('/cards/live')){const body=req.postDataJSON();return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(row=>({...row,metric:{value:'1',label:'current active suggestions'},description:'Saved RI suggestions',provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}}).catch(()=>{});}
    if(url.pathname.endsWith('/executive-actions'))return route.fulfill({json:{actions:[],assignees:[],can_assign:false,viewer_user_id:'fixture',truncated:false,assignees_truncated:false}}).catch(()=>{});
    if(!url.pathname.includes('/ai-recommendations'))return route.fulfill({json:[]}).catch(()=>{});
    if(req.method()==='POST'&&url.pathname.endsWith('/ai-recommendations/sprint')){
      state.writes.push({action:'sprint'});
      state.row={...state.row,source_type:'sprint',sprint_source:{snapshot:{actions:[{id:'1',label:'Azure DevOps',text:'Review overdue work.'}],coverage:{label:'Evidence coverage',value:'3 total work items'}},action_id:'1'},suggestion:'Review overdue work.',requirement_title:null,requirement_description:null,conflict_summary:null,related_requirement:null,session_id:null};
      return route.fulfill({json:{...scope,created:1}}).catch(()=>{});
    }
    if(req.method()==='POST'){
      const body=req.postDataJSON();state.writes.push(body);
      if(state.hold){state.started?.();await new Promise(resolve=>state.release=resolve);}
      state.row={...state.row,status:body.decision,version:state.row.version+1,reviews:[...state.row.reviews,{version:state.row.version+1,decision:body.decision,rationale:body.rationale,reviewer:'Test manager',created_at:'2026-10-27T08:01:00Z'}]};
      return route.fulfill({json:{...scope,recommendation_id:'rec-1',replayed:false}}).catch(()=>{});
    }
    if(mode==='error')return route.fulfill({status:503,json:{detail:'Recommendation evidence unavailable'}}).catch(()=>{});
    const active=['proposed','accepted'].includes(state.row.status);
    return route.fulfill({json:{...scope,project_id:mode==='foreign'?'foreign-project':scope.project_id,can_review:mode!=='read-only',
      recommendations:[state.row],summary:{total:1,current_active:active&&state.row.source_current?1:0,stale_active:active&&!state.row.source_current?1:0},explanation:'RI suggestions only.'}}).catch(()=>{});
  });
  await page.goto(`${origin}/?view=ai-recommendations&entry=${entry}`);
  await page.getByRole('button',{name:'Review suggestions',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'AI Recommendations',exact:true});await dialog.waitFor();
  return {context,page,state,dialog};
}
for(const entry of ['generic','native'])test(`AI recommendations ${entry} records and reloads a human review`,async()=>{
  const f=await aiRecommendationsFixture('ready',entry);try{
    await f.dialog.getByText('Suggestion: Review the conflicting rule',{exact:true}).waitFor();
    await f.dialog.getByText('Requirement: Disposable test description',{exact:true}).waitFor();
    await f.dialog.getByText('Related requirement: Other requirement / Other test rule',{exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Review suggestion'}).click();
    await f.dialog.getByLabel('Review note or implementation evidence').fill('The team checked this recommendation.');
    await f.dialog.getByRole('button',{name:'Save review'}).click();
    await f.dialog.getByText(/accepted: The team checked this recommendation/).waitFor();
    assert.equal(f.state.writes.length,1);assert.equal(f.state.writes[0].decision,'accepted');
    assert.doesNotMatch(await f.dialog.innerText(),/15%|efficiency gain.*15/i);
  }finally{await f.context.close();}
});
test('AI recommendations generate and review source-backed sprint evidence',async()=>{
  const f=await aiRecommendationsFixture();try{
    await f.dialog.getByRole('button',{name:'Analyze sprint evidence'}).click();
    await f.dialog.getByText('Suggestion: Review overdue work.',{exact:true}).waitFor();
    await f.dialog.getByText('3 total work items',{exact:true}).waitFor();
    assert.doesNotMatch(await f.dialog.innerText(),/3 unfinished/);
    await f.dialog.getByRole('button',{name:'Review suggestion'}).click();
    await f.dialog.getByLabel('Review note or implementation evidence').fill('Reviewed the sprint evidence.');
    await f.dialog.getByRole('button',{name:'Save review'}).click();
    await f.dialog.getByText(/accepted: Reviewed the sprint evidence/).waitFor();
    assert.equal(f.state.writes[0].action,'sprint');assert.equal(f.state.writes[1].decision,'accepted');
  }finally{await f.context.close();}
});
test('AI recommendations stale source cannot be accepted or marked implemented',async()=>{
  const f=await aiRecommendationsFixture('stale');try{
    await f.dialog.getByRole('button',{name:'Review suggestion'}).click();
    assert.deepEqual(await f.dialog.locator('select option').allTextContents(),['Reject']);
    assert.match(await f.dialog.innerText(),/Source inputs changed or are unavailable/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
for(const mode of ['error','foreign','read-only'])test(`AI recommendations ${mode} does not allow an unsafe review`,async()=>{
  const f=await aiRecommendationsFixture(mode);try{
    if(mode==='read-only')await f.dialog.getByText('An authorized workspace reviewer can record decisions.').waitFor();
    else await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Review suggestion'}).count(),0);assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
test('AI recommendations late review does not appear in a different project',async()=>{
  const f=await aiRecommendationsFixture();try{
    await f.dialog.getByRole('button',{name:'Review suggestion'}).click();
    await f.dialog.getByLabel('Review note or implementation evidence').fill('Test review');
    f.state.hold=true;const started=new Promise(resolve=>f.state.started=resolve);
    await f.dialog.getByRole('button',{name:'Save review'}).click();await started;
    await f.page.getByRole('button',{name:'Select recommendations project B'}).click();await f.dialog.waitFor({state:'detached'});
    f.state.release();await f.page.waitForTimeout(200);assert.equal(await f.page.getByRole('dialog',{name:'AI Recommendations'}).count(),0);
  }finally{await f.context.close();}
});
for(const [status,message] of [
  ['current','Analysis inputs still match the recorded context; review the recommendation before acting.'],
  ['changed_or_unknown','Analysis inputs changed or were not recorded; review current source material before acting.'],
  ['not_recorded','Analysis input provenance was not recorded; review current source material before acting.'],
])test(`Saved conflict reports ${status} analysis inputs`,async()=>{
  const f=await conflictFixture(status);try{
    await f.dialog.getByText(message,{exact:true}).waitFor();assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
for(const workspace of [false,true])test(`Saved conflict ${workspace?'workspace':'project'} review reads real notes, counts and pages without invented actors`,async()=>{
  const f=await conflictFixture('ready',workspace);try{
    await f.dialog.getByRole('heading',{name:'Manual saved conflict',exact:true}).waitFor();
    assert.equal(f.state.reads[0].pathname,workspace?'/api/workspaces/workspace-fixture/conflict-review':'/api/projects/browser-fixture/conflict-review');
    assert.doesNotMatch(await f.dialog.innerText(),/C-142|ERP Upgrade|May 10|Jacob Arlington/);
    assert.equal(await f.dialog.getByRole('button',{name:'Resolve All',exact:true}).count(),0);
    await f.dialog.getByRole('button',{name:'Next page',exact:true}).click();await f.dialog.getByRole('heading',{name:'Second saved conflict',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Resolved',exact:true}).click();await f.dialog.getByRole('heading',{name:'Resolved saved conflict',exact:true}).waitFor();
    assert.ok((await f.dialog.innerText()).includes('Explicit agreed test resolution'));assert.equal(f.state.reads.at(-1).searchParams.has('after'),false);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
for(const mode of ['empty','error','wrong-scope','wrong-row'])test(`Saved conflict ${mode} remains honest and scoped`,async()=>{
  const f=await conflictFixture(mode);try{
    if(mode==='empty')await f.dialog.getByText('No matching saved conflicts on this page. This does not establish that the requirements are conflict-free.',{exact:true}).waitFor();
    else {await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Manual saved conflict',exact:true}).count(),0);}
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
test('Saved conflict refresh clears old records, opens exact RI source and performs no resolution',async()=>{
  const f=await conflictFixture();try{
    await f.dialog.getByRole('heading',{name:'Manual saved conflict',exact:true}).waitFor();f.state.delay=250;
    await f.dialog.getByRole('button',{name:'Refresh saved conflicts',exact:true}).click();await f.dialog.getByText('Reading saved conflicts...', {exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('heading',{name:'Manual saved conflict',exact:true}).count(),0);
    await f.dialog.getByRole('button',{name:'Review Saved conflict source in RI',exact:true}).click();await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByLabel('Traceability selected session').innerText(),'saved-conflict-session');assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
test('Saved conflict Escape restores opener focus',async()=>{
  const f=await conflictFixture();try{
    await f.dialog.getByRole('heading',{name:'Manual saved conflict',exact:true}).waitFor();await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByRole('button',{name:'Open saved traceability',exact:true}).evaluate(el=>el===document.activeElement),true);
  }finally{await f.context.close();}
});
for(const boundary of ['project','workspace','persona','account','subject','environment','authentication'])test(`Saved conflict pending read closes on ${boundary} change`,async()=>{
  const f=await conflictFixture();try{
    await f.dialog.getByRole('heading',{name:'Manual saved conflict',exact:true}).waitFor();f.state.delay=250;
    await f.dialog.getByRole('button',{name:'Refresh saved conflicts',exact:true}).click();await f.page.getByRole('button',{name:`Change trace ${boundary}`,exact:true}).click();
    await f.dialog.waitFor({state:'detached'});await f.page.waitForTimeout(300);assert.equal(await f.page.getByRole('dialog').count(),0);
  }finally{await f.context.close();}
});

async function readinessFixture(mode='ready',workspace=false){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const state={requests:[],delay:0};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.pathname!=='/api/cards/live')return route.fulfill({json:[]});
    const body=req.postDataJSON();state.requests.push(body);
    if(state.delay)await new Promise(resolve=>setTimeout(resolve,state.delay));
    if(mode==='error')return route.fulfill({status:503,json:{detail:'Saved readiness unavailable'}});
    const project=workspace?null:'browser-fixture';
    const cards=['Completeness Score','Enhancement Queue'].map((title,index)=>({id:title,title,metric:{value:mode==='missing'?'N/A':index?'2':'0%',label:index?'requirements needing refinement':'ready requirements'},description:mode==='missing'?'No completed RI analysis exists for these requirements.':'Saved rubric evidence',status_line:'Current saved inventory',details:[{label:index?'Requirement fixture':'Ready requirements',value:index?'Manual saved source: Missing completed analysis':'0 / 2'}],source:'project_live_data',provenance:{project_id:mode==='wrong-card'?'foreign':project,workspace_id:'workspace-fixture',source:'ri_readiness_rubric_v1',formula:'Saved rubric only',calculated_at:'2026-10-24T00:00:00Z'}}));
    return route.fulfill({json:{project_id:mode==='wrong-scope'?'foreign':project,workspace_id:'workspace-fixture',cards}});
  });
  await page.goto(`${origin}/?view=traceability-review&readiness=1${workspace?'&workspace=1':''}`);
  await page.getByRole('button',{name:'Open saved traceability',exact:true}).click();
  return {context,page,state,dialog:page.getByRole('dialog',{name:'Requirements readiness review',exact:true})};
}
for(const workspace of [false,true])test(`Readiness review reads actual ${workspace?'workspace':'project'} rubric and saved gaps without sample scores`,async()=>{
  const f=await readinessFixture('ready',workspace);try{
    await f.dialog.getByRole('heading',{name:'0% ready requirements',exact:true}).waitFor();
    assert.equal(f.state.requests[0].project_id,workspace?null:'browser-fixture');
    assert.doesNotMatch(await f.dialog.innerText(),/InsightEdge|ERP Upgrade|82%|Below 50%|Lowest Scoring Stories/);
    await f.dialog.getByRole('button',{name:'Saved refinement gaps',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'2 requirements needing refinement',exact:true}).waitFor();
    assert.ok((await f.dialog.innerText()).includes('Manual saved source: Missing completed analysis'));
    assert.equal(f.state.requests.length,1);
    await f.dialog.getByRole('button',{name:'Selected scope',exact:true}).click();
    assert.ok((await f.dialog.innerText()).includes('not an average of invented per-project scores'));
  }finally{await f.context.close();}
});
for(const mode of ['missing','error','wrong-scope','wrong-card'])test(`Readiness ${mode} does not invent scores or expose foreign evidence`,async()=>{
  const f=await readinessFixture(mode);try{
    if(mode==='missing')await f.dialog.getByText('No completed RI analysis exists for these requirements.',{exact:true}).waitFor();
    else {await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('table').count(),0);}
    assert.equal(await f.dialog.getByRole('heading',{name:'82%'}).count(),0);
  }finally{await f.context.close();}
});
test('Readiness refresh clears old values; Escape restores the opener',async()=>{
  const f=await readinessFixture();try{
    await f.dialog.getByRole('heading',{name:'0% ready requirements',exact:true}).waitFor();f.state.delay=300;
    await f.dialog.getByRole('button',{name:'Refresh saved evidence',exact:true}).click();
    await f.dialog.getByText('Reading saved readiness evidence...', {exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('table').count(),0);
    await f.dialog.getByRole('heading',{name:'0% ready requirements',exact:true}).waitFor();
    await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByRole('button',{name:'Open saved traceability',exact:true}).evaluate(el=>el===document.activeElement),true);
  }finally{await f.context.close();}
});
for(const boundary of ['project','workspace','persona','account','subject','environment','authentication'])test(`Readiness pending read closes on ${boundary} change`,async()=>{
  const f=await readinessFixture();try{
    await f.dialog.getByRole('heading',{name:'0% ready requirements',exact:true}).waitFor();f.state.delay=250;
    await f.dialog.getByRole('button',{name:'Refresh saved evidence',exact:true}).click();
    await f.page.getByRole('button',{name:`Change trace ${boundary}`,exact:true}).click();
    await f.dialog.waitFor({state:'detached'});await f.page.waitForTimeout(300);
    assert.equal(await f.page.getByRole('dialog').count(),0);
  }finally{await f.context.close();}
});

async function traceabilityFixture(mode='ready',workspace=false,shell=false){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const state={reads:[],writes:[],delay:0};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url());if(req.method()!=='GET')state.writes.push(url.pathname);
    const summary=id=>({id,title:id==='new-ri'?'Newest RI requirement':'Real saved requirement',workspace_id:'workspace-fixture',project_id:'browser-fixture',project_name:'Browser fixture',status:'active',updated_at:'2026-10-21T00:00:00Z'});
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'workspace-fixture',name:'Fixture workspace',role:'Admin',projects:[{id:'browser-fixture',name:'Browser fixture',slug:'browser-fixture',workspace_id:'workspace-fixture'}]}]}});
    if(url.pathname==='/api/ri/sessions')return route.fulfill({json:[summary('new-ri'),summary('saved-ri-session')]});
    if(url.pathname.startsWith('/api/ri/sessions/')){const id=url.pathname.split('/').at(-1);return route.fulfill({json:{...summary(id),requirement:{id:'req-'+id,title:summary(id).title,description:'Persisted fixture source',status:'draft'},acceptance_criteria:[],generated_test_cases:[],conflicts:[],analysis_runs:[]}});}
    if(url.pathname==='/api/cards/live'){
      const body=req.postDataJSON();const requested=[...(body.card_instances??[]),...(body.card_titles??[]).map(title=>({title}))];
      return route.fulfill({json:{project_id:body.project_id,workspace_id:'workspace-fixture',cards:requested.filter(row=>row.title==='AC Review Queue').map(row=>({id:row.id??row.title,card_instance_id:row.id,title:row.title,metric:{value:'2',label:'criteria awaiting review'},source:'project_live_data',description:'Saved draft criteria from actual fixture records.',status_line:'Saved fixture inventory',details:[]}))}});
    }
    if(!url.pathname.endsWith('/traceability-review'))return route.fulfill({json:[]});
    state.reads.push({path:url.pathname,gaps:url.searchParams.get('gaps_only'),after:url.searchParams.get('after')});
    if(state.delay)await new Promise(resolve=>setTimeout(resolve,state.delay));
    if(mode==='error')return route.fulfill({status:503,json:{detail:'Saved traceability unavailable'}});
    const empty=mode==='empty',gaps=url.searchParams.get('gaps_only')==='true';
    const row={id:'r1',title:'Real saved requirement',status:'draft',project_id:'browser-fixture',project_name:'Browser fixture',updated_at:'2026-10-21T00:00:00Z',criteria:1,approved:0,links:1,invalid_links:0,unlinked_criteria:0,session_id:'saved-ri-session'};
    return route.fulfill({json:{project_id:mode==='wrong-scope'?'wrong-project':workspace?null:'browser-fixture',workspace_id:'workspace-fixture',calculated_at:'2026-10-21T01:00:00Z',source:'persisted_requirement_criterion_links',
      summary:{requirements:empty?0:3,requirements_with_criteria:empty?0:2,linked_requirements:empty?0:1,criteria:empty?0:2,approved_criteria:0,valid_links:empty?0:1,invalid_links:empty?0:1,requirements_without_criteria:empty?0:1,unlinked_criteria:empty?0:1,coverage_percent:empty?null:33},
      requirements:empty?[]:gaps?[{...row,id:'r2',title:'Missing links requirement',links:0,unlinked_criteria:1}]:url.searchParams.has('after')?[{...row,id:'r2',title:'Second saved requirement'},{...row,id:'r3',title:'Next-page saved requirement'}]:[row],
      next_cursor:!empty&&!gaps&&!url.searchParams.has('after')?'r1':null,gaps_only:gaps,freshness_available:false,freshness_reason:'No persisted source-version fingerprint or approved age threshold.',read_only:true}});
  });
  await page.goto(`${origin}/?view=traceability-review${workspace?'&workspace=1':''}${mode==='ba'?'&ba=1':''}${shell?'&shell=1#/intelligence':''}`);
  await page.getByRole('button',{name:shell?'Review traceability':'Open saved traceability',exact:true}).click();
  return {context,page,state,dialog:page.getByRole('dialog',{name:'Freshness and coverage review',exact:true})};
}
test('Traceability CSV collects every page and closes safely when project changes',async()=>{
  const f=await traceabilityFixture();try{
    await f.dialog.getByRole('heading',{name:'Real saved requirement'}).waitFor();
    const [download]=await Promise.all([f.page.waitForEvent('download'),f.dialog.getByRole('button',{name:'Export all saved requirements CSV'}).click()]);
    const csv=await readFile(await download.path(),'utf8');
    for(const name of ['Real saved requirement','Second saved requirement','Next-page saved requirement'])assert.ok(csv.includes(name));
    assert.match(csv,/not individual criterion links/);assert.ok(f.state.reads.some(r=>r.after==='r1'));assert.equal(f.state.writes.length,0);
    f.state.delay=350;
    await f.dialog.getByRole('button',{name:'Export all saved requirements CSV'}).click();
    await f.page.getByRole('button',{name:'Change trace project',exact:true}).click();
    await f.dialog.waitFor({state:'detached'});await f.page.waitForTimeout(400);
    assert.equal(await f.page.getByRole('dialog').count(),0);
  }finally{await f.context.close();}
});
for(const workspace of [false,true])test(`Traceability ${workspace?'workspace':'project'} review uses actual saved totals without fake stale or resolution claims`,async()=>{
  const f=await traceabilityFixture('ready',workspace);try{
    await f.dialog.getByRole('heading',{name:'Real saved requirement',exact:true}).waitFor();
    assert.ok((await f.dialog.innerText()).includes('33%'));assert.ok((await f.dialog.innerText()).includes('Freshness: N/A.'));
    assert.equal(f.state.reads[0].path,workspace?'/api/workspaces/workspace-fixture/traceability-review':'/api/projects/browser-fixture/traceability-review');
    assert.doesNotMatch(await f.dialog.innerText(),/BR-FP-041|LHDI|2 hrs ago|Scan complete|80%|SOX audit trail/);
    assert.equal(await f.dialog.getByRole('button',{name:/Resolve/}).count(),0);
    await f.dialog.getByRole('button',{name:'Report',exact:true}).click();
    await f.dialog.getByRole('table').waitFor();assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
test('Traceability refresh, gaps and paging keep full-scope totals and never mutate records',async()=>{
  const f=await traceabilityFixture();try{
    await f.dialog.getByRole('button',{name:'Next page',exact:true}).click();await f.dialog.getByRole('heading',{name:'Next-page saved requirement'}).waitFor();
    assert.ok((await f.dialog.innerText()).includes('33%'));
    await f.dialog.getByRole('button',{name:'Saved gaps',exact:true}).click();await f.dialog.getByRole('heading',{name:'Missing links requirement'}).waitFor();
    assert.equal(f.state.reads.at(-1).gaps,'true');assert.equal(f.state.reads.at(-1).after,null);
    await f.dialog.getByRole('button',{name:'Scan saved records',exact:true}).click();await f.dialog.getByRole('heading',{name:'Missing links requirement'}).waitFor();
    assert.equal(f.state.writes.length,0);assert.ok((await f.dialog.innerText()).includes('33%'));
  }finally{await f.context.close();}
});
for(const mode of ['empty','error','wrong-scope'])test(`Traceability ${mode} remains honest without sample rows`,async()=>{
  const f=await traceabilityFixture(mode);try{
    if(mode==='empty'){await f.dialog.getByText('No saved requirements in this scope; no coverage percentage is calculated.',{exact:true}).waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Real saved requirement'}).count(),0);}
    else await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:/Resolve/}).count(),0);assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
test('Traceability review opens the real saved RI session without fabricating a repair',async()=>{
  const f=await traceabilityFixture();try{
    await f.dialog.getByRole('button',{name:'Review Real saved requirement in RI',exact:true}).click();await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByLabel('Traceability selected session').innerText(),'saved-ri-session');assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
test('Traceability All Projects review preserves an older chosen RI session through real chat cleanup',async()=>{
  const f=await traceabilityFixture('ready',true,true);try{
    await f.dialog.getByRole('button',{name:'Review Real saved requirement in RI',exact:true}).click();await f.dialog.waitFor({state:'detached'});
    await f.page.getByRole('heading',{name:'Real saved requirement',exact:true}).waitFor();
    assert.equal(await f.page.getByRole('heading',{name:'Newest RI requirement',exact:true}).count(),0);
    assert.equal(await f.page.getByLabel('Select RI session').inputValue(),'saved-ri-session');
  }finally{await f.context.close();}
});
test('Traceability BA queue shows saved criteria without AI-only, fake-project or batch-approval claims',async()=>{
  const f=await traceabilityFixture('ba',false,true);try{
    await f.dialog.getByRole('button',{name:'Close',exact:true}).click();
    const card=f.page.getByRole('article').filter({hasText:'AC Review Queue'});
    await card.getByText('Saved draft criteria from actual fixture records.',{exact:true}).first().waitFor();
    assert.doesNotMatch(await card.innerText(),/AI-generated|ERP Upgrade|FlowLine|InsightEdge|WorkNest|Batch Approve/);
    await card.getByRole('button',{name:'Review saved criteria',exact:true}).click();await f.dialog.waitFor();
    await f.dialog.getByRole('heading',{name:'Real saved requirement',exact:true}).waitFor();
  }finally{await f.context.close();}
});
test('Traceability Escape dismisses and restores focus',async()=>{
  const f=await traceabilityFixture();try{
    await f.dialog.getByRole('heading',{name:'Real saved requirement'}).waitFor();await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByRole('button',{name:'Open saved traceability'}).evaluate(el=>el===document.activeElement),true);
  }finally{await f.context.close();}
});
for(const boundary of ['project','workspace','persona','account','environment','authentication'])test(`Traceability discards pending responses on ${boundary} change`,async()=>{
  const f=await traceabilityFixture();try{
    await f.dialog.getByRole('heading',{name:'Real saved requirement'}).waitFor();f.state.delay=200;
    await f.dialog.getByRole('button',{name:'Scan saved records',exact:true}).click();await f.page.getByRole('button',{name:`Change trace ${boundary}`,exact:true}).click();
    await f.dialog.waitFor({state:'detached'});await f.page.waitForTimeout(300);
    assert.equal(await f.page.getByRole('heading',{name:'Real saved requirement'}).count(),0);assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

async function meetingFixture(mode='ready'){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const state={rows:[],writes:[],links:[],delay:0};
  const quote='The service must retain an audit entry for every failed import.';
  const signal={id:'signal-1',kind:'requirement',summary:'Proposed audit trail',quote,status:'proposed',start:6,end:6+quote.length};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url()),path=url.pathname;
    if(path==='/api/ri/sessions')return route.fulfill({json:[{id:'session-1',title:'Saved requirement',project_id:'browser-fixture',workspace_id:'workspace-fixture',project_name:'Browser fixture',status:'draft',updated_at:'2026-10-21T00:00:00Z'}]});
    if(path==='/api/ri/sessions/session-1')return route.fulfill({json:{id:'session-1',title:'Saved requirement',project_id:'browser-fixture',workspace_id:'workspace-fixture',project_name:'Browser fixture',status:'draft',updated_at:'2026-10-21T00:00:00Z',requirement:{id:'requirement-1'}}});
    if(!path.includes('/meeting-transcripts'))return route.fulfill({json:[]});
    if(state.delay)await new Promise(resolve=>setTimeout(resolve,state.delay));
    const root='/api/projects/browser-fixture/meeting-transcripts';
    if(req.method()!=='GET')state.writes.push({path,body:req.postDataJSON?.()});
    if(req.method()==='POST'&&path===root){
      const body=req.postDataJSON();
      if(!/\.(txt|vtt|srt)$/.test(body.filename))return route.fulfill({status:422,json:{detail:'Only text transcripts are supported.'}});
      const row={id:'transcript-1',project_id:'browser-fixture',workspace_id:'workspace-fixture',filename:body.filename,status:'uploaded',characters:body.content.length,signal_count:0,error:null,created_at:'2026-10-21T00:00:00Z',updated_at:'2026-10-21T00:00:00Z'};
      state.rows=[row];return route.fulfill({status:201,json:row});
    }
    if(path.endsWith('/process')){
      if(mode==='queue-error')return route.fulfill({status:503,json:{detail:'Could not queue extraction. Transcript remains saved.'}});
      state.rows[0]={...state.rows[0],status:mode==='provider-error'?'failed':'completed',signal_count:mode==='provider-error'?0:1,error:mode==='provider-error'?'Extraction failed. Check model availability and access, then review consent and retry.':null};
      return route.fulfill({status:202,json:state.rows[0]});
    }
    if(path.endsWith('/signals/signal-1/links')){state.links=[{id:'link-1',signal_id:'signal-1',requirement_id:req.postDataJSON().requirement_id,title:'Saved requirement'}];return route.fulfill({status:201,json:{linked:true}});}
    if(req.method()==='DELETE'){state.links=[];return route.fulfill({json:{unlinked:true}});}
    if(path.endsWith('/transcript-1'))return route.fulfill({json:{...state.rows[0],signals:state.rows[0].status==='completed'?[signal]:[],links:state.links}});
    return route.fulfill({json:{project_id:mode==='wrong-scope'?'other-project':'browser-fixture',workspace_id:'workspace-fixture',transcripts:state.rows,next_cursor:null,model_route:{ready:mode!=='unconfigured',host:'model.invalid',model:'test-model',fingerprint:'a'.repeat(64)}}});
  });
  await page.goto(`${origin}/?view=meeting-transcripts`);
  await page.getByRole('button',{name:'Open meeting records'}).click();
  const dialog=page.getByRole('dialog',{name:'Meeting intelligence',exact:true});
  return {context,page,state,dialog};
}
async function uploadMeeting(f,filename='disposable.txt'){
  await f.dialog.getByRole('button',{name:'Upload',exact:true}).click();
  await f.dialog.getByLabel('Text transcript').setInputFiles({name:filename,mimeType:'text/plain',buffer:Buffer.from('Alex: The service must retain an audit entry for every failed import.')});
  await f.dialog.getByRole('button',{name:'Save transcript',exact:true}).click();
  if(filename.endsWith('.txt'))await f.dialog.getByRole('button',{name:filename,exact:true}).waitFor();
}
test('Meeting intake saves real text without automatic model consent or invented signals',async()=>{
  const f=await meetingFixture();try{
    await uploadMeeting(f);
    assert.equal(f.state.writes.length,1);assert.equal(f.state.rows[0].status,'uploaded');
    assert.ok((await f.dialog.getByRole('button',{name:'disposable.txt',exact:true}).boundingBox()).width>90,'Transcript filename must not be clipped into an icon-sized dashboard button');
    assert.ok((await f.dialog.getByRole('button',{name:'Extract proposals from disposable.txt'}).boundingBox()).width>180,'Extraction action must have a readable label');
    assert.equal(await f.dialog.getByRole('button',{name:'Extract proposals from disposable.txt'}).isDisabled(),true);
    assert.doesNotMatch(await f.dialog.innerText(),/Q3 Billing Sync|GDPR deletion|Zoom Connected|52 min/);
    await f.dialog.getByRole('button',{name:'Close',exact:true}).click();
    await f.page.getByRole('button',{name:'Open meeting records'}).click();
    await f.dialog.getByRole('button',{name:'disposable.txt',exact:true}).waitFor();
    assert.equal(f.state.writes.length,1);
  }finally{await f.context.close();}
});
test('Meeting source-quoted proposals link and unlink the actual same-project requirement',async()=>{
  const f=await meetingFixture();try{
    await uploadMeeting(f);
    await f.dialog.getByRole('checkbox').check();
    await f.dialog.getByRole('button',{name:'Extract proposals from disposable.txt'}).click();
    await f.dialog.getByRole('button',{name:'disposable.txt',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'Proposed requirement',exact:true}).waitFor();
    assert.ok((await f.dialog.locator('blockquote').innerText()).includes('every failed import.'));
    await f.dialog.getByLabel('Existing project requirement').selectOption('session-1');
    await f.dialog.getByRole('button',{name:'Link proposed signal'}).click();
    await f.dialog.getByRole('button',{name:'Unlink reference'}).waitFor();
    assert.equal(f.state.links[0].requirement_id,'requirement-1');
    await f.dialog.getByRole('button',{name:'Unlink reference'}).click();
    await f.dialog.getByRole('button',{name:'Unlink reference'}).waitFor({state:'detached'});
  }finally{await f.context.close();}
});
for(const mode of ['provider-error','queue-error'])test(`Meeting ${mode} is honest and retains saved upload`,async()=>{
  const f=await meetingFixture(mode);try{
    await uploadMeeting(f);await f.dialog.getByRole('checkbox').check();await f.dialog.getByRole('button',{name:'Extract proposals from disposable.txt'}).click();
    await f.dialog.getByRole('alert').first().waitFor();assert.equal(f.state.rows.length,1);assert.equal(f.state.links.length,0);
    assert.equal(await f.dialog.getByRole('heading',{name:'Proposed requirement',exact:true}).count(),0);
  }finally{await f.context.close();}
});
for(const mode of ['wrong-scope','unconfigured'])test(`Meeting ${mode} does not offer a fake extraction`,async()=>{
  const f=await meetingFixture(mode);try{
    if(mode==='wrong-scope')await f.dialog.getByRole('alert').waitFor();else{await f.dialog.getByText(/Extraction unavailable/).waitFor();assert.equal(await f.dialog.getByRole('checkbox').isDisabled(),true);}
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});
for(const button of ['Switch meeting project','Switch meeting persona'])test(`Meeting closes and discards late data on ${button}`,async()=>{
  const f=await meetingFixture();try{
    await uploadMeeting(f);f.state.delay=200;
    await f.dialog.getByRole('button',{name:'Refresh saved status'}).click();await f.page.getByRole('button',{name:button}).click();
    await f.dialog.waitFor({state:'detached'});await f.page.waitForTimeout(300);assert.equal(await f.page.getByText('Proposed audit trail',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

const riPrompts=[['New requirement session','Requirements Inventory'],['Review story completeness','Completeness Score'],
  ['Check for conflicts','Conflict Radar'],['Enhance vague stories','Enhancement Queue'],['Map compliance tags','Compliance Tags'],['Analyse transcript','Meeting Intelligence']];
async function riPromptFixture(mode='ready') {
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const state={writes:[],titles:[],delay:0};
  await context.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname;
    if(path==='/api/cards/live'){
      const body=req.postDataJSON();state.titles.push(...(body.card_titles??[]));
      const value=body.project_id==='project-b'?'17':'0';
      const card=(title,id)=>({id:id??title,card_instance_id:id,title,metric:title==='Risk Assessment'?{value:'N/A',label:'recorded risk assessment'}:{value,label:'measured fixture records'},description:'Imported fixture evidence only.',
        status_line:'Current persisted fixture snapshot',source:'project_live_data',provenance:{project_id:body.project_id,workspace_id:body.workspace_id},details:[{label:'Transcript processing',value:'N/A: no extracted transcript signals'}]});
      const payload={project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances??[]).map(i=>card(i.title,i.id)),...(body.card_titles??[]).map(title=>card(title))]};
      if(state.delay)await new Promise(resolve=>setTimeout(resolve,state.delay));
      if(mode==='error')return route.fulfill({status:503,json:{detail:'Prompt evidence unavailable'}});
      return route.fulfill({json:payload});
    }
    if(req.method()!=='GET')state.writes.push(path);
    return route.fulfill({json:[]});
  });
  await page.goto(`${origin}/?view=${mode==='dashboard'?'ri-prompt-dashboard':'ri-prompts'}`);
  if(mode==='error')await page.getByText('Live metrics unavailable: Prompt evidence unavailable',{exact:true}).waitFor();
  else await page.getByText('Project selected · mapped API data is shown; unavailable metrics remain N/A',{exact:true}).waitFor();
  return {context,page,state};
}

for(const [label,title] of riPrompts)test(`RI guidance uses scoped evidence for ${label}`,async()=>{
  const f=await riPromptFixture();
  try{
    await f.page.getByRole('button',{name:label,exact:true}).click();
    const text=await f.page.getByLabel('Loaded prompt context').innerText();
    assert.ok(text.includes(`Selected card: ${title}`));
    assert.ok(text.includes('Fixture workspace / Browser fixture / Dev'));
    assert.ok(text.includes('Card value: 0 measured fixture records'));
    assert.doesNotMatch(text,/REQ-142|BR-08|JIRA-8842|Q3 Billing Sync|I.ve processed|Draft complete/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

test('RI guidance phase navigation does not claim generated artifacts or confirmed rules',async()=>{
  const f=await riPromptFixture();
  try{
    await f.page.getByRole('button',{name:'New requirement session',exact:true}).click();
    for(const phase of ['CLARIFY','CHALLENGE','DRAFT'])await f.page.getByRole('button',{name:`Advance to ${phase}`,exact:true}).click();
    const text=await f.page.getByLabel('Loaded prompt context').innerText();
    assert.ok(text.includes('Guidance only'));
    assert.doesNotMatch(text,/Draft complete|REQ-NEW|BR-08|3 ACs generated|Ready to push/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

test('RI guidance has explicit unavailable evidence when the card API fails',async()=>{
  const f=await riPromptFixture('error');
  try{
    await f.page.getByRole('button',{name:'Check for conflicts',exact:true}).click();
    const text=await f.page.getByLabel('Loaded prompt context').innerText();
    assert.ok(text.includes('Card value: N/A'));
    assert.ok(text.includes('No sample card values are supplied'));
    assert.doesNotMatch(text,/REQ-142|BR-08|1 active conflict/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

test('RI guidance clears old project context before accepting the next prompt',async()=>{
  const f=await riPromptFixture();
  try{
    await f.page.getByRole('button',{name:'Check for conflicts',exact:true}).click();
    f.state.delay=200;
    await f.page.getByRole('button',{name:'Select prompt Project B',exact:true}).click();
    await f.page.waitForTimeout(60);
    assert.doesNotMatch(await f.page.getByLabel('Loaded prompt context').innerText(),/Browser fixture/);
    await f.page.getByText('Project selected · mapped API data is shown; unavailable metrics remain N/A',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Check for conflicts',exact:true}).click();
    const text=await f.page.getByLabel('Loaded prompt context').innerText();
    assert.ok(text.includes('Project B'));
    assert.ok(text.includes('17 measured fixture records'));
    assert.doesNotMatch(text,/Browser fixture/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

test('RI guidance dashboard meeting action does not redirect Developer or invent a transcript',async()=>{
  const f=await riPromptFixture('dashboard');
  try{
    await f.page.getByRole('article').filter({hasText:'Design & Dev Sync'}).getByRole('button',{name:'Ask RI',exact:true}).click();
    const text=await f.page.getByLabel('Loaded prompt context').innerText();
    assert.ok(text.includes('Selected card: Design & Dev Sync'));
    assert.ok(text.includes('"view":"dashboard"'));
    assert.doesNotMatch(text,/processed the Design|3 potential tasks|worknest/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

async function dashboardHealthFixture(mode='ready') {
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(5000);
  const state={writes:[],delay:mode==='late'?350:0,started:0};
  await context.route('**/api/**',async route=>{
    const req=route.request(),path=new URL(req.url()).pathname;
    if(path==='/api/cards/live'){
      state.started++;
      const body=req.postDataJSON(),other=body.project_id==='project-b';
      const rows={
        'Workspace Members':{value:other?'1':'3',details:[{label:'Active members',value:other?'1':'2'},{label:'Inactive members',value:other?'0':'1'},{label:'Pending invitations',value:other?'0':'1'},
          {label:other?'Role: Release Manager':'Role: Developer',value:other?'1 active / 0 inactive':'1 active / 1 inactive'}]},
        'RBAC & Security':{value:other?'1':'2',details:[{label:other?'Release Manager':'Developer',value:other?'1 active / 0 inactive':'1 active / 1 inactive'}]},
        'Workspace Overview':{value:other?'1':'4',details:[]},
        'Integration Health':{value:other?'0/1':'1/2',details:[{label:other?'Azure DevOps':'GitHub',value:other?'Running':'Completed · 23 saved'},...other?[]:[{label:'Slack',value:'Failed'}]]},
      };
      const payload={project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances??[]).map(instance=>{
        const data=rows[instance.title];
        return {id:instance.id,card_instance_id:instance.id,title:instance.title,metric:{value:data?.value??'N/A',label:'saved evidence'},
          description:data?'Persisted fixture evidence, not sample metrics.':'No evidence available.',status_line:'Latest persisted source outcomes only.',source:'project_live_data',details:mode==='missing-details'?[]:data?.details??[]};
      })};
      const delay=state.delay;if(delay)await new Promise(resolve=>setTimeout(resolve,delay));
      if(mode==='error')return route.fulfill({status:503,json:{detail:'Card evidence unavailable'}});
      return route.fulfill({json:payload});
    }
    if(req.method()!=='GET')state.writes.push(path);
    if(path.endsWith('/members'))return route.fulfill({json:{workspace_id:'workspace-fixture',members:[{id:'member-1',name:'Fixture member',role:'Admin',active:true,joined_at:'2026-10-21T00:00:00Z'}],next_cursor:null}});
    return route.fulfill({json:{status:'ok',cards:[],providers:[],connections:[]}});
  });
  await page.goto(`${origin}/?view=dashboard-health`);
  const card=title=>page.locator('article.card').filter({has:page.getByText(title,{exact:true})});
  await card('Workspace Members').waitFor();
  return {context,page,state,card};
}

test('Dashboard health shows measured membership roles and source outcomes',async()=>{
  const f=await dashboardHealthFixture();
  try{
    await f.card('Workspace Members').getByText('1 active / 1 inactive',{exact:true}).waitFor();
    assert.match(await f.card('Workspace Members').innerText(),/Active members\s+2/);
    assert.match(await f.card('Workspace Members').innerText(),/Pending invitations\s+1/);
    assert.match(await f.card('RBAC & Security').innerText(),/Developer\s+1 active \/ 1 inactive/);
    await f.card('Integration Health').getByText('Completed · 23 saved',{exact:true}).waitFor();
    assert.match(await f.card('Integration Health').innerText(),/Slack\s+Failed/);
    assert.doesNotMatch(await f.card('Integration Health').innerText(),/Freshness: N\/A|Connected sources: N\/A/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

test('Dashboard health opens the real read-only member directory',async()=>{
  const f=await dashboardHealthFixture();
  try{
    await f.card('Workspace Members').getByRole('button',{name:'View members',exact:true}).click();
    await f.page.getByRole('dialog',{name:'Workspace members',exact:true}).getByText('Fixture member',{exact:true}).waitFor();
    await f.page.keyboard.press('Escape');
    assert.equal(await f.page.getByRole('dialog',{name:'Workspace members',exact:true}).count(),0);
    await f.card('RBAC & Security').getByRole('button',{name:'View role assignments',exact:true}).click();
    await f.page.getByRole('dialog',{name:'Workspace members',exact:true}).getByText('Fixture member',{exact:true}).waitFor();
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

test('Dashboard health sync actions use project settings instead of a preview',async()=>{
  const f=await dashboardHealthFixture();
  try{
    await f.card('Integration Health').getByRole('button',{name:'View sync status',exact:true}).click();
    assert.match(await f.page.getByLabel('Dashboard scope').innerText(),/projectsettings/);
    assert.match(await f.page.getByLabel('Dashboard scope').innerText(),/browser-fixture/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

for(const mode of ['error','missing-details'])test(`Dashboard health keeps unavailable details honest for ${mode}`,async()=>{
  const f=await dashboardHealthFixture(mode);
  try{
    await f.page.waitForTimeout(150);
    assert.equal(await f.card('Workspace Members').getByText('1 active / 1 inactive',{exact:true}).count(),0);
    assert.equal(await f.card('Integration Health').getByText('Completed · 23 saved',{exact:true}).count(),0);
    assert.match(await f.card('Workspace Members').innerText(),/N\/A/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

test('Dashboard health ignores an old workspace response after switching projects',async()=>{
  const f=await dashboardHealthFixture('late');
  try{
    for(let i=0;i<40&&!f.state.started;i++)await f.page.waitForTimeout(10);
    assert.ok(f.state.started);
    await f.page.getByRole('button',{name:'Select health Project B',exact:true}).click();
    await f.card('Integration Health').getByText('Azure DevOps',{exact:true}).waitFor();
    assert.match(await f.card('Integration Health').innerText(),/Running/);
    assert.doesNotMatch(await f.card('Integration Health').innerText(),/GitHub|Slack|23 saved/);
    assert.doesNotMatch(await f.card('Workspace Members').innerText(),/Role: Developer|1 active \/ 1 inactive/);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

test('Dashboard health requires one project for integration settings actions',async()=>{
  const f=await dashboardHealthFixture();
  try{
    await f.page.getByRole('button',{name:'Select health workspace',exact:true}).click();
    assert.equal(await f.card('Integration Health').getByRole('button',{name:'View sync status',exact:true}).isEnabled(),false);
    assert.equal(await f.card('Integration Health').getByRole('button',{name:'Manage Integrations',exact:true}).isEnabled(),false);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

async function riWorkflowFixture(mode='slow') {
  const context=await browser.newContext();
  const page=await context.newPage();page.setDefaultTimeout(5000);
  const state={writes:[],reads:[],release:null,writeRelease:null,cardReads:0,created:[],catalogPins:[]};
  const detail=id=>({id,title:id,status:'draft',updated_at:'2026-10-21T00:00:00Z',project_id:id==='C'?'project-b':'browser-fixture',workspace_id:'workspace-fixture',project_name:'RI fixture',requirement:{id:`req-${id}`,title:`Requirement ${id}`,description:`Source ${id}`,status:'draft'},
    acceptance_criteria:[],generated_test_cases:[],conflicts:[],analysis_runs:mode==='failed-analysis'?[{id:'failed-run',status:'failed',error_message:'The model provider refused this analysis.'}]:[],can_review_generated_test_cases:false,can_approve_generated_test_cases:false});
  await context.route('**/api/**',async route=>{
    const request=route.request(),path=new URL(request.url()).pathname;
    if(path==='/api/cards/live'){state.cardReads++;return route.fulfill({json:{cards:[]}});}
    if(request.method()!=='GET')state.writes.push({path,body:request.postDataJSON()});
    if(path==='/api/ri/sessions'){
      if(request.method()==='POST'){
        state.created.push('D');
        return route.fulfill({status:201,json:detail('D')});
      }
      const project=new URL(request.url()).searchParams.get('project_id');
      const pin=new URL(request.url()).searchParams.get('include_session_id');state.catalogPins.push(pin);
      if(mode==='historical')return route.fulfill({json:[...Array.from({length:100},(_,i)=>detail('new-'+i)),...(pin==='older-session'?[detail(pin)]:[])]});
      return route.fulfill({json:(project==='project-b'?['C']:[...state.created,'A','B']).map(id=>({...detail(id),
        project_id:mode==='foreign-catalog'?'foreign-project':detail(id).project_id,status:'draft',updated_at:'2026-10-21T00:00:00Z'}))});
    }
    if(path.startsWith('/api/ri/requirements/')&&request.method()==='PUT'){
      await new Promise(resolve=>{state.writeRelease=resolve;});
      return route.fulfill({json:{drift_detected:0,drift_resolved:0}});
    }
    if(path.startsWith('/api/ri/sessions/')){
      const id=path.split('/').at(-1);state.reads.push(id);
      if(id==='B'){
        await new Promise(resolve=>{state.release=resolve;});
        if(mode==='error')return route.fulfill({status:503,json:{detail:'Session B unavailable'}});
      }
      return route.fulfill({json:{...detail(id),...(mode==='foreign-detail'?{project_id:'foreign-project'}:{})}});
    }
    return route.fulfill({json:{}});
  });
  await page.goto(`${origin}/?view=${mode==='dashboard'?'ri-dashboard':mode==='new-story'?'ri-new-story':'ri-workflow'}${mode==='no-scope'?'&no-scope':''}${mode==='historical'?'#/intelligence/browser-fixture?ri_session=older-session':''}`);
  if(mode==='dashboard')await page.getByText('RI fixture · A',{exact:true}).waitFor();
  else if(!['foreign-catalog','foreign-detail','no-scope'].includes(mode))await page.getByRole('heading',{name:mode==='historical'?'Requirement older-session':'Requirement A',exact:true}).waitFor();
  return {context,page,state};
}

test('RI session history reopens a session older than the editor catalog limit and preserves it on refresh',async()=>{
  const f=await riWorkflowFixture('historical');
  try{
    assert.ok(f.state.catalogPins.includes('older-session'));
    await f.page.reload();await f.page.getByRole('heading',{name:'Requirement older-session',exact:true}).waitFor();
    assert.equal(await f.page.getByRole('heading',{name:'Requirement new-0',exact:true}).count(),0);assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

for(const mode of ['slow','error'])test(`RI workflow hides old source while next session is ${mode}`,async()=>{
  const f=await riWorkflowFixture(mode);
  try{
    await f.page.getByRole('button',{name:'Edit source',exact:true}).click();
    await f.page.getByRole('textbox',{name:'Description',exact:true}).fill('Unsaved source A');
    await f.page.getByRole('combobox',{name:'Select RI session'}).selectOption('B');
    await f.page.waitForTimeout(100);
    assert.equal(await f.page.getByRole('button',{name:'Save source',exact:true}).count(),0,'Old session edit must not target the newly selected session');
    assert.equal(await f.page.getByText('Source A',{exact:true}).count(),0);
    assert.equal(f.state.writes.length,0);
    f.state.release();
    if(mode==='error'){
      await f.page.getByText('Session B unavailable',{exact:true}).waitFor();
      assert.equal(await f.page.getByRole('button',{name:'Analyze with RI',exact:true}).count(),0);
    }else{
      await f.page.getByRole('heading',{name:'Requirement B',exact:true}).waitFor();
      await f.page.getByRole('button',{name:'Edit source',exact:true}).click();
      assert.equal(await f.page.getByRole('textbox',{name:'Description',exact:true}).inputValue(),'Source B');
    }
  }finally{f.state.release?.();await f.context.close();}
});

test('RI workflow keeps a pending save bound to its original session',async()=>{
  const f=await riWorkflowFixture();
  try{
    await f.page.getByRole('button',{name:'Edit source',exact:true}).click();
    await f.page.getByRole('textbox',{name:'Description',exact:true}).fill('Saved source A');
    await f.page.getByRole('button',{name:'Save source',exact:true}).click();
    for(let i=0;i<40&&!f.state.writeRelease;i++)await f.page.waitForTimeout(25);
    assert.ok(f.state.writeRelease,'Save request started');
    await f.page.getByRole('combobox',{name:'Select RI session'}).selectOption('B');
    for(let i=0;i<40&&!f.state.release;i++)await f.page.waitForTimeout(25);
    f.state.release();
    await f.page.getByRole('heading',{name:'Requirement B',exact:true}).waitFor();
    f.state.writeRelease();
    await f.page.waitForTimeout(150);
    assert.equal(await f.page.getByRole('heading',{name:'Requirement A',exact:true}).count(),0);
    assert.equal(await f.page.getByRole('heading',{name:'Requirement B',exact:true}).count(),1);
    assert.deepEqual(f.state.writes,[{path:'/api/ri/requirements/req-A',body:{title:'Requirement A',description:'Saved source A'}}]);
    assert.equal(f.state.reads.filter(id=>id==='A').length,1,'Late A save must not refresh the new editor');
  }finally{f.state.release?.();f.state.writeRelease?.();await f.context.close();}
});

test('RI workflow refreshes card evidence after saving a source',async()=>{
  const f=await riWorkflowFixture();
  try{
    const before=f.state.cardReads;
    await f.page.getByRole('button',{name:'Edit source',exact:true}).click();
    await f.page.getByRole('textbox',{name:'Description',exact:true}).fill('Updated A');
    await f.page.getByRole('button',{name:'Save source',exact:true}).click();
    for(let i=0;i<40&&!f.state.writeRelease;i++)await f.page.waitForTimeout(25);
    assert.ok(f.state.writeRelease);f.state.writeRelease();
    await f.page.getByText(/Requirement saved\./).waitFor();
    for(let i=0;i<40&&f.state.cardReads<=before;i++)await f.page.waitForTimeout(25);
    assert.ok(f.state.cardReads>before,'Card API must be refreshed without a page reload');
  }finally{f.state.writeRelease?.();await f.context.close();}
});

test('RI workflow filters sessions and discards late detail when switching projects',async()=>{
  const f=await riWorkflowFixture();
  try{
    await f.page.getByRole('combobox',{name:'Select RI session'}).selectOption('B');
    for(let i=0;i<40&&!f.state.release;i++)await f.page.waitForTimeout(25);
    assert.ok(f.state.release);
    await f.page.getByRole('button',{name:'Select RI Project B',exact:true}).click();
    await f.page.getByRole('heading',{name:'Requirement C',exact:true}).waitFor();
    f.state.release();await f.page.waitForTimeout(100);
    assert.equal(await f.page.getByRole('heading',{name:'Requirement B',exact:true}).count(),0);
    assert.equal(await f.page.getByRole('combobox',{name:'Select RI session'}).inputValue(),'C');
    assert.doesNotMatch(await f.page.getByRole('combobox',{name:'Select RI session'}).innerText(),/RI fixture.*[AB]/);
    assert.equal(f.state.writes.length,0);
  }finally{f.state.release?.();await f.context.close();}
});

for(const mode of ['foreign-catalog','foreign-detail'])test(`RI workflow refuses ${mode} data instead of showing another project`,async()=>{
  const f=await riWorkflowFixture(mode);
  try{
    await f.page.getByText('RI session does not belong to the selected project.',{exact:true}).waitFor();
    assert.equal(await f.page.getByRole('button',{name:'Edit source',exact:true}).count(),0);
    assert.equal(await f.page.getByRole('button',{name:'Analyze with RI',exact:true}).count(),0);
    assert.equal(f.state.writes.length,0);
    if(mode==='foreign-catalog')assert.equal(f.state.reads.length,0,'Do not request detail from an invalid catalog');
  }finally{await f.context.close();}
});

test('RI workflow requires a selected project and does not create one by name',async()=>{
  const f=await riWorkflowFixture('no-scope');
  try{
    await f.page.getByText('Select an existing project to manage its RI requirements.',{exact:true}).waitFor();
    assert.equal(await f.page.getByRole('button',{name:'New requirement',exact:true}).count(),0);
    assert.equal(f.state.reads.length,0);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

test('RI workflow retains the persisted analysis failure after reload',async()=>{
  const f=await riWorkflowFixture('failed-analysis');
  try{
    await f.page.getByRole('alert').filter({hasText:'The model provider refused this analysis.'}).waitFor();
    await f.page.reload();
    await f.page.getByRole('alert').filter({hasText:'The model provider refused this analysis.'}).waitFor();
    await f.page.getByText('No conflicts were saved. Run a successful analysis and review the source requirements.',{exact:true}).waitFor();
    assert.equal(f.state.writes.length,0);
    assert.equal(await f.page.getByText('Run analysis to generate test cases linked to these acceptance criteria.',{exact:true}).count(),1);
  }finally{await f.context.close();}
});

test('RI workflow creates in the selected project ID with read-only scope names',async()=>{
  const f=await riWorkflowFixture();
  try{
    await f.page.getByRole('button',{name:'New requirement',exact:true}).click();
    assert.equal(await f.page.getByRole('textbox',{name:'Workspace',exact:true}).isEditable(),false);
    assert.equal(await f.page.getByRole('textbox',{name:'Project',exact:true}).isEditable(),false);
    await f.page.getByRole('textbox',{name:'Requirement title',exact:true}).fill('Scoped requirement');
    await f.page.getByRole('textbox',{name:'Description',exact:true}).fill('Saved in the selected existing project.');
    await f.page.getByRole('button',{name:'Create session',exact:true}).click();
    await f.page.getByRole('heading',{name:'Requirement D',exact:true}).waitFor();
    assert.equal(await f.page.getByRole('combobox',{name:'Select RI session'}).inputValue(),'D');
    assert.equal(f.state.writes.length,1);
    assert.deepEqual(f.state.writes[0],{path:'/api/ri/sessions',body:{project_id:'browser-fixture',workspace_name:'RI workspace',project_name:'RI fixture',title:'Scoped requirement',description:'Saved in the selected existing project.'}});
  }finally{await f.context.close();}
});

test('New Story opens the real RI requirement workflow and closes on project switch',async()=>{
  const f=await riWorkflowFixture('new-story');
  try {
    const dialog=f.page.getByRole('dialog',{name:'Create RI requirement'});
    await dialog.getByText(/does not create or publish a Jira, Azure DevOps, or GitLab work item/).waitFor();
    await dialog.getByRole('button',{name:'New requirement',exact:true}).click();
    await dialog.getByRole('textbox',{name:'Requirement title'}).fill('Scoped requirement');
    await dialog.getByRole('textbox',{name:'Description',exact:true}).fill('Saved in the selected existing project.');
    await dialog.getByRole('button',{name:'Create session',exact:true}).click();
    await dialog.getByRole('heading',{name:'Requirement D',exact:true}).waitFor();
    assert.equal(f.state.writes.length,1);
    assert.equal(f.state.writes[0].body.project_id,'browser-fixture');
    await f.page.getByRole('button',{name:'Select RI Project B'}).dispatchEvent('click');
    await dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

for(const section of ['dashboard','intelligence'])test(`Story Inbox ${section} requests a selected project before creating a requirement`,async()=>{
  const f=await dashboardRefreshFixture('BA / PO','workspace',section);
  try {
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Story Inbox',{exact:true})});
    await card.getByRole('button',{name:'Create RI requirement',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Create RI requirement'});
    await dialog.getByText('Select an existing project to manage its RI requirements.').waitFor();
    assert.equal(await dialog.getByRole('button',{name:'Create session'}).count(),0);
    assert.equal(f.state.writes,0);
  } finally { await f.context.close(); }
});

test('RI workflow dashboard session links follow the selected project',async()=>{
  const f=await riWorkflowFixture('dashboard');
  try{
    await f.page.getByRole('button',{name:'Select RI Project B',exact:true}).click();
    await f.page.getByText('RI fixture · C',{exact:true}).waitFor();
    assert.equal(await f.page.getByText('RI fixture · A',{exact:true}).count(),0);
    assert.equal(await f.page.getByText('RI fixture · B',{exact:true}).count(),0);
    assert.equal(f.state.writes.length,0);
  }finally{await f.context.close();}
});

async function startupFixture(mode='existing') {
  const context=await browser.newContext();
  const page=await context.newPage();page.setDefaultTimeout(5000);
  if(mode==='no-catalog')await page.route('**/assets/*.js',route=>route.fulfill({contentType:'text/javascript',body:'/* Failed fixture application bootstrap. */'}));
  const state={mode,delay:250,calls:0,writes:0};
  let started,catalogDeadline;
  const catalogStarted=new Promise((resolve,reject)=>{
    started=resolve;
    catalogDeadline=setTimeout(()=>reject(new Error('Workspace catalog request did not start.')),5000);
  });
  await context.route('**/api/**',async route=>{
    const req=route.request();
    if(req.method()!=='GET')state.writes++;
    if(new URL(req.url()).pathname==='/api/onboarding/workspaces'){
      state.calls++;
      started();
      const mode=state.mode;
      await new Promise(resolve=>setTimeout(resolve,state.delay));
      if(mode==='error')return route.fulfill({status:503,json:{detail:'Catalog unavailable'}});
      if(mode==='malformed')return route.fulfill({json:{wrong:[]}});
      return route.fulfill({json:{workspaces:mode==='empty'?[]:[{id:'startup-workspace',name:'Saved workspace',can_manage_projects:false,projects:[]}]}});
    }
    return route.fulfill({json:{providers:[],integrations:[],connections:[],cards:[]}});
  });
  try{
    await Promise.all([page.goto(`${origin}/?view=startup`),catalogStarted]);
  }catch(cause){
    await context.close();
    throw new Error('The workspace catalog request did not start during application bootstrap.',{cause});
  }finally{clearTimeout(catalogDeadline);}
  return {context,page,state};
}

test('Startup fixture fails promptly when application bootstrap never requests its catalog',{timeout:10000},async()=>{
  await assert.rejects(startupFixture('no-catalog'),/catalog|Timeout/i);
});

for(const mode of ['existing','error','malformed'])test(`Startup onboarding does not demand project creation for ${mode} catalog`,async()=>{
  const f=await startupFixture(mode);
  try{
    assert.equal(await f.page.getByRole('heading',{name:"Let's set up your project"}).count(),0);
    await f.page.waitForTimeout(450);
    assert.equal(await f.page.getByRole('heading',{name:"Let's set up your project"}).count(),0);
    assert.equal(f.state.writes,0);
    assert.match(await f.page.getByLabel('Startup draft').innerText(),/Saved startup draft/);
    if(mode==='existing'){
      await f.page.getByRole('button',{name:'Sign in again',exact:true}).click();
      await f.page.waitForTimeout(450);
      assert.equal(await f.page.getByRole('heading',{name:"Let's set up your project"}).count(),0);
    }
  }finally{await f.context.close();}
});

test('Startup onboarding preserves explicitly opened configuration while catalog loads',async()=>{
  const f=await startupFixture();
  try{
    await f.page.getByRole('button',{name:'Open configuration',exact:true}).click();
    await f.page.getByRole('heading',{name:"Let's set up your project"}).waitFor();
    await f.page.waitForTimeout(450);
    assert.equal(await f.page.getByRole('heading',{name:"Let's set up your project"}).count(),1);
    assert.match(await f.page.getByLabel('Startup draft').innerText(),/Saved startup draft/);
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Startup onboarding ignores a late empty catalog from a different account',async()=>{
  const f=await startupFixture('empty');
  try{
    assert.ok(f.state.calls>0,'The old account catalog request must already be pending');
    f.state.mode='existing';
    await f.page.getByRole('button',{name:'Switch startup account',exact:true}).click();
    await f.page.waitForTimeout(550);
    assert.equal(await f.page.getByRole('heading',{name:"Let's set up your project"}).count(),0);
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Startup onboarding waits for a confirmed empty catalog, allows cancel, and preserves explicit configuration',async()=>{
  const f=await startupFixture('empty');
  try{
    assert.equal(await f.page.getByRole('heading',{name:"Let's set up your project"}).count(),0);
    await f.page.getByRole('heading',{name:"Let's set up your project"}).waitFor();
    await f.page.getByRole('button',{name:'Cancel',exact:true}).click();
    await f.page.waitForTimeout(350);
    assert.equal(await f.page.getByRole('heading',{name:"Let's set up your project"}).count(),0);
    f.state.mode='existing';
    await f.page.getByRole('button',{name:'Open configuration',exact:true}).click();
    await f.page.getByRole('heading',{name:"Let's set up your project"}).waitFor();
    await f.page.waitForTimeout(350);
    assert.equal(await f.page.getByRole('heading',{name:"Let's set up your project"}).count(),1);
    assert.equal(f.state.writes,0);
    assert.match(await f.page.getByLabel('Startup draft').innerText(),/Saved startup draft/);
  }finally{await f.context.close();}
});

async function projectCreationFixture(entry='admin',mode='ready',onboarding=false) {
  const context=await browser.newContext();
  const page=await context.newPage();page.setDefaultTimeout(5000);
  const state={mode,readDelay:0,writeDelay:0,calls:[],createdWorkspaces:[],projects:[{id:'existing-project',name:'Existing project',slug:'existing-project'},{id:'other-project',name:'Other project',slug:'other-project'}]};
  await context.route('**/api/**',async route=>{
    const request=route.request(),method=request.method(),path=new URL(request.url()).pathname;
    const body=['POST','PUT'].includes(method)?request.postDataJSON():undefined;
    state.calls.push({method,path,body});
    if(path==='/api/onboarding/workspaces'){
      const current=state.mode;
      if(state.readDelay)await new Promise(resolve=>setTimeout(resolve,state.readDelay));
      if(current==='error')return route.fulfill({status:503,json:{detail:'Workspace inventory unavailable'}});
      if(current==='malformed')return route.fulfill({status:200,json:{wrong:[]}});
      return route.fulfill({status:200,json:{workspaces:[{id:current==='missing'?'foreign-workspace':'creation-workspace',name:'Creation workspace',can_manage_projects:current!=='denied',projects:state.projects},
        {id:'other-workspace',name:'Other workspace',can_manage_projects:true,projects:[]},...state.createdWorkspaces]}});
    }
    if(path==='/api/onboarding/project'&&method==='POST'){
      if(state.mode==='conflict')return route.fulfill({status:409,json:{detail:'A project with this name or route already exists.'}});
      const updating=Boolean(body.project_id);
      const project={id:updating?body.project_id:'new-created-project',name:body.project_name,slug:updating?'existing-project':'fresh-project',description:body.description,configuration:{}};
      if(!updating&&body.workspace_id)state.projects.push(project);
      if(!body.workspace_id)state.createdWorkspaces.push({id:'new-created-workspace',name:body.workspace_name,can_manage_projects:true,projects:[project]});
      if(state.writeDelay)await new Promise(resolve=>setTimeout(resolve,state.writeDelay));
      return route.fulfill({status:200,json:{created:state.mode==='not-created'?false:!updating,
        workspace:!body.workspace_id?{id:state.mode==='existing-workspace'?'creation-workspace':state.mode==='invalid-workspace'?42:'new-created-workspace',name:state.mode==='wrong-workspace-name'?'Wrong workspace':body.workspace_name}
          :{id:state.mode==='foreign-response'?'foreign-workspace':'creation-workspace',name:'Creation workspace'},
        project:state.mode==='invalid-project'?{...project,id:42}:project}});
    }
    if(path==='/api/cards/live')return route.fulfill({status:200,json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[]}});
    if(path.includes('platform-credentials'))return route.fulfill({status:403,json:{detail:'No platform grant in fixture'}});
    if(path.includes('/chat/conversations'))return route.fulfill({status:200,json:{conversations:[]}});
    return route.fulfill({status:200,json:{providers:[],connections:[],artifacts:[],provider_evidence:[],provider_inventories:[],definitions:[],sources:[],policies:[],can_manage:true}});
  });
  await page.goto(`http://127.0.0.1:${server.address().port}/?view=${onboarding?'project-onboarding':'project-creation'}`);
  if(!onboarding){
    if(['menu','workspace'].includes(entry)){
      await page.getByRole('button',{name:'Creation workspace / Existing project',exact:true}).click();
      await page.getByRole('button',{name:entry==='workspace'?'Create workspace':'Create project',exact:true}).click();
    }else await page.getByRole('button',{name:'New Project',exact:true}).click();
  }
  const dialog=page.getByRole('dialog',{name:entry==='workspace'?'New workspace':'New project',exact:true});
  return {context,page,state,dialog};
}

test('Onboarding reads the current model route at each relevant step',async()=>{
  const f=await projectCreationFixture('admin','ready',true);
  let route={provider:'Groq',model:'openai/gpt-oss-20b',configured:true};
  try {
    await f.context.route('**/api/model-route',request=>request.fulfill({json:route}));
    await f.context.route('**/card-readiness',request=>request.fulfill({json:{project_id:'existing-project',total:0,measured:0,needs_data:0,mapped:0,unmapped:0,cards:[]}}));
    await f.page.getByRole('button',{name:'Continue',exact:true}).click();
    await f.page.getByRole('heading',{name:'Connect your systems'}).waitFor();
    await f.page.getByText('Groq · openai/gpt-oss-20b',{exact:true}).waitFor();
    for(let step=1;step<9;step++) await f.page.getByRole('button',{name:'Skip this step',exact:true}).click();
    route={provider:'OpenAI',model:'test-model',configured:false};
    await f.page.getByRole('button',{name:'Back',exact:false}).click();
    await f.page.getByRole('button',{name:'Skip this step',exact:true}).click();
    await f.page.getByText('OpenAI · test-model · configuration incomplete',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Skip this step',exact:true}).click();
    await f.page.getByRole('heading',{name:'Set project KPI targets'}).waitFor();
    await f.page.getByText('Loading this project’s saved KPI targets…').waitFor({state:'hidden'});
    await f.page.getByRole('button',{name:'Skip this step',exact:true}).click();
    await f.page.getByText('OpenAI · test-model · configuration incomplete',{exact:true}).waitFor();
    assert.equal(await f.page.getByText(/DeepSeek V4\.1 Flash|OpenCode Go/).count(),0);
  } finally { await f.context.close(); }
});

for(const mode of ['ready','missing','error','malformed'])test(`Project Settings shows ${mode} server model route honestly`,async()=>{
  const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(5000);
  try {
    await context.route('**/api/**',route=>{
      const path=new URL(route.request().url()).pathname;
      if(path==='/api/model-route') {
        if(mode==='error')return route.fulfill({status:503,json:{detail:'private server detail'}});
        if(mode==='malformed')return route.fulfill({json:{provider:'wrong'}});
        return route.fulfill({json:mode==='missing'?{provider:null,model:null,configured:false}:{provider:'Groq',model:'openai/gpt-oss-20b',configured:true}});
      }
      return route.fulfill({json:{providers:[],connections:[]}});
    });
    await page.goto(`${origin}/#/dashboard`);
    const panel=page.getByRole('region',{name:'AI model route'});
    await panel.getByText(mode==='ready'?'Groq · openai/gpt-oss-20b':mode==='missing'?'AI model route not configured.':'AI model route unavailable. Ask an EngOS administrator to check the server.',{exact:true}).waitFor();
    assert.doesNotMatch(await panel.innerText(),/DeepSeek|OpenCode|private server detail/);
  } finally { await context.close(); }
});

test('Project Settings refresh fetches the updated server model route',async()=>{
  const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(5000);
  let model='model-before';
  try {
    await context.route('**/api/**',route=>{
      const path=new URL(route.request().url()).pathname;
      return route.fulfill({json:path==='/api/model-route'?{provider:'Groq',model,configured:true}:{providers:[],connections:[]}});
    });
    await page.goto(`${origin}/#/dashboard`);
    const panel=page.getByRole('region',{name:'AI model route'});
    await panel.getByText('Groq · model-before',{exact:true}).waitFor();
    model='model-after';
    await page.getByRole('button',{name:'Refresh',exact:true}).click();
    await panel.getByText('Groq · model-after',{exact:true}).waitFor();
    assert.equal(await panel.getByText('Groq · model-before',{exact:true}).count(),0);
  } finally { await context.close(); }
});

if(process.env.ENGOS_LIVE_MODEL_ROUTE)test('Onboarding and Project Settings show the real configured server model route',async()=>{
  const upstream=process.env.ENGOS_LIVE_MODEL_ROUTE;
  const readRoute=()=>fetch(`${upstream}/api/model-route`,{headers:{'X-Dev-User':'Jacob','X-Dev-Role':'Engineering Manager'}});
  const response=await readRoute();assert.equal(response.status,200);
  const actual=await response.json();assert.equal(actual.configured,true);assert.ok(actual.provider&&actual.model);
  const display=`${actual.provider} · ${actual.model}`;
  const forward=async route=>{const result=await readRoute();return route.fulfill({status:result.status,contentType:'application/json',body:await result.text()});};
  const settings=await browser.newContext();const page=await settings.newPage();page.setDefaultTimeout(5000);
  try {
    await settings.route('**/api/**',route=>new URL(route.request().url()).pathname==='/api/model-route'?forward(route):route.fulfill({json:{providers:[],connections:[]}}));
    await page.goto(`${origin}/#/dashboard`);
    await page.getByRole('region',{name:'AI model route'}).getByText(display,{exact:true}).waitFor();
    const f=await projectCreationFixture('admin','ready',true);
    try {
      await f.context.route('**/api/model-route',forward);
      await f.context.route('**/card-readiness',request=>request.fulfill({json:{project_id:'existing-project',total:0,measured:0,needs_data:0,mapped:0,unmapped:0,cards:[]}}));
      await f.page.getByRole('button',{name:'Continue',exact:true}).click();
      await f.page.getByRole('heading',{name:'Connect your systems'}).waitFor();
      await f.page.getByText(display,{exact:true}).waitFor();
      for(let step=1;step<9;step++) await f.page.getByRole('button',{name:'Skip this step',exact:true}).click();
      await f.page.getByText(display,{exact:true}).waitFor();
      await f.page.getByRole('button',{name:'Skip this step',exact:true}).click();
      await f.page.getByRole('heading',{name:'Set project KPI targets'}).waitFor();
      await f.page.getByText('Loading this project’s saved KPI targets…').waitFor({state:'hidden'});
      await f.page.getByRole('button',{name:'Skip this step',exact:true}).click();
      await f.page.getByText(display,{exact:true}).waitFor();
    } finally { await f.context.close(); }
  } finally { await settings.close(); }
});

async function projectModesFixture(action='Configure Modes',index=0) {
  const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(5000);
  const state={mode:'ready',delay:0,writeDelay:0,saves:[],value:null};
  await context.route('**/api/**',async route=>{
    const request=route.request(),path=new URL(request.url()).pathname;
    if(path.endsWith('/project-modes')){
      const mode=state.mode;
      if(state.delay)await new Promise(resolve=>setTimeout(resolve,state.delay));
      if(mode==='error')return route.fulfill({status:503,json:{detail:'Project inventory unavailable'}}).catch(()=>{});
      return route.fulfill({json:{workspace_id:mode==='foreign'?'other-workspace':'creation-workspace',can_manage:mode!=='readonly',
        projects:mode==='empty'?[]:[{id:'existing-project',name:'Existing project',slug:'existing-project',mode:mode==='malformed'?['forge']:state.value}]}}).catch(()=>{});
    }
    if(path.endsWith('/ingestion-mode')){
      const body=request.postDataJSON();state.saves.push(body);
      if(state.writeDelay)await new Promise(resolve=>setTimeout(resolve,state.writeDelay));
      if(state.mode==='conflict')return route.fulfill({status:409,json:{detail:'The project mode changed. Refresh and review before saving again.'}}).catch(()=>{});
      state.value=body.mode;
      return route.fulfill({json:{project_id:'existing-project',workspace_id:'creation-workspace',mode:body.mode,updated:true}}).catch(()=>{});
    }
    if(path.endsWith('/onboarding/workspaces'))return route.fulfill({json:{workspaces:[{id:'creation-workspace',name:'Creation workspace',can_manage_projects:true,projects:[{id:'existing-project',name:'Existing project',slug:'existing-project'}]}]}});
    if(path==='/api/cards/live'){const body=request.postDataJSON();return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[]}});}
    if(path.includes('platform-credentials'))return route.fulfill({status:403,json:{detail:'No platform grant in fixture'}});
    return route.fulfill({json:{cards:[],groups:[],providers:[]}});
  });
  await page.goto(`${origin}/?view=project-creation`);
  await page.getByRole('button',{name:action,exact:true}).nth(index).click();
  const dialog=page.getByRole('dialog',{name:action==='View List'?'Workspace projects':'Configure project modes',exact:true});
  await dialog.waitFor();
  return {context,page,state,dialog};
}

async function membersFixture(action='View All') {
  const context=await browser.newContext();const page=await context.newPage();page.setDefaultTimeout(5000);
  const state={mode:'ready',delay:0,writes:0,cursors:[]};
  await context.route('**/api/**',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname;
    if(request.method()!=='GET'&&path!=='/api/cards/live')state.writes++;
    if(path.endsWith('/members')){
      const mode=state.mode,cursor=url.searchParams.get('cursor');state.cursors.push(cursor);
      if(state.delay)await new Promise(resolve=>setTimeout(resolve,state.delay));
      if(mode==='error'||mode==='denied')return route.fulfill({status:mode==='error'?503:403,json:{detail:'Directory unavailable'}}).catch(()=>{});
      const member={id:cursor?'member-b':'member-a',name:cursor?'Member B':'Member A',role:cursor?'Release Manager':'Admin',active:!cursor,joined_at:'2026-10-21T00:00:00Z'};
      return route.fulfill({json:{workspace_id:mode==='foreign'?'foreign-workspace':'creation-workspace',members:mode==='empty'?[]:[mode==='malformed'?{...member,active:'true'}:member],
        next_cursor:mode==='empty'||cursor?null:'member-a'}}).catch(()=>{});
    }
    if(path==='/api/cards/live'){const body=request.postDataJSON();return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[]}});}
    if(path.includes('platform-credentials'))return route.fulfill({status:403,json:{detail:'No platform grant'}});
    if(path.endsWith('/onboarding/workspaces'))return route.fulfill({json:{workspaces:[{id:'creation-workspace',name:'Creation workspace',can_manage_projects:true,projects:[{id:'existing-project',name:'Existing project',slug:'existing-project'}]}]}});
    return route.fulfill({json:{providers:[],connections:[],cards:[]}});
  });
  await page.goto(`${origin}/?view=project-creation`);
  await page.getByRole('button',{name:action,exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'Workspace members',exact:true});
  await dialog.getByRole('table').waitFor();
  return {context,page,state,dialog};
}

for(const action of ['View All','View Directory'])test(`Workspace members ${action} opens real read-only directory`,async()=>{
  const f=await membersFixture(action);
  try{
    await f.dialog.getByRole('cell',{name:'Member A',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('combobox').count(),0);
    assert.equal(await f.dialog.getByRole('textbox').count(),0);
    await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByRole('button',{name:action,exact:true}).evaluate(el=>document.activeElement===el),true);
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Workspace members pages without retaining previous members and refresh starts at first page',async()=>{
  const f=await membersFixture();
  try{
    await f.dialog.getByRole('button',{name:'Next page',exact:true}).click();
    await f.dialog.getByRole('cell',{name:'Member B',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('cell',{name:'Member A',exact:true}).count(),0);
    await f.dialog.getByRole('cell',{name:'Inactive',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Refresh directory',exact:true}).click();
    await f.dialog.getByRole('cell',{name:'Member A',exact:true}).waitFor();
    assert.deepEqual(f.state.cursors,[null,'member-a',null]);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

for(const mode of ['foreign','error','denied','malformed','empty'])test(`Workspace members refresh removes old directory on ${mode}`,async()=>{
  const f=await membersFixture();
  try{
    f.state.mode=mode;await f.dialog.getByRole('button',{name:'Refresh directory',exact:true}).click();
    if(mode==='empty')await f.dialog.getByText('No saved memberships returned.',{exact:true}).waitFor();
    else await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByRole('table').count(),0);
    assert.equal(await f.dialog.getByRole('button',{name:'Next page',exact:true}).count(),0);
    assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

for(const target of ['Select workspace','Select project','Change account','Change persona','Change environment','Sign out'])test(`Workspace members drops pending names on ${target}`,async()=>{
  const f=await membersFixture();
  try{
    f.state.delay=350;await f.dialog.getByRole('button',{name:'Refresh directory',exact:true}).click();
    await f.dialog.getByRole('status').waitFor();
    await f.page.getByRole('button',{name:target,exact:true}).evaluate(el=>el.click());
    await f.dialog.waitFor({state:'detached'});await f.page.waitForTimeout(450);
    assert.equal(await f.page.getByRole('dialog').count(),0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

for(const [action,index] of [['View List',0],['Configure Modes',0],['Configure Modes',1]])test(`Project modes ${action} entry ${index} opens live scoped inventory`,async()=>{
  const f=await projectModesFixture(action,index);
  try{
    await f.dialog.getByRole('table').waitFor().catch(async()=>{throw new Error(await f.dialog.innerText());});
    assert.equal(await f.dialog.getByText('This card is preview-only; no live change was made.').count(),0);
    assert.equal(await f.dialog.getByRole('combobox').count(),action==='View List'?0:1);
    assert.equal(f.state.saves.length,0);
    await f.dialog.getByRole('button',{name:'Open Existing project',exact:true}).click();
    await f.dialog.waitFor({state:'detached'});
    assert.match(await f.page.getByLabel('Project creation scope').innerText(),/projectsettings/);
  }finally{await f.context.close();}
});

test('Project modes saves only mode with expected value, persists on reload and handles conflict without retry',async()=>{
  const f=await projectModesFixture();
  try{
    await f.dialog.getByLabel('Mode for Existing project').selectOption('hybrid');
    await f.dialog.getByRole('button',{name:'Save Existing project',exact:true}).dblclick();
    await f.dialog.getByText(/Saved mode for/).waitFor();
    assert.deepEqual(f.state.saves,[{mode:'hybrid',expected_mode:null}]);
    await f.page.reload();await f.page.getByRole('button',{name:'Configure Modes',exact:true}).first().click();
    const dialog=f.page.getByRole('dialog',{name:'Configure project modes',exact:true});
    await dialog.getByLabel('Mode for Existing project').waitFor();
    assert.equal(await dialog.getByLabel('Mode for Existing project').inputValue(),'hybrid');
    f.state.mode='conflict';
    await dialog.getByLabel('Mode for Existing project').selectOption('forge');
    await dialog.getByRole('button',{name:'Save Existing project',exact:true}).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await dialog.getByRole('combobox').count(),0);
    assert.equal(f.state.saves.length,2);
  }finally{await f.context.close();}
});

for(const mode of ['foreign','error','malformed','readonly','empty'])test(`Project modes refresh clears previous editing on ${mode}`,async()=>{
  const f=await projectModesFixture();
  try{
    await f.dialog.getByRole('combobox').waitFor();f.state.mode=mode;
    await f.dialog.getByRole('button',{name:'Refresh projects',exact:true}).click();
    if(['foreign','error','malformed'].includes(mode))await f.dialog.getByRole('alert').waitFor();
    else await f.dialog.getByText(mode==='empty'?'No saved projects in this workspace.':/Only a workspace Admin/).waitFor();
    assert.equal(await f.dialog.getByRole('combobox').count(),0);assert.equal(f.state.saves.length,0);
  }finally{await f.context.close();}
});

for(const phase of ['read','write'])for(const target of ['Select workspace','Select project','Change account','Change persona','Change environment','Sign out'])test(`Project modes drops pending ${phase} on ${target}`,async()=>{
  const f=await projectModesFixture();
  try{
    await f.dialog.getByRole('combobox').waitFor();
    if(phase==='read'){f.state.delay=350;await f.dialog.getByRole('button',{name:'Refresh projects',exact:true}).click();}
    else{f.state.writeDelay=350;await f.dialog.getByRole('combobox').selectOption('forge');await f.dialog.getByRole('button',{name:'Save Existing project',exact:true}).click();}
    await f.page.getByRole('button',{name:target,exact:true}).evaluate(el=>el.click());
    await f.dialog.waitFor({state:'detached'});await f.page.waitForTimeout(450);
    assert.equal(await f.page.getByRole('dialog').count(),0);
    assert.equal(f.state.saves.length,phase==='read'?0:1);
  }finally{await f.context.close();}
});

test('Workspace creation preserves the saved onboarding draft and creates a private workspace with its first project',async()=>{
  const f=await projectCreationFixture('workspace','denied');
  try{
    const draft=await f.page.getByLabel('Saved onboarding draft').innerText();
    const cookie=(await f.context.cookies()).find(item=>item.name==='engos_onboarding_v1').value;
    await f.dialog.getByLabel('Workspace name',{exact:true}).fill('Fresh workspace');
    await f.dialog.getByLabel('Project name',{exact:true}).fill('First project');
    await f.dialog.getByRole('button',{name:'Create and open settings',exact:true}).dblclick();
    await f.dialog.waitFor({state:'detached'});
    await f.page.getByLabel('Project creation scope').filter({hasText:'new-created-workspace'}).waitFor();
    assert.equal(await f.page.getByLabel('Saved onboarding draft').innerText(),draft);
    assert.equal((await f.context.cookies()).find(item=>item.name==='engos_onboarding_v1').value,cookie);
    const calls=f.state.calls.filter(call=>call.path==='/api/onboarding/project');
    assert.equal(calls.length,1);assert.equal(calls[0].body.workspace_id,undefined);assert.equal(calls[0].body.project_id,undefined);
    assert.equal(calls[0].body.workspace_name,'Fresh workspace');assert.deepEqual(calls[0].body.configuration,{});
  }finally{await f.context.close();}
});

test('Workspace creation cancellation does not replace the onboarding draft or write to the API',async()=>{
  const f=await projectCreationFixture('workspace');
  try{
    const draft=await f.page.getByLabel('Saved onboarding draft').innerText();
    await f.dialog.getByLabel('Workspace name',{exact:true}).fill('Canceled workspace');
    await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByLabel('Saved onboarding draft').innerText(),draft);
    assert.equal(f.state.calls.filter(call=>call.path==='/api/onboarding/project').length,0);
  }finally{await f.context.close();}
});

for(const mode of ['error','malformed'])test(`Workspace creation fails closed when the authorized catalog is ${mode}`,async()=>{
  const f=await projectCreationFixture('workspace',mode);
  try{
    await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByLabel('Workspace name',{exact:true}).count(),0);
    assert.equal(f.state.calls.filter(call=>call.path==='/api/onboarding/project').length,0);
  }finally{await f.context.close();}
});

for(const mode of ['not-created','existing-workspace','invalid-workspace','wrong-workspace-name','invalid-project'])test(`Workspace creation rejects ${mode} response without selecting it`,async()=>{
  const f=await projectCreationFixture('workspace',mode);
  try{
    await f.dialog.getByLabel('Workspace name',{exact:true}).fill('Fresh workspace');
    await f.dialog.getByLabel('Project name',{exact:true}).fill('First project');
    await f.dialog.getByRole('button',{name:'Create and open settings',exact:true}).click();
    await f.dialog.getByRole('alert').waitFor();
    assert.match(await f.page.getByLabel('Project creation scope').innerText(),/existing-project/);
  }finally{await f.context.close();}
});

for(const pending of ['read','create'])for(const target of ['Select workspace','Select project','Change account','Change persona','Change environment','Sign out'])test(`Workspace creation discards pending ${pending} on ${target}`,async()=>{
  const f=await projectCreationFixture('workspace');
  try{
    await f.dialog.getByLabel('Workspace name',{exact:true}).fill('Fresh workspace');
    await f.dialog.getByLabel('Project name',{exact:true}).fill('First project');
    if(pending==='create'){
      f.state.writeDelay=350;await f.dialog.getByRole('button',{name:'Create and open settings',exact:true}).click();
    }else{
      f.state.readDelay=350;await f.dialog.getByRole('button',{name:'Refresh permissions',exact:true}).click();
    }
    await f.page.getByRole('button',{name:target,exact:true}).evaluate(el=>el.click());
    await f.dialog.waitFor({state:'detached'});await f.page.waitForTimeout(450);
    assert.doesNotMatch(await f.page.getByLabel('Project creation scope').innerText(),/new-created-workspace|projectsettings/);
    assert.match(await f.page.getByLabel('Saved onboarding draft').innerText(),/Preserved onboarding draft/);
  }finally{await f.context.close();}
});

for(const entry of ['admin','menu'])test(`Project creation ${entry} entry selects the fresh project settings without changing onboarding drafts`,async()=>{
  const f=await projectCreationFixture(entry);
  try{
    const draft=await f.page.getByLabel('Saved onboarding draft').innerText();
    const cookie=(await f.context.cookies()).find(item=>item.name==='engos_onboarding_v1').value;
    await f.dialog.getByLabel('Project name',{exact:true}).fill('Fresh project');
    await f.dialog.getByLabel('Description',{exact:true}).fill('Disposable fresh project');
    await f.dialog.getByRole('button',{name:'Create and open settings',exact:true}).click();
    await f.dialog.waitFor({state:'detached'});
    await f.page.getByLabel('Project creation scope').filter({hasText:'new-created-project'}).waitFor();
    const scope=JSON.parse(await f.page.getByLabel('Project creation scope').innerText());
    assert.equal(scope.workspace,'creation-workspace');assert.equal(scope.view,'projectsettings');
    assert.equal(await f.page.getByLabel('Saved onboarding draft').innerText(),draft);
    assert.equal((await f.context.cookies()).find(item=>item.name==='engos_onboarding_v1').value,cookie);
    const calls=f.state.calls.filter(call=>call.path==='/api/onboarding/project');
    assert.equal(calls.length,1);assert.equal(calls[0].body.project_id,undefined);assert.deepEqual(calls[0].body.configuration,{});
    assert.equal(calls[0].body.workspace_id,'creation-workspace');
  }finally{await f.context.close();}
});

for(const mode of ['denied','missing','error','malformed'])test(`Project creation refuses an editable form for ${mode} workspace permissions`,async()=>{
  const f=await projectCreationFixture('admin',mode);
  try{
    await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByLabel('Project name',{exact:true}).count(),0);
    assert.equal(f.state.calls.filter(call=>call.path==='/api/onboarding/project').length,0);
  }finally{await f.context.close();}
});

test('Project creation permission refresh clears editing rather than retaining previously authorized state',async()=>{
  const f=await projectCreationFixture();
  try{
    await f.dialog.getByLabel('Project name',{exact:true}).fill('Unsaved project');
    f.state.mode='denied';
    await f.dialog.getByRole('button',{name:'Refresh permissions',exact:true}).click();
    await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByLabel('Project name',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Project creation keeps the typed name on conflict and does not silently retry or upsert',async()=>{
  const f=await projectCreationFixture('admin','conflict');
  try{
    await f.dialog.getByLabel('Project name',{exact:true}).fill('Existing project');
    await f.dialog.getByRole('button',{name:'Create and open settings',exact:true}).click();
    await f.dialog.getByRole('alert').filter({hasText:'already exists'}).waitFor();
    assert.equal(await f.dialog.getByLabel('Project name',{exact:true}).inputValue(),'Existing project');
    assert.equal(f.state.calls.filter(call=>call.path==='/api/onboarding/project').length,1);
    f.state.mode='ready';await f.dialog.getByLabel('Project name',{exact:true}).fill('Fresh project');
    await f.dialog.getByRole('button',{name:'Create and open settings',exact:true}).click();
    await f.dialog.waitFor({state:'detached'});
  }finally{await f.context.close();}
});

for(const mode of ['not-created','foreign-response','invalid-project'])test(`Project creation rejects a ${mode} response before changing project context`,async()=>{
  const f=await projectCreationFixture('admin',mode);
  try{
    await f.dialog.getByLabel('Project name',{exact:true}).fill('Fresh project');
    await f.dialog.getByRole('button',{name:'Create and open settings',exact:true}).click();
    await f.dialog.getByRole('alert').waitFor();
    assert.match(await f.page.getByLabel('Project creation scope').innerText(),/existing-project/);
  }finally{await f.context.close();}
});

test('Project creation cancellation leaves the draft and projects unchanged without a write',async()=>{
  const f=await projectCreationFixture();
  try{
    const draft=await f.page.getByLabel('Saved onboarding draft').innerText();
    await f.dialog.getByLabel('Project name',{exact:true}).fill('Canceled project');
    await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByLabel('Saved onboarding draft').innerText(),draft);
    assert.equal(f.state.calls.filter(call=>call.path==='/api/onboarding/project').length,0);
  }finally{await f.context.close();}
});

for(const pending of ['read','create'])for(const target of ['Select workspace','Select project','Change account','Change persona','Change environment','Sign out'])test(`Project creation discards pending ${pending} on ${target}`,async()=>{
  const f=await projectCreationFixture();
  try{
    await f.dialog.getByLabel('Project name',{exact:true}).fill('Fresh project');
    if(pending==='create'){
      f.state.writeDelay=350;await f.dialog.getByRole('button',{name:'Create and open settings',exact:true}).click();
    }else{
      f.state.readDelay=350;await f.dialog.getByRole('button',{name:'Refresh permissions',exact:true}).click();
    }
    await f.page.getByRole('button',{name:target,exact:true}).evaluate(el=>el.click());
    await f.dialog.waitFor({state:'detached'});await f.page.waitForTimeout(450);
    assert.doesNotMatch(await f.page.getByLabel('Project creation scope').innerText(),/new-created-project|projectsettings/);
    assert.match(await f.page.getByLabel('Saved onboarding draft').innerText(),/Preserved onboarding draft/);
  }finally{await f.context.close();}
});

test('Project creation onboarding resume explicitly updates the saved project ID rather than matching its name',async()=>{
  const f=await projectCreationFixture('admin','ready',true);
  try{
    await f.page.getByRole('button',{name:/Creation workspace.*saved.*projects/}).waitFor();
    await f.page.getByRole('button',{name:'Continue',exact:true}).click();
    await f.page.getByRole('heading',{name:'Connect your systems',exact:true}).waitFor();
    const calls=f.state.calls.filter(call=>call.path==='/api/onboarding/project');
    assert.equal(calls.length,1);assert.equal(calls[0].body.project_id,'existing-project');
  }finally{await f.context.close();}
});

test('Project creation onboarding does not offer another workspace member a writable save',async()=>{
  const f=await projectCreationFixture('admin','denied',true);
  try{
    const workspace=f.page.getByRole('button',{name:/Creation workspace.*Admin access required/});
    await workspace.waitFor();assert.equal(await workspace.isEnabled(),false);
    await f.page.getByRole('button',{name:'Continue',exact:true}).click();
    await f.page.getByText('Select an authorized workspace you administer. Wait for workspace permissions to load before continuing.',{exact:true}).waitFor();
    assert.equal(f.state.calls.filter(call=>call.path==='/api/onboarding/project').length,0);
  }finally{await f.context.close();}
});

async function sessionFixture(options={}) {
  const context=await browser.newContext();
  const page=await context.newPage();
  page.setDefaultTimeout(5000);
  const state={session:{authenticated:true,development_enabled:true,authorization_revision:'a'.repeat(64),user:{subject:'subject-a',name:'Same display name',role:'Developer',email_verified:true}},status:200,evidenceDelay:0,mutationDelay:0,renewals:[],mutations:0,calls:[],cardValue:'20',cardStatus:200,holdCards:false,releaseCards:null,onCardRead:null,holdEvidence:false,releaseEvidence:null,onEvidenceRead:null,evidenceStatus:200,...options};
  let notifyMutation;const mutationStarted=new Promise(resolve=>{notifyMutation=resolve;});
  if(options.blocked)await page.addInitScript(()=>{window.open=()=>null;});
  await context.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    state.calls.push({path,headers:route.request().headers()});
    if(path==='/api/cards/live') {
      const body=route.request().postDataJSON(),status=state.cardStatus,value=state.cardValue;
      state.onCardRead?.();state.onCardRead=null;
      if(state.holdCards)await new Promise(resolve=>state.releaseCards=resolve);
      return route.fulfill({status,json:status===200?{project_id:body.project_id,workspace_id:body.workspace_id,cards:body.card_instances.map(row=>({id:row.id,card_instance_id:row.id,title:row.title,
        metric:{value,label:'requirements with criteria'},details:[],description:'Scoped saved evidence',status_line:'Saved source counts',provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}:{detail:status===401?'Sign in required':'Fresh card data unavailable'}}).catch(()=>{});
    }
    if(path==='/api/auth/session') {
      const body=state.session,status=state.status;state.onSessionRead?.();state.onSessionRead=null;
      if(state.sessionDelay)await new Promise(resolve=>setTimeout(resolve,state.sessionDelay));
      return route.fulfill({status,json:body}).catch(()=>{});
    }
    if(path==='/api/auth/complete')return route.fulfill({contentType:'text/html',body:await readFile(resolve('test-results/integration-browser-app/session-complete.html'),'utf8')});
    if(path==='/api/auth/login'){
      state.renewals.push(new URL(route.request().url()));
      return route.fulfill({contentType:'text/html',body:'<h1>Disposable EngOS sign-in</h1>'});
    }
    if(path==='/api/auth/logout'){
      state.session={authenticated:false,development_enabled:true};return route.fulfill({json:{signed_out:true}});
    }
    if(path==='/api/session-mutation'){
      state.mutations++;
      notifyMutation();
      if(state.mutationDelay)await new Promise(resolve=>setTimeout(resolve,state.mutationDelay));
      return route.fulfill({json:{value:'Late mutation reply for original account'}}).catch(()=>{});
    }
    if(path==='/api/session-evidence') {
      const identity=state.session.user?.subject,status=state.evidenceStatus;
      state.onEvidenceRead?.();state.onEvidenceRead=null;
      if(state.holdEvidence)await new Promise(resolve=>state.releaseEvidence=resolve);
      if(state.evidenceDelay) await new Promise(resolve=>setTimeout(resolve,state.evidenceDelay));
      return route.fulfill({status,json:status===200?{value:`Evidence only for ${identity}`}:{detail:'Expired old session request'}}).catch(()=>{});
    }
    return route.fulfill({status:404,json:{detail:'Not in session fixture'}});
  });
  await page.goto(`http://127.0.0.1:${server.address().port}/?view=auth${options.cards?'&cards=1':''}`);
  return {context,page,state,mutationStarted};
}

test('Browser sign-in restores verified server identity and sends no development identity headers',async()=>{
  const f=await sessionFixture();
  try{
    await f.page.getByLabel('Signed-in identity').filter({hasText:'subject-a'}).waitFor();
    await f.page.getByRole('button',{name:'Read session-scoped evidence',exact:true}).click();
    await f.page.getByText('Evidence only for subject-a',{exact:true}).waitFor();
    const request=f.state.calls.find(call=>call.path==='/api/session-evidence');
    assert.equal(request.headers['x-dev-user'],undefined);
    assert.equal(request.headers['x-dev-role'],undefined);
    assert.equal(request.headers.authorization,undefined);
    const cookies=await f.context.cookies();
    assert.equal(cookies.some(cookie=>['engos_auth_user','engos_auth_role'].includes(cookie.name)),false);
  }finally{await f.context.close();}
});

test('Browser sign-in focus checks retain same-account drafts and reload retains only its authorized scope metadata',async()=>{
  const f=await sessionFixture();
  try{
    await f.page.getByLabel('Draft note').fill('Private draft for A');
    await f.page.getByRole('button',{name:'Select private scope',exact:true}).click();
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Signed-in identity').waitFor();
    assert.equal(await f.page.getByLabel('Draft note').inputValue(),'Private draft for A');
    await f.page.reload();
    await f.page.getByLabel('Signed-in identity').filter({hasText:'private-project'}).waitFor();
    assert.equal(await f.page.getByLabel('Draft note').inputValue(),'');
  }finally{await f.context.close();}
});

test('Browser renewal hides expired content and retains same-account unsaved drafts after fresh verification',async()=>{
  const f=await sessionFixture();
  try{
    await f.page.getByLabel('Draft note').fill('Unsaved same-account test draft');
    await f.page.getByRole('button',{name:'Select private scope',exact:true}).click();
    const verified=f.state.session;
    f.state.session={authenticated:false,development_enabled:true,session_expired:true};
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByRole('button',{name:'Sign in to resume',exact:true}).waitFor();
    await f.page.waitForFunction(()=>document.activeElement?.textContent==='Sign in to resume');
    assert.equal(await f.page.getByLabel('Draft note').isVisible(),false);
    assert.equal(await f.page.getByRole('button',{name:'Next',exact:true}).count(),0);
    f.state.session=verified;
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Signed-in identity').filter({hasText:'subject-a'}).waitFor();
    assert.equal(await f.page.getByLabel('Draft note').inputValue(),'Unsaved same-account test draft');
    assert.match(await f.page.getByLabel('Signed-in identity').innerText(),/private-project/);
    await f.page.waitForFunction(()=>document.activeElement?.textContent==='Select private scope');
  }finally{await f.context.close();}
});

test('Browser renewal permission revision changes discard retained drafts and private scope',async()=>{
  const f=await sessionFixture();
  try{
    await f.page.getByLabel('Draft note').fill('Private before permission change');
    await f.page.getByRole('button',{name:'Select private scope',exact:true}).click();
    f.state.session={...f.state.session,authorization_revision:'b'.repeat(64)};
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Signed-in identity').filter({hasText:'"project":null'}).waitFor();
    assert.equal(await f.page.getByLabel('Draft note').inputValue(),'');
    assert.equal(JSON.parse(await f.page.getByLabel('Signed-in identity').innerText()).project,null);
  }finally{await f.context.close();}
});

async function expireSession(f){
  const verified=f.state.session;
  f.state.session={authenticated:false,development_enabled:true,session_expired:true};
  await f.page.evaluate(()=>window.dispatchEvent(new Event('engos-session-expired')));
  await f.page.getByRole('button',{name:'Sign in to resume',exact:true}).waitFor();
  return verified;
}
async function renewalPopup(f){
  const opened=f.context.waitForEvent('page');
  await f.page.getByRole('button',{name:'Sign in to resume',exact:true}).click();
  const popup=await opened;await popup.getByRole('heading',{name:'Disposable EngOS sign-in',exact:true}).waitFor();
  const nonce=f.state.renewals.at(-1).searchParams.get('popup_nonce');
  return {popup,nonce,complete:async(status='complete',value=nonce)=>{
    await popup.goto(`${origin}/api/auth/complete#nonce=${value}&status=${status}`).catch(error=>{if(!popup.isClosed())throw error;});
  }};
}
test('Browser card recovery reloads cached evidence after verified renewal without losing drafts or replaying writes',async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByRole('button',{name:'Select private scope',exact:true}).click();await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();
    await f.page.getByLabel('Draft note').fill('Keep this draft while cards refresh');
    await f.page.getByLabel('Nested card draft').fill('Keep the nested edit too');
    const verified=await expireSession(f);f.state.cardValue='80';f.state.session=verified;
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Session card evidence').filter({hasText:'80'}).waitFor();
    assert.equal(await f.page.getByLabel('Draft note').inputValue(),'Keep this draft while cards refresh');assert.equal(f.state.mutations,0);
    assert.equal(await f.page.getByLabel('Nested card draft').inputValue(),'Keep the nested edit too');
    assert.match(await f.page.getByLabel('Signed-in identity').innerText(),/private-project/);
  }finally{await f.context.close();}
});
test('Browser card recovery retries only its read after an expired card response',async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();await f.page.getByLabel('Draft note').fill('Draft survives the expired card read');
    const verified=f.state.session;f.state.cardStatus=401;f.state.session={authenticated:false,development_enabled:true,session_expired:true};
    await f.page.getByRole('button',{name:'Refresh session card',exact:true}).click();await f.page.getByRole('button',{name:'Sign in to resume',exact:true}).waitFor();
    f.state.cardStatus=200;f.state.cardValue='80';f.state.session=verified;await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Session card evidence').filter({hasText:'80'}).waitFor();assert.equal(await f.page.getByLabel('Draft note').inputValue(),'Draft survives the expired card read');assert.equal(f.state.mutations,0);
  }finally{await f.context.close();}
});
test('Browser card recovery replaces a pending old card read and ignores its late payload',async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();
    const started=new Promise(resolve=>f.state.onCardRead=resolve);f.state.holdCards=true;await f.page.getByRole('button',{name:'Refresh session card',exact:true}).click();await started;
    const verified=await expireSession(f);f.state.holdCards=false;f.state.cardValue='80';f.state.session=verified;await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Session card evidence').filter({hasText:'80'}).waitFor();f.state.releaseCards();await f.page.waitForTimeout(100);
    assert.equal(await f.page.getByLabel('Session card evidence').innerText(),'80');assert.equal(f.state.mutations,0);
  }finally{f.state.releaseCards?.();await f.context.close();}
});
test('Browser card recovery ignores an old unauthorized response after the session is already renewed',async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();
    const started=new Promise(resolve=>f.state.onEvidenceRead=resolve);f.state.evidenceStatus=401;f.state.holdEvidence=true;
    await f.page.getByRole('button',{name:'Read session-scoped evidence',exact:true}).click();await started;
    const verified=await expireSession(f);f.state.session=verified;await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));await f.page.getByLabel('Draft note').waitFor();
    const checks=f.state.calls.filter(c=>c.path==='/api/auth/session').length;f.state.releaseEvidence();await f.page.waitForTimeout(200);
    assert.equal(f.state.calls.filter(c=>c.path==='/api/auth/session').length,checks);assert.equal(await f.page.getByRole('button',{name:'Sign in to resume',exact:true}).count(),0);
  }finally{f.state.releaseEvidence?.();await f.context.close();}
});

test('Browser card recovery leaves current evidence untouched during ordinary verified focus checks',async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();const reads=f.state.calls.filter(c=>c.path==='/api/cards/live').length;
    for(let i=0;i<2;i++){
      const checked=new Promise(resolve=>f.state.onSessionRead=resolve);await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));await checked;await f.page.getByLabel('Draft note').waitFor();
    }
    assert.equal(f.state.calls.filter(c=>c.path==='/api/cards/live').length,reads);
  }finally{await f.context.close();}
});
test('Browser card recovery handles repeated verified renewals with one new read per recovery',async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();await f.page.getByLabel('Nested card draft').fill('Keep both renewals');
    for(const value of ['40','80']){
      const reads=f.state.calls.filter(c=>c.path==='/api/cards/live').length,verified=await expireSession(f);f.state.cardValue=value;f.state.session=verified;
      await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));await f.page.getByLabel('Session card evidence').filter({hasText:value}).waitFor();
      assert.equal(f.state.calls.filter(c=>c.path==='/api/cards/live').length,reads+1);assert.equal(await f.page.getByLabel('Nested card draft').inputValue(),'Keep both renewals');
    }
    assert.equal(f.state.mutations,0);
  }finally{await f.context.close();}
});
test('Browser card recovery reloads data after normal popup renewal without replaying an existing write',async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();await f.page.getByLabel('Nested card draft').fill('Popup card draft');
    await f.page.getByRole('button',{name:'Submit one session mutation',exact:true}).click();await f.mutationStarted;
    const verified=await expireSession(f),renewal=await renewalPopup(f);f.state.cardValue='80';f.state.session=verified;await renewal.complete();
    await f.page.getByLabel('Session card evidence').filter({hasText:'80'}).waitFor();assert.equal(await f.page.getByLabel('Nested card draft').inputValue(),'Popup card draft');assert.equal(f.state.mutations,1);
  }finally{await f.context.close();}
});
test('Browser card recovery clears cached values if the new read is unavailable and permits an explicit retry',async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();await f.page.getByLabel('Nested card draft').fill('Draft during unavailable read');
    const verified=await expireSession(f);f.state.cardStatus=503;f.state.session=verified;await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Session card status').filter({hasText:'error'}).waitFor();assert.equal(await f.page.getByLabel('Session card evidence').innerText(),'N/A');
    assert.equal(await f.page.getByLabel('Nested card draft').inputValue(),'Draft during unavailable read');
    f.state.cardStatus=200;f.state.cardValue='80';await f.page.getByRole('button',{name:'Refresh session card',exact:true}).click();await f.page.getByLabel('Session card evidence').filter({hasText:'80'}).waitFor();assert.equal(f.state.mutations,0);
  }finally{await f.context.close();}
});
test('Browser card recovery never reveals the previous account data or draft while a changed identity read is pending',async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();await f.page.getByLabel('Nested card draft').fill('Private nested draft for A');
    const started=new Promise(resolve=>f.state.onCardRead=resolve);f.state.holdCards=true;f.state.cardValue='80';f.state.session={...f.state.session,user:{...f.state.session.user,subject:'subject-b'}};
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));await started;await f.page.getByLabel('Signed-in identity').filter({hasText:'subject-b'}).waitFor();
    assert.equal(await f.page.getByLabel('Session card evidence').innerText(),'N/A');assert.equal(await f.page.getByLabel('Nested card draft').inputValue(),'');
    f.state.releaseCards();await f.page.getByLabel('Session card evidence').filter({hasText:'80'}).waitFor();assert.equal(f.state.mutations,0);
  }finally{f.state.releaseCards?.();await f.context.close();}
});

for(const change of ['subject','transport'])test(`Browser card recovery invalidates cached evidence on a same-name ${change} change`,async()=>{
  const f=await sessionFixture({cards:true});try{
    await f.page.getByLabel('Session card evidence').filter({hasText:'20'}).waitFor();f.state.cardValue='80';f.state.holdCards=true;const started=new Promise(resolve=>f.state.onCardRead=resolve);
    await f.page.getByRole('button',{name:`Change card ${change}`,exact:true}).click();await f.page.getByLabel('Session card status').filter({hasText:'loading'}).waitFor();
    assert.equal(await f.page.getByLabel('Session card evidence').innerText(),'N/A');await started;f.state.releaseCards();
    await f.page.getByLabel('Session card evidence').filter({hasText:'80'}).waitFor();assert.equal(f.state.mutations,0);
  }finally{f.state.releaseCards?.();await f.context.close();}
});

test('Browser renewal normal popup restores unsaved draft only after actual server verification and closes itself',async()=>{
  const f=await sessionFixture();try{
    await f.page.getByLabel('Draft note').fill('Popup renewal draft');
    const verified=await expireSession(f),renewal=await renewalPopup(f);
    f.state.session=verified;await renewal.complete();
    await f.page.getByLabel('Draft note').waitFor();assert.equal(await f.page.getByLabel('Draft note').inputValue(),'Popup renewal draft');
    if(!renewal.popup.isClosed())await renewal.popup.waitForEvent('close');assert.equal(renewal.popup.isClosed(),true);
    assert.equal(f.state.renewals.length,1);
  }finally{await f.context.close();}
});
test('Browser renewal completion during a pending old session check queues a fresh verification',async()=>{
  const f=await sessionFixture();try{
    await f.page.getByLabel('Draft note').fill('Draft across overlapping session checks');
    const verified=await expireSession(f),renewal=await renewalPopup(f);
    f.state.sessionDelay=400;const began=new Promise(resolve=>{f.state.onSessionRead=resolve;});
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));await began;
    f.state.session=verified;await renewal.complete();
    await f.page.getByLabel('Draft note').waitFor();
    assert.equal(await f.page.getByLabel('Draft note').inputValue(),'Draft across overlapping session checks');
  }finally{await f.context.close();}
});
test('Browser renewal completion notification cannot authenticate an anonymous server session',async()=>{
  const f=await sessionFixture();try{
    await f.page.getByLabel('Draft note').fill('Still hidden until verified');
    await expireSession(f);const renewal=await renewalPopup(f);await renewal.complete();
    await f.page.getByRole('button',{name:'Sign in to resume',exact:true}).waitFor();
    assert.equal(await f.page.getByLabel('Draft note').isVisible(),false);
    assert.equal(await f.page.getByRole('button',{name:'Next',exact:true}).count(),0);
  }finally{await f.context.close();}
});
for(const kind of ['wrong-nonce','wrong-source'])test(`Browser renewal rejects ${kind} completion messages`,async()=>{
  const f=await sessionFixture();try{
    await f.page.getByLabel('Draft note').fill('Original protected draft');
    const verified=await expireSession(f),renewal=await renewalPopup(f);
    const checks=f.state.calls.filter(c=>c.path==='/api/auth/session').length;
    if(kind==='wrong-source')await f.page.evaluate(nonce=>window.dispatchEvent(new MessageEvent('message',{origin:location.origin,source:window,data:{type:'engos:session-complete',nonce,status:'complete'}})),renewal.nonce);
    else await renewal.popup.evaluate(()=>window.opener.postMessage({type:'engos:session-complete',nonce:'different-window-1234567890',status:'complete'},location.origin));
    await f.page.waitForTimeout(150);
    assert.equal(f.state.calls.filter(c=>c.path==='/api/auth/session').length,checks);
    assert.equal(await f.page.getByLabel('Draft note').isVisible(),false);
    f.state.session=verified;await renewal.complete();await f.page.getByLabel('Draft note').waitFor();
  }finally{await f.context.close();}
});
for(const action of ['denial','close','blocked'])test(`Browser renewal ${action} keeps form hidden and offers retry or explicit same-tab fallback`,async()=>{
  const f=await sessionFixture({blocked:action==='blocked'});try{
    await f.page.getByLabel('Draft note').fill('Draft during canceled renewal');await expireSession(f);
    if(action==='blocked'){
      await f.page.getByRole('button',{name:'Sign in to resume',exact:true}).click();
      await f.page.getByRole('alert').filter({hasText:'blocked'}).waitFor();assert.equal(f.state.renewals.length,0);
      assert.match(await f.page.getByRole('link',{name:'Sign in in this tab (unsaved changes will be lost)',exact:true}).getAttribute('href'),/^\/api\/auth\/login\?return_to=/);
    }else{
      const renewal=await renewalPopup(f);
      if(action==='denial')await renewal.complete('error');else await renewal.popup.close();
      await f.page.getByRole('button',{name:'Sign in to resume',exact:true}).waitFor();
    }
    assert.equal(await f.page.getByLabel('Draft note').isVisible(),false);
  }finally{await f.context.close();}
});
test('Browser renewal hides a body-portaled choice and discards drafts on explicit sign-out',async()=>{
  const f=await sessionFixture();try{
    await f.page.getByLabel('Draft note').fill('Discard this draft');
    await f.page.getByRole('button',{name:'Private portal choice',exact:true}).click();await f.page.getByRole('listbox').waitFor();
    await expireSession(f);assert.equal(await f.page.getByRole('listbox').isVisible(),false);
    await f.page.getByRole('button',{name:'Discard form and sign out',exact:true}).click();
    await f.page.getByRole('link',{name:'Sign in with EngOS account',exact:true}).waitFor();
    assert.equal(await f.page.getByLabel('Draft note').count(),0);
  }finally{await f.context.close();}
});
test('Browser renewal ignores late successful mutation replies and never replays the submitted write',async()=>{
  const f=await sessionFixture();try{
    await f.page.getByLabel('Draft note').fill('Keep draft, do not replay write');f.state.mutationDelay=500;
    await f.page.getByRole('button',{name:'Submit one session mutation',exact:true}).click();
    await f.mutationStarted;assert.equal(f.state.mutations,1);
    const verified=await expireSession(f);f.state.session=verified;
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Draft note').waitFor();
    await f.page.getByText(/no request was replayed/).waitFor();
    assert.equal(await f.page.getByText('Late mutation reply for original account',{exact:true}).count(),0);
    assert.equal(f.state.mutations,1);assert.equal(await f.page.getByLabel('Draft note').inputValue(),'Keep draft, do not replay write');
  }finally{await f.context.close();}
});
test('Browser renewal pauses background API writes until a fresh session is verified',async()=>{
  const f=await sessionFixture();try{
    await f.page.getByLabel('Draft note').fill('Background request test');await expireSession(f);
    await f.page.evaluate(()=>Array.from(document.querySelectorAll('button')).find(button=>button.textContent==='Submit one session mutation').click());
    await f.page.getByText('Sign in again before continuing. This request was not sent.',{exact:true}).waitFor({state:'attached'});
    assert.equal(f.state.mutations,0);
  }finally{await f.context.close();}
});
for(const change of ['subject','role','email'])test(`Browser renewal ${change} change discards the original account draft`,async()=>{
  const f=await sessionFixture();try{
    await f.page.getByLabel('Draft note').fill('Draft must not cross changed identity');
    await f.page.getByRole('button',{name:'Select private scope',exact:true}).click();
    const verified=await expireSession(f);
    const user={...verified.user,...(change==='subject'?{subject:'subject-b'}:change==='role'?{role:'Release Manager'}:{email_verified:false})};
    f.state.session={...verified,user};await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Signed-in identity').filter({hasText:'"project":null'}).waitFor();
    assert.equal(await f.page.getByLabel('Draft note').inputValue(),'');
  }finally{await f.context.close();}
});
test('Browser renewal ignores completion from a foreign origin even when it is the opened window',async()=>{
  const f=await sessionFixture();try{
    await f.page.evaluate(()=>{const open=window.open;window.open=(...args)=>{window.testRenewalPopup=open(...args);return window.testRenewalPopup;};});
    await f.page.getByLabel('Draft note').fill('Foreign origin test');await expireSession(f);
    const renewal=await renewalPopup(f),checks=f.state.calls.filter(c=>c.path==='/api/auth/session').length;
    await f.page.evaluate(nonce=>window.dispatchEvent(new MessageEvent('message',{origin:'https://untrusted.example',source:window.testRenewalPopup,data:{type:'engos:session-complete',nonce,status:'complete'}})),renewal.nonce);
    await f.page.waitForTimeout(150);
    assert.equal(f.state.calls.filter(c=>c.path==='/api/auth/session').length,checks);
    assert.equal(await f.page.getByLabel('Draft note').isVisible(),false);
  }finally{await f.context.close();}
});

test('Browser sign-in changing subjects with identical names discards old scope, conversation and pending reply',async()=>{
  const f=await sessionFixture();
  try{
    await f.page.getByLabel('Draft note').fill('Private draft for A');
    await f.page.getByRole('button',{name:'Select private scope',exact:true}).click();
    f.state.evidenceDelay=350;
    await f.page.getByRole('button',{name:'Read session-scoped evidence',exact:true}).click();
    f.state.session={...f.state.session,user:{...f.state.session.user,subject:'subject-b'}};
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByLabel('Signed-in identity').filter({hasText:'subject-b'}).waitFor();
    await f.page.waitForTimeout(450);
    const identity=JSON.parse(await f.page.getByLabel('Signed-in identity').innerText());
    assert.equal(identity.project,null);
    assert.equal(identity.conversation,null);
    assert.equal(await f.page.getByLabel('Draft note').inputValue(),'');
    assert.equal(await f.page.getByText('Evidence only for subject-a',{exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('Browser sign-in session errors hide old identity and retry never falls back to a development persona',async()=>{
  const f=await sessionFixture();
  try{
    await f.page.getByLabel('Signed-in identity').waitFor();
    f.state.status=503;
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    await f.page.getByRole('alert').filter({hasText:'Could not verify'}).waitFor();
    assert.equal(await f.page.getByLabel('Signed-in identity').isVisible(),false);
    assert.equal(await f.page.getByRole('button',{name:'Next',exact:true}).count(),0);
    f.state.status=200;
    await f.page.getByRole('button',{name:'Retry sign-in check',exact:true}).click();
    await f.page.getByLabel('Signed-in identity').filter({hasText:'subject-a'}).waitFor();
  }finally{await f.context.close();}
});

for(const development of [true,false]) test(`Browser sign-in anonymous mode exposes development access only when enabled=${development}`,async()=>{
  const f=await sessionFixture({session:{authenticated:false,development_enabled:development}});
  try{
    await f.page.getByRole('link',{name:'Sign in with EngOS account',exact:true}).waitFor();
    assert.equal(await f.page.getByRole('button',{name:'Next',exact:true}).count(),development?1:0);
    assert.match(await f.page.getByRole('link',{name:'Sign in with EngOS account',exact:true}).getAttribute('href'),/^\/api\/auth\/login\?return_to=/);
  }finally{await f.context.close();}
});

test('Browser sign-in cancellation provides a fresh sign-in link without reusing the failed callback route',async()=>{
  const f=await sessionFixture({session:{authenticated:false,development_enabled:false}});
  try{
    await f.page.goto(f.page.url()+'#/signin-failed');
    await f.page.evaluate(()=>window.dispatchEvent(new Event('focus')));
    const retry=f.page.getByRole('link',{name:'Sign in again',exact:true});
    await retry.waitFor();
    assert.equal(await retry.getAttribute('href'),'/api/auth/login?return_to=%23%2F');
  }finally{await f.context.close();}
});

test('Browser sign-in expired identity on reload clears saved scope instead of reusing its development cookie cache',async()=>{
  const f=await sessionFixture();
  try{
    await f.page.getByRole('button',{name:'Select private scope',exact:true}).click();
    f.state.session={authenticated:false,development_enabled:true,session_expired:true};
    await f.page.reload();
    await f.page.getByRole('link',{name:'Sign in with EngOS account',exact:true}).waitFor();
    const cookies=await f.context.cookies();
    assert.equal(cookies.some(cookie=>['engos_identity_subject','engos_api_scope_v1','engos_auth_user'].includes(cookie.name)),false);
  }finally{await f.context.close();}
});

async function invitationFixture(join = false, entry = 0) {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', delay: 0, writeDelay: 0, calls: [], invitations: [], accepted: false };
  const code = 'fixture-one-time-invitation-code-only';
  await context.route('**/api/**', async route => {
    const request = route.request();
    const method = request.method();
    const body = ['POST','PUT'].includes(method) ? request.postDataJSON() : undefined;
    const url = new URL(request.url());
    state.calls.push({ method, path: url.pathname, body });
    if (url.pathname.includes('platform-credentials')) return route.fulfill({status:403,json:{detail:'Not a platform admin'}});
    if (url.pathname.includes('/chat/conversations')) return route.fulfill({json:[]});
    if (url.pathname.endsWith('/onboarding/workspaces')) return route.fulfill({json:{workspaces:[
      {id:'invitation-workspace',name:'Invitation workspace',projects:[{id:'invitation-project',name:'Invitation project',slug:'invitation-project'}]},
      {id:'other-workspace',name:'Other workspace',projects:[]}, ...(state.accepted ? [{id:'joined-workspace',name:'Joined workspace',projects:[]}] : []),
    ]}});
    if (url.pathname.endsWith('/cards/live')) return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||body.card_titles.map(title=>({id:title,title}))).map(item=>({id:item.id,card_instance_id:item.id,title:item.title,metric:{value:'N/A',label:'No imported fixture data'},description:'Fixture',provenance:{project_id:body.project_id,workspace_id:body.workspace_id,source:'fixture'}}))}}).catch(()=>{});
    if (method === 'GET' && url.pathname.endsWith('/invitation-requests')) {
      const mode = state.mode;
      if (state.delay) await new Promise(resolve=>setTimeout(resolve,state.delay));
      if (['denied','error'].includes(mode)) return route.fulfill({status:mode==='denied'?403:503,json:{detail:'Invitation history unavailable'}}).catch(()=>{});
      return route.fulfill({json:{workspace_id:mode==='foreign'?'foreign-workspace':url.pathname.split('/workspaces/')[1].split('/')[0],invitations:state.invitations,next_cursor:null}}).catch(()=>{});
    }
    if (method === 'POST' && url.pathname.endsWith('/invitations')) {
      const invitation = {id:'created-invitation',email:body.email,role:body.role,status:'pending',can_revoke:true,created_at:'2026-10-21T00:00:00Z',expires_at:'2026-10-28T00:00:00Z'};
      state.invitations.push(invitation);
      if (state.writeDelay) await new Promise(resolve=>setTimeout(resolve,state.writeDelay));
      return route.fulfill({status:201,json:{...invitation,token:code}}).catch(()=>{});
    }
    if (method === 'DELETE') {
      state.invitations = state.invitations.map(item=>({...item,status:'revoked',can_revoke:false}));
      return route.fulfill({json:{id:'created-invitation',status:'revoked'}}).catch(()=>{});
    }
    if (url.pathname.endsWith('/invitations/preview')) {
      const mode = state.mode;
      if (state.delay) await new Promise(resolve=>setTimeout(resolve,state.delay));
      if (mode !== 'ready') return route.fulfill({status:403,json:{detail:'Sign in with the invited verified email.'}}).catch(()=>{});
      return route.fulfill({json:{workspace:{id:'joined-workspace',name:'Joined workspace'},role:'Developer',expires_at:'2026-10-28T00:00:00Z'}}).catch(()=>{});
    }
    if (url.pathname.endsWith('/invitations/accept')) {
      state.accepted = true;
      if (state.writeDelay) await new Promise(resolve=>setTimeout(resolve,state.writeDelay));
      return route.fulfill({json:{workspace:{id:'joined-workspace',name:'Joined workspace'},membership:{role:'Developer'}}}).catch(()=>{});
    }
    return route.fulfill({json:{actions:[],assignees:[],policies:[],runs:[],providers:[],connections:[]}}).catch(()=>{});
  });
  await page.goto(`${origin}/?view=invitations`);
  if (join) {
    await page.getByRole('button',{name:'Invitation workspace / Invitation project',exact:true}).click();
    await page.getByRole('button',{name:'Join workspace',exact:true}).click();
  } else await page.getByRole('button',{name:'Invite Member',exact:true}).nth(entry).click();
  const dialog = page.getByRole('dialog',{name:join?'Join workspace':'Workspace invitations',exact:true});
  return {context,page,state,dialog,code};
}

for(const entry of [0,1]) test(`Workspace invitations Admin entry ${entry} opens the real management form`,async()=>{
  const f=await invitationFixture(false,entry);
  try {
    await f.dialog.getByRole('button',{name:'Create invitation',exact:true}).waitFor();
    const input = f.dialog.getByLabel('Recipient email', {exact:true});
    assert.equal(await input.evaluate(el=>getComputedStyle(el.closest('label')).display),'grid');
    assert.notEqual(await input.evaluate(el=>getComputedStyle(el).backgroundColor),'rgb(255, 255, 255)');
    assert.equal(await f.page.getByText(/is preview-only/).count(),0);
  } finally {await f.context.close();}
});

test('Workspace invitations create a private one-time code, revoke it, and never persist it in browser storage',async()=>{
  const f=await invitationFixture();
  try {
    await f.dialog.getByLabel('Recipient email',{exact:true}).fill('disposable@example.invalid');
    await f.dialog.getByRole('button',{name:'Create invitation',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'Invitation created',exact:true}).waitFor();
    assert.equal(await f.dialog.getByLabel('One-time invitation code').getAttribute('type'),'password');
    assert.equal(await f.dialog.getByLabel('One-time invitation code').inputValue(),f.code);
    assert.ok(!(await f.page.locator('body').innerText()).includes(f.code));
    assert.ok(!f.page.url().includes(f.code));
    assert.equal(await f.page.evaluate(code=>JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)]).includes(code),f.code),false);
    await f.dialog.getByRole('button',{name:'Revoke invitation for disposable@example.invalid',exact:true}).click();
    await f.dialog.getByRole('cell',{name:/revoked/}).waitFor();
    assert.equal(await f.dialog.getByLabel('One-time invitation code').count(),0);
    await f.page.keyboard.press('Escape');
    await f.page.reload();
    await f.page.getByRole('button',{name:'Invite Member',exact:true}).first().click();
    await f.dialog.getByRole('cell',{name:/revoked/}).waitFor();
    assert.equal(f.state.calls.filter(call=>call.method==='POST'&&call.path.endsWith('/invitations')).length,1);
  } finally {await f.context.close();}
});

for(const mode of ['foreign','denied','error']) test(`Workspace invitations clear editable state on ${mode} inventory`,async()=>{
  const f=await invitationFixture();
  try {
    await f.dialog.getByRole('button',{name:'Create invitation',exact:true}).waitFor();
    f.state.mode=mode;
    await f.dialog.getByRole('button',{name:'Refresh invitations',exact:true}).click();
    await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Create invitation',exact:true}).count(),0);
  } finally {await f.context.close();}
});

test('Workspace invitations require recipient review before accepting and clear the code on success',async()=>{
  const f=await invitationFixture(true);
  try {
    await f.dialog.getByLabel('Invitation code',{exact:true}).fill(f.code);
    assert.equal(await f.dialog.getByRole('button',{name:'Accept invitation',exact:true}).count(),0);
    await f.dialog.getByRole('button',{name:'Review invitation',exact:true}).click();
    await f.dialog.getByText('Workspace: Joined workspace',{exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Accept invitation',exact:true}).click();
    await f.dialog.waitFor({state:'detached'});
    await f.page.getByLabel('Invitation scope').filter({hasText:'joined-workspace'}).waitFor();
    assert.equal(f.state.calls.filter(call=>call.path.endsWith('/invitations/accept')).length,1);
    assert.equal(await f.page.evaluate(code=>JSON.stringify([Object.entries(localStorage),Object.entries(sessionStorage)]).includes(code),f.code),false);
  } finally {await f.context.close();}
});

test('Workspace invitations reject unverified recipient review without offering acceptance',async()=>{
  const f=await invitationFixture(true);
  try {
    f.state.mode='unverified';
    await f.dialog.getByLabel('Invitation code',{exact:true}).fill(f.code);
    await f.dialog.getByRole('button',{name:'Review invitation',exact:true}).click();
    await f.dialog.getByRole('alert').filter({hasText:'Sign in with the invited verified email.'}).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Accept invitation',exact:true}).count(),0);
  } finally {await f.context.close();}
});

for(const join of [false,true]) for(const target of ['Select workspace','Change account','Change environment','Sign out']) test(`Workspace invitations ${join?'accept':'create'} drops late replies on ${target}`,async()=>{
  const f=await invitationFixture(join);
  try {
    if(join) {
      await f.dialog.getByLabel('Invitation code',{exact:true}).fill(f.code);
      await f.dialog.getByRole('button',{name:'Review invitation',exact:true}).click();
      await f.dialog.getByRole('button',{name:'Accept invitation',exact:true}).waitFor();
      f.state.writeDelay=350;
      await f.dialog.getByRole('button',{name:'Accept invitation',exact:true}).click();
    } else {
      await f.dialog.getByLabel('Recipient email',{exact:true}).fill('disposable@example.invalid');
      f.state.writeDelay=350;
      await f.dialog.getByRole('button',{name:'Create invitation',exact:true}).click();
    }
    await f.page.getByRole('button',{name:target,exact:true}).evaluate(el=>el.click());
    await f.dialog.waitFor({state:'detached',timeout:1500});
    await f.page.waitForTimeout(450);
    assert.equal(await f.dialog.count(),0);
    assert.equal(await f.page.getByLabel('One-time invitation code').count(),0);
    assert.doesNotMatch(await f.page.getByLabel('Invitation scope').innerText(),/joined-workspace/);
  } finally {await f.context.close();}
});

async function releaseWorkflowFixture(kind = 'governance') {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', delay: 0, writeDelay: 0, calls: [], approvals: [], decisions: [], plans: [] };
  const options = { status: 'not_configured', reason: 'No fixture provider selected', release_references: [], target_environments: [], rollback_operations: [] };
  await context.route('**/api/**', async route => {
    const request = route.request();
    const method = request.method();
    const body = ['POST', 'PUT'].includes(method) ? request.postDataJSON() : undefined;
    const path = new URL(request.url()).pathname;
    state.calls.push({ method, path, body });
    if (path.endsWith('/cards/live')) {
      const instances = body.card_instances || body.card_titles.map(title => ({ id: title, title }));
      return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id || 'release-workspace', cards: instances.map(instance => ({
        id: instance.id, title: instance.title, card_instance_id: body.card_instances ? instance.id : undefined,
        metric: { value: 'N/A', label: 'fixture has no provider metrics' }, description: 'No provider records selected.',
        provenance: { source: 'fixture', project_id: body.project_id, workspace_id: body.workspace_id || 'release-workspace' },
      })) } }).catch(() => {});
    }
    const projectId = path.split('/projects/')[1]?.split('/')[0];
    if (method === 'GET' && (path.endsWith('/release-governance') || path.endsWith('/rollback-plans'))) {
      const mode = state.mode;
      if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
      if (mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Release workflow unavailable' } }).catch(() => {});
      const shared = { project_id: mode === 'foreign' ? 'foreign-project' : projectId, can_manage: mode !== 'readonly', deployment_options: options };
      const json = path.endsWith('/release-governance') ? { ...shared, current_user_id: 'requester', preferred_approver_role: null,
        gate_policies: [], gate_evaluations: [], approvers: [{ id: 'assigned-reviewer', display_name: 'Fixture Approver', role: 'Stakeholder' }], approvals: state.approvals.filter(item => item.project_id === projectId), decisions: state.decisions.filter(item => item.project_id === projectId),
      } : { ...shared, can_test: mode !== 'readonly', can_verify: false, history_truncated: false, plans: state.plans.filter(item => item.project_id === projectId) };
      return route.fulfill({ json }).catch(() => {});
    }
    if (method === 'POST' && path.endsWith('/release-approvals')) {
      const approval = { id: 'persisted-approval', project_id: projectId, ...body, approver: 'Fixture Approver', requested_by: 'Fixture Requester',
        status: 'pending', decision_comment: null, decided_at: null, created_at: '2026-10-21T00:00:00Z', can_decide: false };
      state.approvals.push(approval);
      if (state.writeDelay) await new Promise(resolve => setTimeout(resolve, state.writeDelay));
      return route.fulfill({ status: 201, json: approval }).catch(() => {});
    }
    if (method === 'POST' && path.endsWith('/release-decisions')) {
      const decision = { id: 'persisted-decision', project_id: projectId, ...body, recorded_by: 'Fixture Requester', decided_at: '2026-10-21T00:01:00Z' };
      state.decisions.push(decision);
      if (state.writeDelay) await new Promise(resolve => setTimeout(resolve, state.writeDelay));
      return route.fulfill({ status: 201, json: decision }).catch(() => {});
    }
    if (method === 'POST' && path.endsWith('/rollback-plans')) {
      const plan = { id: 'persisted-plan', project_id: projectId, ...body, created_by: 'Fixture Requester', updated_by: 'Fixture Requester',
        created_at: '2026-10-21T00:00:00Z', updated_at: '2026-10-21T00:00:00Z', exercises: [] };
      state.plans.push(plan);
      if (state.writeDelay) await new Promise(resolve => setTimeout(resolve, state.writeDelay));
      return route.fulfill({ status: 201, json: plan }).catch(() => {});
    }
    return route.fulfill({ json: { actions: [], assignees: [], runs: [], policies: [], providers: [], connections: [] } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=release`);
  const open = async () => {
    const button = kind === 'governance' ? page.getByTitle('Open persisted approval requests', { exact: true }) : page.getByRole('button', { name: /^Rollback plan ·/ });
    await button.click();
  };
  await open();
  const dialog = page.getByRole('dialog', { name: kind === 'governance' ? 'Approvals & decision record' : 'Rollback plans & exercises', exact: true });
  return { context, page, state, dialog, open };
}

for (const kind of ['governance', 'rollback']) test(`Release workflow ${kind} opens its API-backed form instead of preview`, async () => {
  const f = await releaseWorkflowFixture(kind);
  try {
    await f.dialog.waitFor({ timeout: 1500 });
    await f.dialog.getByRole('button', { name: 'Refresh evidence', exact: true }).waitFor();
    assert.equal(await f.page.getByText(/is preview-only/).count(), 0);
    assert.ok(f.state.calls.some(call => call.path.endsWith(kind === 'governance' ? '/release-governance' : '/rollback-plans')));
  } finally { await f.context.close(); }
});

async function fillReleaseWrite(f, kind) {
  if (kind === 'governance') {
    await f.dialog.getByLabel('Release reference / provider ref', { exact: true }).fill('disposable-release');
    await f.dialog.getByLabel('Gate', { exact: true }).fill('Disposable gate');
    return f.dialog.getByRole('button', { name: 'Create approval request', exact: true });
  }
  await f.dialog.getByLabel('Release reference', { exact: true }).fill('disposable-release');
  await f.dialog.getByLabel('Target environment', { exact: true }).fill('disposable-environment');
  await f.dialog.getByLabel('Rollback triggers', { exact: true }).fill('Simulated failure only');
  await f.dialog.getByLabel('Procedure steps', { exact: true }).fill('Record a simulated exercise\nDo not deploy anything');
  await f.dialog.getByLabel('Success criteria', { exact: true }).fill('Test-only observations recorded');
  return f.dialog.getByRole('button', { name: 'Save plan', exact: true });
}

for (const kind of ['governance', 'rollback']) {
  for (const mode of ['foreign', 'error', 'readonly']) test(`Release workflow ${kind} clears editable state on ${mode} refresh`, async () => {
    const f = await releaseWorkflowFixture(kind);
    try {
      await f.dialog.getByRole('button', { name: kind === 'governance' ? 'Create approval request' : 'Save plan', exact: true }).waitFor();
      f.state.mode = mode; f.state.delay = 100;
      await f.dialog.getByRole('button', { name: 'Refresh evidence', exact: true }).click();
      await f.dialog.getByRole('button', { name: kind === 'governance' ? 'Create approval request' : 'Save plan', exact: true }).waitFor({ state: 'detached' });
      if (mode !== 'readonly') await f.dialog.getByRole('alert').filter({ hasText: mode === 'error' ? 'Release workflow unavailable' : /did not match/ }).waitFor();
      else await f.dialog.getByText(kind === 'governance' ? 'No release approval requests have been recorded yet.' : 'No rollback plans have been saved for this project.', { exact: true }).waitFor();
      assert.equal(f.state.calls.filter(call => call.method === 'POST' && !call.path.endsWith('/cards/live')).length, 0);
    } finally { await f.context.close(); }
  });
  for (const target of ['Select Project B', 'Select workspace', 'Change persona', 'Change account', 'Change environment', 'Sign out']) {
    for (const phase of ['read', 'write']) test(`Release workflow ${kind} discards late ${phase} on ${target}`, async () => {
      const f = await releaseWorkflowFixture(kind);
      try {
        await f.dialog.getByRole('button', { name: kind === 'governance' ? 'Create approval request' : 'Save plan', exact: true }).waitFor();
        if (phase === 'read') {
          f.state.delay = 350;
          await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
        } else {
          f.state.writeDelay = 350;
          const submit = await fillReleaseWrite(f, kind);
          await submit.click();
          await f.page.waitForFunction(() => document.querySelector('.release-governance-modal button[type="submit"]')?.disabled);
        }
        await f.page.getByRole('button', { name: target, exact: true }).evaluate(el => el.click());
        await f.dialog.waitFor({ state: 'detached', timeout: 1500 });
        await f.page.waitForTimeout(450);
        assert.equal(await f.dialog.count(), 0);
        const writes = f.state.calls.filter(call => ['POST', 'PUT'].includes(call.method) && !call.path.endsWith('/cards/live'));
        assert.equal(writes.length, phase === 'write' ? 1 : 0);
        assert.ok(writes.every(call => call.path.includes('/projects/browser-fixture/')));
      } finally { await f.context.close(); }
    });
  }
  test(`Release workflow ${kind} persists one submitted record across reload and rejects duplicate clicks`, async () => {
    const f = await releaseWorkflowFixture(kind);
    try {
      await f.dialog.getByRole('button', { name: kind === 'governance' ? 'Create approval request' : 'Save plan', exact: true }).waitFor();
      const submit = await fillReleaseWrite(f, kind);
      f.state.writeDelay = 150;
      await submit.evaluate(el => { el.click(); el.click(); });
      await f.dialog.getByText(kind === 'governance' ? /Disposable gate.*disposable-release/ : /disposable-release.*disposable-environment/).first().waitFor();
      const endpoint = kind === 'governance' ? '/release-approvals' : '/rollback-plans';
      assert.equal(f.state.calls.filter(call => call.method === 'POST' && call.path.endsWith(endpoint)).length, 1);
      await f.page.keyboard.press('Escape');
      await f.dialog.waitFor({ state: 'detached' });
      await f.page.reload();
      await f.open();
      await f.dialog.getByText(kind === 'governance' ? /Disposable gate.*disposable-release/ : /disposable-release.*disposable-environment/).first().waitFor();
      assert.equal(await f.page.getByText(/is preview-only/).count(), 0);
    } finally { await f.context.close(); }
  });
}

test('Release workflow records an explicit HOLD decision and keeps unrelated preview actions blocked', async () => {
  const f = await releaseWorkflowFixture();
  try {
    await f.dialog.getByLabel('Release reference / provider ref', { exact: true }).fill('disposable-hold');
    await f.dialog.getByLabel('Rationale', { exact: true }).fill('Test only - no release authorization');
    await f.dialog.getByRole('button', { name: 'Record decision', exact: true }).click();
    await f.dialog.getByText('Test only - no release authorization', { exact: true }).waitFor();
    assert.equal(f.state.decisions.length, 1);
    assert.equal(f.state.decisions[0].decision, 'hold');
    await f.page.keyboard.press('Escape');
    await f.page.getByRole('button', { name: 'Submit Change', exact: true }).click();
    await f.page.getByText('Submit Change is preview-only; no live change was made.', { exact: true }).waitFor();
    assert.equal(f.state.calls.filter(call => call.method === 'POST' && !call.path.endsWith('/cards/live')).length, 1);
  } finally { await f.context.close(); }
});

test('Release workflow catalog Approval Queue opens the same persisted workflow', async () => {
  const f = await releaseWorkflowFixture();
  try {
    await f.dialog.waitFor();
    await f.page.keyboard.press('Escape');
    const card = f.page.getByRole('article').filter({ has: f.page.locator('.card-title').getByText('Pending Approvals', { exact: true }) });
    await card.getByRole('button', { name: 'Approval Queue', exact: true }).click();
    await f.dialog.getByRole('button', { name: 'Create approval request', exact: true }).waitFor();
    assert.equal(await f.page.getByText(/Approval Queue is preview-only/).count(), 0);
  } finally { await f.context.close(); }
});

async function deploymentLogFixture(success = false) {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', delay: 0, calls: [] };
  await context.route('**/api/**', async route => {
    const request = route.request();
    const body = request.method() === 'POST' ? request.postDataJSON() : undefined;
    state.calls.push({ method: request.method(), url: request.url(), body });
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [], runs: [], policies: [], providers: [], connections: [] } });
    const mode = state.mode;
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    if (mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Deployment catalog unavailable' } }).catch(() => {});
    const projectId = body.project_id || null;
    const workspaceId = body.workspace_id || 'deployment-workspace';
    const instances = body.card_instances || body.card_titles.map(title => ({ id: title, title }));
    const total = mode === 'zero' ? 0 : mode === 'truncated' ? 52 : 2;
    const history = { total, truncated: total > 50, entries: Array.from({ length: Math.min(total, 50) }, (_, index) => ({
      project_id: mode === 'foreign-row' ? 'foreign-project' : projectId || 'workspace-project-a',
      resource_id: 'selected-repository', source: 'github', deployment_id: `test-repo#${100 - index}`,
      target: 'disposable-test-environment', observed_at: `2026-10-21T03:${String(59 - index).padStart(2, '0')}:00Z`,
      revision: `test-sha-${index}`, status: index === 0 ? null : 'failed',
    })) };
    const cards = instances.map(instance => ({ id: instance.id, title: instance.title, card_instance_id: body.card_instances ? instance.id : undefined,
      metric: { value: ['missing', 'foreign-missing'].includes(mode) ? 'N/A' : instance.title === 'Recent Deployments' ? String(total) : '2', label: 'observed deployments' },
      description: ['missing', 'foreign-missing'].includes(mode) ? 'Wait for the selected deployment import.' : 'Retained selected deployment records, not all-time history.',
      deployment_history: mode === 'malformed' ? undefined : history,
      provenance: { project_id: ['foreign', 'foreign-missing'].includes(mode) ? 'foreign-project' : projectId,
        workspace_id: mode === 'foreign-workspace' ? 'foreign-workspace' : workspaceId,
        source: 'selected_github_deployment_attempts', formula: 'Count current selected complete retained inventories.' },
    }));
    return route.fulfill({ json: { project_id: projectId, workspace_id: workspaceId, cards } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=release${success ? '&success=1' : ''}`);
  const title = success ? 'Deployment Success' : 'Recent Deployments';
  const action = success ? 'Deployment Logs' : 'Deployment Log';
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText(title, { exact: true }) });
  await article.getByRole('button', { name: action, exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Deployment Log', exact: true });
  return { context, page, state, article, dialog, action };
}

for (const success of [false, true]) test(`Deployment Log opens the real selected history from ${success ? 'Deployment Success' : 'Recent Deployments'}`, async () => {
  const f = await deploymentLogFixture(success);
  try {
    await f.dialog.getByRole('heading', { name: '2 observed deployments' }).waitFor({ timeout: 1500 });
    assert.match(await f.dialog.innerText(), /test-repo#100/);
    assert.match(await f.dialog.innerText(), /disposable-test-environment/);
    assert.match(await f.dialog.innerText(), /Not reported/);
    assert.match(await f.dialog.innerText(), /failed/);
    assert.equal(await f.page.getByText(/is preview-only/).count(), 0);
    await f.page.keyboard.press('Shift+Tab');
    assert.equal(await f.dialog.getByText('Source and measurement limits', { exact: true }).evaluate(el => document.activeElement === el), true);
    await f.page.keyboard.press('Escape');
    await f.dialog.waitFor({ state: 'detached' });
    assert.equal(await f.article.getByRole('button', { name: f.action, exact: true }).evaluate(el => document.activeElement === el), true);
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
    assert.ok(f.state.calls.some(call => call.body?.card_titles?.length === 1 && call.body.card_titles[0] === 'Recent Deployments'));
  } finally { await f.context.close(); }
});

for (const mode of ['zero', 'truncated', 'missing', 'error', 'foreign', 'foreign-missing', 'foreign-workspace', 'foreign-row', 'malformed']) test(`Deployment Log refresh handles ${mode} without old rows`, async () => {
  const f = await deploymentLogFixture();
  try {
    await f.dialog.getByRole('heading', { name: '2 observed deployments' }).waitFor();
    f.state.mode = mode; f.state.delay = 150;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current deployment history...', { exact: true }).waitFor();
    assert.equal(await f.dialog.getByRole('table').count(), 0);
    if (mode === 'zero') {
      await f.dialog.getByRole('heading', { name: '0 observed deployments' }).waitFor();
      await f.dialog.getByText('No deployment records are retained in the complete selected inventories.', { exact: true }).waitFor();
    } else if (mode === 'truncated') {
      await f.dialog.getByRole('heading', { name: '52 observed deployments' }).waitFor();
      assert.equal(await f.dialog.getByRole('table').getByRole('row').count(), 51);
      assert.match(await f.dialog.innerText(), /Only the newest 50/);
    } else {
      const message = mode === 'missing' ? 'Wait for the selected deployment import.' : mode === 'error' ? 'Deployment catalog unavailable'
        : ['foreign-row', 'malformed'].includes(mode) ? 'Deployment history is incomplete or has invalid scope metadata. Refresh after syncing the selected sources.' : 'Deployment history did not match the selected scope.';
      await f.dialog.getByText(message, { exact: true }).waitFor();
      assert.equal(await f.dialog.getByRole('table').count(), 0);
      assert.equal(await f.dialog.getByText(/test-repo#100/).count(), 0);
    }
  } finally { await f.context.close(); }
});

for (const target of ['Select Project B', 'Select workspace', 'Change persona', 'Change account', 'Change environment', 'Sign out']) test(`Deployment Log discards pending rows on ${target}`, async () => {
  const f = await deploymentLogFixture();
  try {
    await f.dialog.getByRole('heading', { name: '2 observed deployments' }).waitFor();
    f.state.delay = 350;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current deployment history...', { exact: true }).waitFor();
    await f.page.getByRole('button', { name: target, exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
    await f.page.waitForTimeout(450);
    assert.equal(await f.dialog.count(), 0);
  } finally { await f.context.close(); }
});

test('Deployment Log workspace history requests authorized workspace scope and retains each record project identity', async () => {
  const f = await deploymentLogFixture();
  try {
    await f.dialog.getByRole('heading', { name: '2 observed deployments' }).waitFor();
    await f.page.keyboard.press('Escape');
    await f.page.getByRole('button', { name: 'Select workspace', exact: true }).click();
    await f.article.getByRole('button', { name: f.action, exact: true }).click();
    await f.dialog.getByRole('heading', { name: '2 observed deployments' }).waitFor();
    assert.match(await f.dialog.innerText(), /workspace-project-a/);
    const calls = f.state.calls.filter(call => call.body?.card_titles?.length === 1 && call.body.card_titles[0] === 'Recent Deployments');
    assert.equal(calls.at(-1).body.project_id, null);
    assert.equal(calls.at(-1).body.workspace_id, 'workspace-fixture');
  } finally { await f.context.close(); }
});

async function projectRouteFixture({ hash = '#/quality', noScope = false, duplicate = false, fullApp = false } = {}) {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', delay: 0, calls: [], duplicate };
  await context.route('**/api/**', async route => {
    const request = route.request();
    const body = request.method() === 'POST' ? request.postDataJSON() : undefined;
    state.calls.push({ url:request.url(), method:request.method(), body, user:request.headers()['x-dev-user'] });
    if (request.url().includes('/chat/conversations')) return route.fulfill({json:[]});
    if (request.url().endsWith('/onboarding/workspaces')) {
      const account = request.headers()['x-dev-user'];
      const mode = state.mode;
      if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
      if (mode === 'error') return route.fulfill({status:503,json:{detail:'Project catalog unavailable'}}).catch(() => {});
      const projects = account === 'route-account-b' ? [{id:'account-b-project',name:'Other account project',slug:'other'}]
        : [{id:'route-alpha',name:'Alpha',slug:'alpha'},{id:'route-beta',name:'Beta',slug:'beta'}];
      const workspaces = [{id:'route-workspace',name:'Route workspace',projects}];
      if (state.duplicate) workspaces.push({id:'other-workspace',name:'Other workspace',projects:[{id:'other-alpha',name:'Alpha',slug:'alpha'}]});
      return route.fulfill({json:{workspaces}}).catch(() => {});
    }
    if (request.url().endsWith('/cards/live')) return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,
      cards:(body.card_instances || body.card_titles.map(title=>({id:title,title}))).map(instance=>({id:instance.id,card_instance_id:instance.id,title:instance.title,
        metric:{value:'N/A',label:'fixture has no imported evidence'},description:'No imported evidence in routing fixture.',
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id,source:'routing_fixture'}}))}}).catch(() => {});
    return route.fulfill({json:{actions:[],assignees:[],runs:[],policies:[],providers:[],connections:[],sessions:[],members:[],requirements:[]}}).catch(() => {});
  });
  await page.goto(`${origin}/?view=routes${noScope?'&no-scope=1':''}${fullApp?'&full-app=1':''}${hash}`);
  return {context,page,state,scope:page.getByLabel('Route API scope')};
}

for(const reportScope of ['project-id','project-slug','workspace'])test(`Executive evidence reports retain ${reportScope} private links through refresh and remove them on scope change`,async()=>{
  const id='11111111-1111-4111-8111-111111111111';
  const hash=reportScope==='workspace'?`#/insights?report=${id}&workspace=route-workspace`:`#/insights/${reportScope==='project-id'?'route-alpha':'alpha'}?report=${id}`;
  const f=await projectRouteFixture({hash,noScope:true});
  try{
    await f.scope.filter({hasText:'route-workspace'}).waitFor();
    await f.page.waitForURL(reportScope==='workspace'?new RegExp(`#/insights\\?report=${id}&workspace=route-workspace$`):new RegExp(`#/insights/alpha\\?report=${id}$`));
    await f.page.reload();await f.scope.filter({hasText:'route-workspace'}).waitFor();
    assert.ok(f.page.url().includes(`report=${id}`));
    await f.page.getByRole('button',{name:'Select route Beta',exact:true}).click();
    await f.page.waitForURL(/#\/insights\/beta$/);assert.ok(!f.page.url().includes('report='));
  }finally{await f.context.close();}
});

for(const projectRef of ['route-alpha','alpha'])test(`RI session history retains ${projectRef} selected-session links through normalization and refresh`,async()=>{
  const f=await projectRouteFixture({hash:`#/intelligence/${projectRef}?ri_session=older-session`,noScope:true});
  try{
    await f.scope.filter({hasText:'route-alpha'}).waitFor();await f.page.waitForURL(/#\/intelligence\/alpha\?ri_session=older-session$/);
    await f.page.reload();await f.scope.filter({hasText:'route-alpha'}).waitFor();assert.ok(f.page.url().endsWith('ri_session=older-session'));
    await f.page.getByRole('button',{name:'Select route Beta',exact:true}).click();await f.page.waitForURL(/#\/intelligence\/beta$/);
    assert.ok(!f.page.url().includes('ri_session='));
  }finally{await f.context.close();}
});

test('Project links resolve an authorized project from All Projects without losing its API IDs', async () => {
  const f=await projectRouteFixture();
  try {
    await f.page.getByText('Route workspace',{exact:true}).first().waitFor();
    await f.page.getByRole('link',{name:'Alpha project link',exact:true}).click();
    await f.scope.filter({hasText:'route-alpha'}).waitFor({timeout:1500});
    assert.match(await f.scope.innerText(),/"workspace":"route-workspace"/);
    assert.match(f.page.url(),/#\/development\/alpha$/);
  } finally { await f.context.close(); }
});

test('Project links retain the authorized project when the full app redirects a disallowed persona view', async () => {
  const f=await projectRouteFixture({hash:'#/admin/alpha',noScope:true,fullApp:true});
  try {
    await f.scope.filter({hasText:'route-alpha'}).waitFor({timeout:1500});
    assert.doesNotMatch(await f.scope.innerText(),/"view":"admin"/);
    assert.match(f.page.url(),/\/alpha$/);
  } finally { await f.context.close(); }
});

test('Project links resolve on first load, reload and nested settings/library routes', async () => {
  const f=await projectRouteFixture({hash:'#/development/alpha',noScope:true});
  try {
    await f.scope.filter({hasText:'route-alpha'}).waitFor();
    await f.page.reload();
    await f.scope.filter({hasText:'route-alpha'}).waitFor();
    await f.page.getByRole('link',{name:'Alpha settings link',exact:true}).click();
    await f.scope.filter({hasText:'projectsettings'}).waitFor();
    assert.match(await f.scope.innerText(),/"env":"UAT"/);
    await f.page.getByRole('link',{name:'Alpha library link',exact:true}).click();
    await f.scope.filter({hasText:'projectlibrary'}).waitFor();
    assert.match(await f.scope.innerText(),/route-alpha/);
  } finally { await f.context.close(); }
});

for(const target of ['Unknown project link','Malformed project link','Unknown environment link']) test(`Project links fail closed on ${target}`,async()=>{
  const f=await projectRouteFixture();
  try {
    await f.page.getByRole('link',{name:target,exact:true}).click();
    await f.page.getByRole('alert').filter({hasText:/project link|project was not found/i}).waitFor();
    assert.match(await f.scope.innerText(),/"project":null/);
    assert.equal(await f.page.getByRole('article').count(),0);
  } finally {await f.context.close();}
});

test('Project links refuse ambiguous project slugs without an authorized workspace preference',async()=>{
  const f=await projectRouteFixture({hash:'#/development/alpha',noScope:true,duplicate:true});
  try {
    await f.page.getByRole('alert').filter({hasText:/more than one/}).waitFor();
    assert.match(await f.scope.innerText(),/"project":null/);
  } finally {await f.context.close();}
});

test('Project links use the selected workspace to disambiguate authorized duplicate slugs',async()=>{
  const f=await projectRouteFixture({duplicate:true});
  try {
    await f.page.getByRole('link',{name:'Alpha project link',exact:true}).click();
    await f.scope.filter({hasText:'route-alpha'}).waitFor();
    assert.doesNotMatch(await f.scope.innerText(),/other-alpha/);
  } finally {await f.context.close();}
});

test('Project links discard slow old routes and do not rewrite a pending requested slug',async()=>{
  const f=await projectRouteFixture();
  try {
    f.state.delay=350;
    await f.page.getByRole('link',{name:'Alpha project link',exact:true}).click();
    await f.page.getByText('Resolving authorized project link...',{exact:true}).waitFor();
    assert.match(f.page.url(),/#\/development\/alpha$/);
    assert.equal(await f.page.getByRole('article').count(),0);
    await f.page.getByRole('link',{name:'Beta project link',exact:true}).click();
    await f.scope.filter({hasText:'route-beta'}).waitFor();
    await f.page.waitForTimeout(450);
    assert.match(await f.scope.innerText(),/route-beta/);
    assert.match(f.page.url(),/#\/quality\/beta$/);
  } finally {await f.context.close();}
});

test('Project links cannot replace a newer manual project selection',async()=>{
  const f=await projectRouteFixture();
  try {
    f.state.delay=350;
    await f.page.getByRole('link',{name:'Alpha project link',exact:true}).click();
    await f.page.getByText('Resolving authorized project link...',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Select route Beta',exact:true}).click();
    await f.page.waitForTimeout(500);
    assert.match(await f.scope.innerText(),/route-beta/);
    assert.doesNotMatch(await f.scope.innerText(),/route-alpha/);
  } finally {await f.context.close();}
});

test('Project links discard the previous account catalog while lookup is pending',async()=>{
  const f=await projectRouteFixture();
  try {
    f.state.delay=350;
    await f.page.getByRole('link',{name:'Alpha project link',exact:true}).click();
    await f.page.getByText('Resolving authorized project link...',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Switch route account',exact:true}).click();
    await f.page.getByRole('alert').filter({hasText:/not found/}).waitFor();
    await f.page.waitForTimeout(450);
    assert.doesNotMatch(await f.scope.innerText(),/route-alpha/);
    assert.match(await f.scope.innerText(),/"project":null/);
    assert.equal(f.state.calls.filter(call=>call.user==='route-account-b'&&call.body?.project_id==='route-alpha').length,0);
  } finally {await f.context.close();}
});

test('Project links retain the requested URL on catalog failure and retry without old metrics',async()=>{
  const f=await projectRouteFixture();
  try {
    f.state.mode='error';
    await f.page.getByRole('link',{name:'Alpha project link',exact:true}).click();
    await f.page.getByRole('alert').filter({hasText:/Project catalog unavailable/}).waitFor();
    assert.match(f.page.url(),/#\/development\/alpha$/);
    assert.equal(await f.page.getByRole('article').count(),0);
    f.state.mode='ready';
    await f.page.getByRole('button',{name:'Retry project link',exact:true}).click();
    await f.scope.filter({hasText:'route-alpha'}).waitFor();
  } finally {await f.context.close();}
});

test('Project links allow an explicit project selection to recover from an invalid URL',async()=>{
  const f=await projectRouteFixture();
  try {
    await f.page.getByRole('link',{name:'Unknown project link',exact:true}).click();
    await f.page.getByRole('alert').filter({hasText:/not found/}).waitFor();
    await f.page.getByRole('button',{name:'Select route Beta',exact:true}).click();
    await f.page.getByRole('alert').filter({hasText:/not found/}).waitFor({state:'detached',timeout:1500});
    assert.match(await f.scope.innerText(),/route-beta/);
    assert.match(f.page.url(),/#\/quality\/beta$/);
  } finally {await f.context.close();}
});

test('Project links do not override a same-view sidebar choice while resolving',async()=>{
  const f=await projectRouteFixture();
  try {
    f.state.delay=350;
    await f.page.getByRole('link',{name:'Alpha project link',exact:true}).click();
    await f.page.getByText('Resolving authorized project link...',{exact:true}).waitFor();
    await f.page.locator('button[data-tip="Quality & Security"]').click();
    await f.page.waitForTimeout(500);
    assert.match(await f.scope.innerText(),/"view":"quality"/);
    assert.doesNotMatch(await f.scope.innerText(),/route-alpha/);
  } finally {await f.context.close();}
});

test('Project links ignore a late catalog failure after a newer manual selection',async()=>{
  const f=await projectRouteFixture();
  try {
    f.state.mode='error'; f.state.delay=350;
    await f.page.getByRole('link',{name:'Alpha project link',exact:true}).click();
    await f.page.getByText('Resolving authorized project link...',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Select route Beta',exact:true}).click();
    await f.page.waitForTimeout(500);
    assert.match(await f.scope.innerText(),/route-beta/);
    assert.equal(await f.page.getByRole('alert').filter({hasText:/Project catalog unavailable/}).count(),0);
  } finally {await f.context.close();}
});

async function securityReportFixture(entry = 'analysis') {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', delay: 0, calls: [] };
  const title = entry === 'policy' ? 'Policy Violations' : entry === 'analysis' ? 'Static Analysis' : ['scan', 'automated-scan', 'risk-scan'].includes(entry) ? 'Security Scan Results' : 'Security Findings';
  await context.route('**/api/**', async route => {
    const request = route.request();
    const body = request.method() === 'POST' ? request.postDataJSON() : undefined;
    state.calls.push({ method: request.method(), url: request.url(), body });
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [], runs: [], policies: [], members: [] } });
    const mode = state.mode;
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    if (mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Security report unavailable' } }).catch(() => {});
    const instances = body.card_instances || body.card_titles.map(name => ({ id: name, title: name }));
    const workspaceId = body.workspace_id || (body.project_id ? 'security-fixture-workspace' : null);
    const cards = instances.map(instance => ({
      id: instance.id, card_instance_id: body.card_instances ? instance.id : undefined, title: instance.title,
      metric: { value: (instance.title === title || entry === 'automated-scan' && instance.title === 'Automated Scanning') && !['missing', 'foreign-missing'].includes(mode) ? mode === 'zero' ? '0' : '3' : 'N/A', label: 'reported findings' },
      description: ['missing', 'foreign-missing'].includes(mode) ? 'Wait for the selected security import.' : 'Imported source-reported findings only.',
      details: [ { label: 'Critical findings', value: '0' }, { label: 'High findings', value: mode === 'zero' ? '0' : '2' },
        { label: 'Medium / low findings', value: mode === 'zero' ? '0' : '1' }, { label: 'Commit', value: 'security-fixture-commit' },
        { label: 'Scanner warnings / errors', value: '1' }, { label: 'Tracked source coverage', value: '9 / 10 files' } ],
      provenance: { project_id: ['foreign', 'foreign-missing'].includes(mode) ? 'foreign-project' : body.project_id,
        workspace_id: mode === 'foreign-workspace' ? 'foreign-workspace' : workspaceId,
        source: 'github_actions_sarif', formula: 'Unsuppressed source-reported results, not a safety verdict.' },
    }));
    return route.fulfill({ json: { project_id: body.project_id, workspace_id: workspaceId, cards } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=${['findings', 'policy'].includes(entry) ? 'development' : 'quality'}`);
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText(entry === 'automated-scan' ? 'Automated Scanning' : entry === 'risk-scan' ? 'Portfolio Risk Grade' : title, { exact: true }) });
  if (entry === 'risk-scan') await article.getByText('High findings · 2', { exact: true }).waitFor();
  else await article.getByText('3', { exact: true }).waitFor();
  const action = entry === 'policy' ? 'Review imported findings' : entry === 'analysis' ? 'Analysis Report' : entry === 'automated-scan' ? 'View imported scan findings' : entry === 'risk-scan' ? 'View scan findings' : entry === 'scan' ? 'Scan Report' : 'View Issues';
  await article.getByRole('button', { name: action, exact: true }).click();
  const dialog = page.getByRole('dialog', { name: title, exact: true });
  return { context, page, state, article, dialog, title, action };
}

for(const entry of ['generic','dashboard','auto-fix','cves'])test(`Security report ${entry} entry removes sample suggestions and local-only fixes`,async()=>{
  const context=await browser.newContext();context.setDefaultTimeout(5000);
  const page=await context.newPage();const calls=[];
  try{
    await context.route('**/api/**',async route=>{
      const request=route.request();calls.push({method:request.method(),url:request.url()});
      if(!request.url().endsWith('/cards/live'))return route.fulfill({json:{actions:[],assignees:[],runs:[],policies:[],members:[]}});
      const body=request.postDataJSON(),instances=body.card_instances||body.card_titles.map(title=>({id:title,title}));
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:instances.map(item=>({...item,
        metric:{value:'0',label:'open security findings'},description:'Imported test summary',details:[],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id,source:'github_dependabot',formula:'Current selected inventories only'},
      }))}});
    });
    await page.goto(`${origin}/?view=security-entry&entry=${entry}`);
    await page.getByRole('button',{name:['generic','dashboard'].includes(entry)?'Review imported findings':'Open legacy policy report',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Policy Violations',exact:true});
    await dialog.getByRole('heading',{name:'0 open security findings',exact:true}).waitFor();
    assert.match(await dialog.innerText(),/Automatic remediation is unavailable/);
    assert.doesNotMatch(await dialog.innerText(),/ENG-4419|REQ-034|92%|Resolve|Auto-Fix \(6\)|CVEs \(4\)/);
    assert.equal(await dialog.getByRole('button').count(),2);
    assert.ok(calls.every(call=>call.method==='GET'||call.url.endsWith('/cards/live')));
  }finally{await context.close();}
});

for (const entry of ['analysis', 'scan', 'automated-scan', 'risk-scan', 'findings', 'policy']) test(`Security report ${entry} opens real scoped evidence with metadata and keyboard handling`, async () => {
  const f = await securityReportFixture(entry);
  try {
    await f.dialog.getByRole('heading', { name: '3 reported findings' }).waitFor({ timeout: 1500 });
    assert.match(await f.dialog.innerText(), /security-fixture-commit/);
    assert.match(await f.dialog.innerText(), /9 \/ 10 files/);
    assert.match(await f.dialog.innerText(), /Scanner warnings \/ errors/);
    if (entry === 'policy') {
      assert.match(await f.dialog.innerText(), /Automatic remediation is unavailable/);
      assert.match(await f.dialog.innerText(), /does not evaluate custom policy compliance/);
      assert.doesNotMatch(await f.dialog.innerText(), /REQ-034|ENG-4419|92%|94%|Resolve|Review & Fix/);
      assert.equal(await f.dialog.getByRole('button').count(), 2);
    }
    assert.equal(await f.page.getByText(/is preview-only/).count(), 0);
    if (entry === 'automated-scan') {
      assert.equal(await f.article.getByRole('button', { name: 'Rerun All' }).count(), 0);
      assert.equal(await f.article.getByRole('button', { name: 'Configure' }).count(), 0);
    }
    if (entry === 'risk-scan') {
      assert.match(await f.article.innerText(), /not a portfolio grade/);
      assert.equal(await f.article.getByRole('button', { name: 'Risk Report' }).count(), 0);
    }
    await f.page.keyboard.press('Shift+Tab');
    assert.equal(await f.dialog.getByText('Source and measurement limits', { exact: true }).evaluate(el => document.activeElement === el), true);
    await f.page.keyboard.press('Tab');
    assert.equal(await f.dialog.getByRole('button', { name: 'Close', exact: true }).evaluate(el => document.activeElement === el), true);
    await f.page.keyboard.press('Escape');
    await f.dialog.waitFor({ state: 'detached' });
    assert.equal(await f.article.getByRole('button', { name: f.action, exact: true }).evaluate(el => document.activeElement === el), true);
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
    assert.ok(f.state.calls.some(call => call.body?.card_titles?.length === 1 && call.body.card_titles[0] === f.title));
  } finally { await f.context.close(); }
});

for (const entry of ['analysis', 'policy', 'automated-scan', 'risk-scan']) for (const mode of ['zero', 'missing', 'error', 'foreign', 'foreign-missing', 'foreign-workspace']) test(`Security report ${entry} refresh handles ${mode} without previous evidence`, async () => {
  const f = await securityReportFixture(entry);
  try {
    await f.dialog.getByRole('heading', { name: '3 reported findings' }).waitFor();
    f.state.mode = mode; f.state.delay = 150;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current security evidence...', { exact: true }).waitFor();
    assert.equal(await f.dialog.getByRole('table').count(), 0);
    if (mode === 'zero') {
      await f.dialog.getByRole('heading', { name: '0 reported findings' }).waitFor();
      await f.dialog.getByText(/Zero reported findings is not proof/).waitFor();
    } else {
      await f.dialog.getByText(mode === 'missing' ? 'Wait for the selected security import.' : mode === 'error' ? 'Security report unavailable' : 'Security evidence did not match the selected scope.', { exact: true }).waitFor();
      assert.equal(await f.dialog.getByRole('table').count(), 0);
      assert.equal(await f.dialog.getByText(/security-fixture-commit/).count(), 0);
    }
  } finally { await f.context.close(); }
});

for (const entry of ['analysis', 'policy']) for (const target of ['Select Project B', 'Select workspace', 'Change persona', 'Change account', 'Change security subject', 'Change security auth mode', 'Change environment', 'Sign out']) test(`Security report ${entry} discards pending old evidence on ${target}`, async () => {
  const f = await securityReportFixture(entry);
  try {
    await f.dialog.getByRole('heading', { name: '3 reported findings' }).waitFor();
    f.state.delay = 350;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current security evidence...', { exact: true }).waitFor();
    await f.page.getByRole('button', { name: target, exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
    await f.page.waitForTimeout(450);
    assert.equal(await f.dialog.count(), 0);
  } finally { await f.context.close(); }
});

async function automatedExecutionFixture({ openDialog = true } = {}) {
  const context = await browser.newContext(), page = await context.newPage();
  page.setDefaultTimeout(6000);
  const state = { mode: 'ready', delay: 0, calls: [] };
  await context.route('**/api/**', async route => {
    const request = route.request();
    state.calls.push({ method: request.method(), url: request.url() });
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
    const body = request.postDataJSON(), mode = state.mode;
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    if (mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Test inventory unavailable' } }).catch(() => {});
    const cards = (body.card_instances ?? []).map(instance => ({
      card_instance_id: instance.id, title: instance.title,
      metric: { value: instance.title === 'Automated Execution' && mode !== 'missing' ? '3' : 'N/A', label: 'automated test runs' },
      description: mode === 'missing' ? 'Sync selected test results first.' : 'Current selected JUnit runs.',
      details: instance.title === 'Quality Evidence Snapshot' ? [
        {label:'Requirement traceability',value:'Evidence present · 3 linked requirements'},
        {label:'Automated QA execution',value:mode === 'missing' ? 'N/A · Sync selected test results first.' : 'Evidence present · 3 test runs'},
        {label:'Security & compliance evidence',value:'N/A · No control mapping is configured.'},
        {label:'UAT & human sign-off',value:'No positive evidence · 0 recorded sign-offs'},
      ] : instance.title === 'Automated Execution' && mode !== 'missing' ? [
        { label: 'Latest run', value: 'GitHub run 123' }, { label: 'Source', value: 'github_actions' },
        { label: 'Test cases', value: '5' }, { label: 'Passed', value: '3' }, { label: 'Failed', value: '1' }, { label: 'Skipped', value: '1' },
      ] : [],
      provenance: { project_id: mode === 'foreign' ? 'foreign-project' : body.project_id, workspace_id: body.workspace_id || 'workspace-fixture',
        source: 'github_actions_junit_test_run_summaries', formula: 'Complete bounded selected run summaries.' },
    }));
    return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id, cards } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=quality`);
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Automated Execution', { exact: true }) });
  await article.getByText('GitHub run 123', { exact: true }).waitFor();
  const dialog = page.getByRole('dialog', { name: 'Test run history', exact: true });
  if (openDialog) {
    await article.getByRole('button', { name: 'View test evidence', exact: true }).click();
    await dialog.getByRole('heading', { name: '3 automated test runs' }).waitFor();
  }
  return { context, page, state, article, dialog };
}

test('Quality Evidence Snapshot reviews and refreshes real test evidence', async () => {
  const f = await automatedExecutionFixture({ openDialog: false });
  try {
    const snapshot = f.page.getByRole('article').filter({ has: f.page.locator('.card-title').getByText('Quality Evidence Snapshot', { exact: true }) });
    const exportButton=snapshot.getByRole('button',{name:'Export CSV',exact:true});
    const [download]=await Promise.all([f.page.waitForEvent('download'),exportButton.click()]);
    const csv=await readFile(await download.path(),'utf8');
    assert.match(csv,/Requirement traceability/);
    assert.match(csv,/N\/A · No control mapping is configured\./);
    assert.match(csv,/No positive evidence · 0 recorded sign-offs/);
    assert.match(csv,/not a release decision/i);
    await snapshot.getByRole('button', { name: 'Review Tests', exact: true }).click();
    await f.dialog.getByRole('cell', { name: 'GitHub run 123' }).waitFor();
    await f.dialog.getByRole('button', { name: 'Close', exact: true }).click();
    await f.dialog.waitFor({ state: 'detached' });
    const previousCalls = f.state.calls.filter(call => call.url.endsWith('/cards/live')).length;
    f.state.mode = 'missing';
    await snapshot.getByRole('button', { name: 'Refresh Evidence', exact: true }).click();
    await f.article.getByText('Sync selected test results first.').waitFor();
    assert.ok(f.state.calls.filter(call => call.url.endsWith('/cards/live')).length > previousCalls);
    await snapshot.getByRole('button', { name: 'Review Tests', exact: true }).click();
    await f.dialog.getByText('Sync selected test results first.').waitFor();
    assert.equal(await f.dialog.getByText('GitHub run 123').count(), 0);
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally { await f.context.close(); }
});

for (const mode of ['foreign','error']) test(`Quality Evidence Snapshot disables export for ${mode} responses`, async () => {
  const f = await automatedExecutionFixture({ openDialog: false });
  try {
    const snapshot=f.page.getByRole('article').filter({has:f.page.locator('.card-title').getByText('Quality Evidence Snapshot',{exact:true})});
    const button=snapshot.getByRole('button',{name:'Export CSV',exact:true});
    assert.equal(await button.isEnabled(),true);
    f.state.mode=mode; f.state.delay=200;
    await snapshot.getByRole('button',{name:'Refresh Evidence',exact:true}).click();
    await f.page.waitForTimeout(400);
    assert.equal(await button.isDisabled(),true);
    assert.doesNotMatch(await snapshot.innerText(),/3 linked requirements/);
  } finally { await f.context.close(); }
});

test('Quality Evidence Snapshot export does not retain a previous project during a switch', async () => {
  const f=await automatedExecutionFixture({openDialog:false});
  try {
    const snapshot=f.page.getByRole('article').filter({has:f.page.locator('.card-title').getByText('Quality Evidence Snapshot',{exact:true})});
    const button=snapshot.getByRole('button',{name:'Export CSV',exact:true});
    assert.equal(await button.isEnabled(),true);
    f.state.delay=500;
    await f.page.getByRole('button',{name:'Select Project B',exact:true}).dispatchEvent('click');
    assert.equal(await button.isDisabled(),true);
    assert.doesNotMatch(await snapshot.innerText(),/3 linked requirements/);
    await button.waitFor({state:'visible'});
  } finally { await f.context.close(); }
});

test('Automated Execution shows imported run results and opens scoped read-only evidence', async () => {
  const f = await automatedExecutionFixture();
  try {
    await f.dialog.getByRole('cell', { name: 'GitHub run 123' }).waitFor();
    await f.dialog.getByRole('cell', { name: '3', exact: true }).waitFor();
    await f.dialog.getByRole('row', { name: 'Failed 1', exact: true }).waitFor();
    await f.dialog.getByRole('row', { name: 'Skipped 1', exact: true }).waitFor();
    await f.article.getByText('Skipped', { exact: true }).waitFor();
    assert.equal(await f.article.getByRole('button', { name: 'Rerun Failed' }).count(), 0);
    await f.dialog.getByText('Source and measurement limits').click();
    await f.dialog.getByText('Source: github_actions_junit_test_run_summaries').waitFor();
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally { await f.context.close(); }
});

for (const mode of ['missing', 'error', 'foreign']) test(`Automated Execution clears old evidence on ${mode}`, async () => {
  const f = await automatedExecutionFixture();
  try {
    f.state.mode = mode; f.state.delay = 150;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current test-run evidence...').waitFor();
    assert.equal(await f.dialog.getByText('GitHub run 123').count(), 0);
    await f.dialog.getByText(mode === 'error' ? 'Test inventory unavailable' : mode === 'missing' ? 'Sync selected test results first.' : 'No current test-run evidence for the selected scope.').waitFor();
    assert.equal(await f.article.getByText('GitHub run 123').count(), 0);
  } finally { await f.context.close(); }
});

for (const change of ['Select Project B', 'Change security subject', 'Change environment']) test(`Automated Execution closes on ${change}`, async () => {
  const f = await automatedExecutionFixture();
  try {
    f.state.delay = 350;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current test-run evidence...').waitFor();
    await f.page.getByRole('button', { name: change, exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
  } finally { await f.context.close(); }
});

async function staleTestsFixture(role = 'QA Engineer') {
  const context=await browser.newContext(); context.setDefaultTimeout(5000);
  const page=await context.newPage(); const state={mode:'ready',delay:0,calls:[],analysis:'completed',archived:false,archiveConflict:false};
  await context.route('**/api/**',async route=>{
    const request=route.request(); state.calls.push({method:request.method(),url:request.url()});
    if (request.url().endsWith('/ri/archived-stale-tests')) return route.fulfill({json:{project_id:'browser-fixture',workspace_id:'workspace-fixture',can_manage:role==='QA Lead',truncated:false,items:state.archived?[{id:'case-0',title:'Stale case 0',requirement:'Source requirement',project:'Browser fixture',archived_by:'QA Lead',archived_at:'2026-11-15T00:00:00Z'}]:[]}});
    if (request.url().endsWith('/ri/test-cases/case-0/archive-stale')) {
      if (state.archiveConflict) return route.fulfill({status:409,json:{detail:'The source changed. Refresh the register before archiving.'}});
      if (request.postDataJSON().source_fingerprint!=='a'.repeat(64)) return route.fulfill({status:400,json:{detail:'Wrong fingerprint.'}});
      state.archived=true; return route.fulfill({json:{id:'case-0',status:'archived'}});
    }
    if (request.url().endsWith('/ri/test-cases/case-0/restore-stale')) {state.archived=false;return route.fulfill({json:{id:'case-0',status:'draft'}});}
    if (request.url().endsWith('/ri/sessions/source-session/analysis') && request.method()==='POST') {
      if (state.analysis==='denied') return route.fulfill({status:403,json:{detail:'Analysis permission denied.'}});
      return route.fulfill({status:202,json:{id:'analysis-fixture',status:'queued'}});
    }
    if (request.url().endsWith('/ri/analysis/analysis-fixture')) return route.fulfill({json:{status:state.analysis,error_message:state.analysis==='failed'?'Test analysis failed.':null}});
    if (!request.url().endsWith('/cards/live')) return route.fulfill({json:{actions:[],assignees:[]}});
    const body=request.postDataJSON(),mode=state.mode;
    if (state.delay) await new Promise(resolve=>setTimeout(resolve,state.delay));
    const total=mode==='zero'||state.archived?0:mode==='truncated'?51:1;
    const items=Array.from({length:mode==='zero'||state.archived?0:mode==='truncated'?50:mode==='partial'?0:1},(_,index)=>({
      id:`case-${index}`,title:`Stale case ${index}`,requirement:'Source requirement',criterion:'Updated criterion',project:'Browser fixture',source_session_id:mode==='nosession'?null:'source-session',source_fingerprint:'a'.repeat(64),
    }));
    const cards=body.card_instances.map(instance=>({id:instance.id,card_instance_id:instance.id,title:instance.title,
      metric:{value:instance.title==='Stale Test Register' && mode!=='missing'?String(total):'N/A',label:'stale generated tests'},
      description:mode==='missing'?'Run RI analysis first.':'RI source fingerprint comparison.',
      stale_case_evidence:instance.title==='Stale Test Register' && mode!=='missing'?{total,truncated:mode==='truncated',items}:undefined,
      provenance:{project_id:mode==='foreign'?'foreign-project':body.project_id,workspace_id:body.workspace_id,source:'persisted_ri_generated_test_cases_and_drift_audit_events'},
    }));
    return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards}}).catch(()=>{});
  });
  await page.goto(`${origin}/?view=quality&role=${encodeURIComponent(role)}`);
  const article=page.getByRole('article').filter({has:page.locator('.card-title').getByText('Stale Test Register',{exact:true})});
  await article.getByText('1',{exact:true}).waitFor();
  await article.getByRole('button',{name:'Review stale tests',exact:true}).click();
  return {context,page,state,article,dialog:page.getByRole('dialog',{name:'Stale test evidence',exact:true})};
}

for (const role of ['QA Engineer','QA Lead']) test(`${role} stale test evidence shows affected requirement and criterion`,async()=>{
  const f=await staleTestsFixture(role);
  try {
    await f.dialog.getByRole('heading',{name:'1 stale generated test',exact:true}).waitFor();
    for (const value of ['Stale case 0','Source requirement','Updated criterion']) await f.dialog.getByText(value,{exact:true}).waitFor();
    assert.match(await f.dialog.innerText(),/Existing stale tests remain/);
    assert.equal(await f.article.getByRole('button',{name:'Regenerate All',exact:true}).count(),0);
    assert.ok(f.state.calls.every(call=>call.method==='GET'||call.url.endsWith('/cards/live')));
  } finally {await f.context.close();}
});

test('stale test archive and restore are scoped, permission-aware, and handle source changes',async()=>{
  const denied=await staleTestsFixture('QA Engineer');
  try { await denied.dialog.getByRole('button',{name:'Archive Stale case 0'}).waitFor(); assert.equal(await denied.dialog.getByRole('button',{name:'Archive Stale case 0'}).isDisabled(),true); }
  finally {await denied.context.close();}
  const f=await staleTestsFixture('QA Lead');
  try {
    const archive=f.dialog.getByRole('button',{name:'Archive Stale case 0'});
    await archive.waitFor({state:'visible'});
    await f.page.waitForFunction(()=>Array.from(document.querySelectorAll('button')).some(el=>el.getAttribute('aria-label')==='Archive Stale case 0' && !el.disabled));
    f.state.archiveConflict=true; await archive.click();
    await f.dialog.getByRole('alert').getByText('The source changed. Refresh the register before archiving.',{exact:true}).waitFor();
    f.state.archiveConflict=false; await archive.click();
    await f.dialog.getByText('Stale test archived; its history is preserved and it can be restored.',{exact:true}).waitFor();
    await f.dialog.getByRole('heading',{name:'0 stale generated tests',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Archived tests',exact:true}).click();
    await f.dialog.getByRole('button',{name:'Restore Stale case 0'}).click();
    await f.dialog.getByText('Test restored; its current source determines whether it is stale.',{exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Current stale tests',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'1 stale generated test',exact:true}).waitFor();
  } finally {await f.context.close();}
});

test('stale test source analysis queues one scoped run and reports completion or denial',async()=>{
  const f=await staleTestsFixture();
  try {
    f.state.analysis='denied';
    await f.dialog.getByRole('button',{name:'Analyze source with RI',exact:true}).click();
    await f.dialog.getByRole('alert').getByText('Analysis permission denied.',{exact:true}).waitFor();
    f.state.analysis='failed';
    await f.dialog.getByRole('button',{name:'Analyze source with RI',exact:true}).click();
    await f.dialog.getByRole('alert').getByText('Test analysis failed.',{exact:true}).waitFor();
    f.state.analysis='completed';
    await f.dialog.getByRole('button',{name:'Analyze source with RI',exact:true}).click();
    assert.equal(await f.dialog.getByRole('button',{name:'Analyze source with RI',exact:true}).isDisabled(),true);
    await f.dialog.getByText('RI analysis completed. Review its new drafts; existing stale tests remain in the register.',{exact:true}).waitFor();
    const posts=f.state.calls.filter(call=>call.method==='POST'&&call.url.endsWith('/ri/sessions/source-session/analysis'));
    assert.equal(posts.length,3);
    assert.ok(f.state.calls.every(call=>call.method==='GET'||call.url.endsWith('/cards/live')||call.url.endsWith('/ri/sessions/source-session/analysis')));
    f.state.mode='nosession';
    await f.dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await f.dialog.getByRole('heading',{name:'1 stale generated test',exact:true}).waitFor();
    // The refreshed register replaces the earlier row asynchronously; wait for the source-less row.
    await f.dialog.getByRole('button',{name:'Analyze source with RI',exact:true,disabled:true}).waitFor();
  } finally {await f.context.close();}
});

test('stale test evidence handles zero, incomplete, truncated, missing and foreign results',async()=>{
  const f=await staleTestsFixture();
  try {
    for (const [mode,expected] of [
      ['zero','No stale generated tests were found in the complete saved inventory.'],
      ['partial','The saved stale-test rows do not match the reported total. Refresh evidence before reviewing the register.'],
      ['truncated','Showing the first 50 of 51 stale tests.'],
      ['missing','Run RI analysis first.'],
      ['foreign','No stale test evidence is available for this scope.'],
    ]) {
      f.state.mode=mode; await f.dialog.getByRole('button',{name:'Refresh evidence'}).click();
      await f.dialog.getByText(expected,{exact:true}).waitFor();
      if (['zero','partial','missing','foreign'].includes(mode)) assert.equal(await f.dialog.getByText('Stale case 0',{exact:true}).count(),0);
    }
  } finally {await f.context.close();}
});

test('stale test evidence closes when project changes during refresh',async()=>{
  const f=await staleTestsFixture();
  try {
    f.state.delay=350; await f.dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await f.dialog.getByText('Loading stale test evidence...',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Select Project B',exact:true}).evaluate(el=>el.click());
    await f.dialog.waitFor({state:'detached'});
  } finally {await f.context.close();}
});

async function qaStoriesFixture(role = 'QA Engineer') {
  const context = await browser.newContext(); context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = {mode:'ready', delay:0, calls:[]};
  await context.route('**/api/**', async route => {
    const request = route.request(); state.calls.push({method:request.method(), url:request.url()});
    if (!request.url().endsWith('/cards/live')) return route.fulfill({json:{actions:[],assignees:[]}});
    const body = request.postDataJSON(), mode = state.mode;
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    const total = mode === 'zero' ? 0 : mode === 'truncated' ? 51 : 2;
    const items = Array.from({length: mode === 'zero' ? 0 : mode === 'truncated' ? 50 : mode === 'partial' ? 1 : 2}, (_, index) => ({
      id: `STORY-${index+1}`, title: `QA story ${index+1}`, status:'Testing', provider:index ? 'azure_devops' : 'jira', source_project:`Source ${index+1}`, project:'Browser fixture',
    }));
    const cards = body.card_instances.map(instance => ({id:instance.id, card_instance_id:instance.id, title:instance.title,
      metric:{value:instance.title === 'Stories in QA' && mode !== 'missing' ? String(total) : 'N/A',label:'stories in QA'},
      description:mode === 'missing' ? 'Map exact provider statuses and sync.' : 'Mapped QA stories.',
      qa_stories:instance.title === 'Stories in QA' && mode !== 'missing' ? {total,truncated:mode === 'truncated',items} : undefined,
      provenance:{project_id:mode === 'foreign' ? 'foreign-project' : body.project_id,workspace_id:body.workspace_id,source:'selected_current_jira_ado_story_inventory'},
    }));
    return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards}}).catch(()=>{});
  });
  await page.goto(`${origin}/?view=quality&role=${encodeURIComponent(role)}`);
  const article=page.getByRole('article').filter({has:page.locator('.card-title').getByText('Stories in QA',{exact:true})});
  await article.getByText('2',{exact:true}).waitFor();
  await article.getByRole('button',{name:'Review QA stories',exact:true}).click();
  return {context,page,state,article,dialog:page.getByRole('dialog',{name:'Stories in QA',exact:true})};
}

for (const role of ['QA Engineer','QA Lead']) test(`${role} reviews real scoped QA story rows`, async () => {
  const f=await qaStoriesFixture(role);
  try {
    await f.dialog.getByRole('heading',{name:'2 stories in QA',exact:true}).waitFor();
    await f.dialog.getByText('QA story 1',{exact:true}).waitFor();
    await f.dialog.getByText('QA story 2',{exact:true}).waitFor();
    assert.match(await f.dialog.innerText(), /does not prove that testing has started/);
    assert.equal(await f.article.getByRole('button',{name:'View Blockers',exact:true}).count(),0);
    assert.ok(f.state.calls.every(call=>call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally {await f.context.close();}
});

test('QA stories handle zero, incomplete, truncated, missing and foreign evidence', async () => {
  const f=await qaStoriesFixture();
  try {
    for (const [mode,expected] of [
      ['zero','No stories are currently mapped to QA in the selected complete inventory.'],
      ['partial','The saved QA story rows do not match the reported total. Refresh the source evidence before reviewing the queue.'],
      ['truncated','Showing the first 50 of 51 stories.'],
      ['missing','Map exact provider statuses and sync.'],
      ['foreign','No QA story evidence is available for this scope.'],
    ]) {
      f.state.mode=mode;
      await f.dialog.getByRole('button',{name:'Refresh evidence'}).click();
      await f.dialog.getByText(expected,{exact:true}).waitFor();
      if (['zero','partial','missing','foreign'].includes(mode)) assert.equal(await f.dialog.getByText('QA story 1',{exact:true}).count(),0);
    }
  } finally {await f.context.close();}
});

test('QA story queue closes while refreshing if project changes', async () => {
  const f=await qaStoriesFixture();
  try {
    f.state.delay=350;
    await f.dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await f.dialog.getByText('Loading QA stories...',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Select Project B',exact:true}).evaluate(el=>el.click());
    await f.dialog.waitFor({state:'detached'});
  } finally {await f.context.close();}
});

async function defectTrendFixture(role = 'QA Engineer', view = 'quality') {
  const context = await browser.newContext({ acceptDownloads: true });
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'single', delay: 0, calls: [] };
  await context.route('**/api/**', async route => {
    const request = route.request();
    state.calls.push({method: request.method(), url: request.url()});
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
    const body = request.postDataJSON();
    const mode = state.mode;
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    const cards = body.card_instances.map(instance => ({
      id: instance.id, card_instance_id: instance.id, title: instance.title,
      metric: { value: instance.title === 'Defect Trend' && mode === 'single' ? '+1' : 'N/A', label: mode === 'multiple' ? 'per-resource open defect change' : 'open defect change' },
      description: mode === 'missing' ? 'Two complete syncs are required.' : mode === 'multiple' ? 'Per-source results; aggregate withheld.' : 'Comparison of complete sync snapshots.',
      details: instance.title !== 'Defect Trend' || mode === 'missing' ? [] : mode === 'multiple' ? [
        { label: 'Jira · open defect change', value: '+1' }, { label: 'Azure · open defect change', value: '-2' },
      ] : [
        { label: 'Selected source project', value: '=fixture,"quoted"' }, { label: 'Open defects before', value: '1' }, { label: 'Open defects now', value: '2' },
        { label: 'Prior complete sync', value: '2026-11-10T00:00:00+00:00' }, { label: 'Latest complete sync', value: '2026-11-11T00:00:00+00:00' },
      ],
      provenance: { project_id: mode === 'foreign' ? 'foreign-project' : body.project_id, workspace_id: body.workspace_id, source: 'selected_defect_inventory_history', formula: 'Latest open defects minus prior open defects.' },
    }));
    return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id, cards } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=${view}&role=${encodeURIComponent(role)}`);
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Defect Trend', { exact: true }) });
  await article.getByText('+1', { exact: true }).waitFor();
  await article.getByRole('button', { name: 'Review defect trend', exact: true }).click();
  return { context, page, state, article, dialog: page.getByRole('dialog', { name: 'Defect trend evidence', exact: true }) };
}

for (const role of ['QA Engineer', 'QA Lead']) test(`${role} defect trend reviews and exports complete snapshot evidence`, async () => {
  const f = await defectTrendFixture(role);
  try {
    await f.dialog.getByRole('heading', { name: '+1 open defect change', exact: true }).waitFor();
    assert.match(await f.dialog.innerText(), /not sprint-over-sprint/);
    assert.match(await f.dialog.innerText(), /Open defects before/);
    const downloadPromise = f.page.waitForEvent('download');
    await f.dialog.getByRole('button', { name: 'Export CSV', exact: true }).click();
    const download = await downloadPromise;
    assert.equal(download.suggestedFilename(), 'defect-trend.csv');
    const csv = await readFile(await download.path(), 'utf8');
    assert.match(csv, /"'=fixture,""quoted"""/);
    assert.match(csv, /"Open defects now","2"/);
    assert.match(csv, /"Metric","'\+1 open defect change"/);
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally { await f.context.close(); }
});

test('defect trend retains per-source results and withholds stale or foreign evidence', async () => {
  const f = await defectTrendFixture();
  try {
    f.state.mode = 'multiple';
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Per-source results; aggregate withheld.', { exact: true }).waitFor();
    await f.dialog.getByText('Jira · open defect change', { exact: true }).waitFor();
    await f.dialog.getByText('Azure · open defect change', { exact: true }).waitFor();
    f.state.mode = 'missing';
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Two complete syncs are required.', { exact: true }).waitFor();
    assert.equal(await f.dialog.getByText('Jira · open defect change', { exact: true }).count(), 0);
    f.state.mode = 'foreign';
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('No defect trend evidence is available for this scope.', { exact: true }).waitFor();
    assert.equal(await f.dialog.getByRole('button', { name: 'Export CSV' }).isDisabled(), true);
  } finally { await f.context.close(); }
});

test('defect trend closes when the project changes during refresh', async () => {
  const f = await defectTrendFixture();
  try {
    f.state.delay = 350;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading defect trend evidence...', { exact: true }).waitFor();
    await f.page.getByRole('button', { name: 'Select Project B', exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
  } finally { await f.context.close(); }
});

test('QA Lead dashboard opens the same scoped defect trend report', async () => {
  const f = await defectTrendFixture('QA Lead', 'dashboard-health');
  try {
    await f.dialog.getByRole('heading', { name: '+1 open defect change', exact: true }).waitFor();
    await f.page.getByRole('button', { name: 'Select health Project B', exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
  } finally { await f.context.close(); }
});

async function qualityDefectsFixture(mode = 'ready', role = 'QA Engineer') {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  await context.route('**/api/**', async route => {
    const request = route.request();
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
    const body = request.postDataJSON();
    const cards = body.card_instances.map(instance => ({
      id: instance.id, card_instance_id: instance.id, title: instance.title,
      metric: { value: instance.title === 'Open Defects' ? mode === 'missing' ? 'N/A' : mode === 'zero' ? '0' : '2' : 'N/A', label: 'open defects' },
      description: mode === 'missing' ? 'Selected source inventory unavailable.' : 'Current complete source inventory.',
      defects: instance.title !== 'Open Defects' || mode === 'missing' ? undefined : mode === 'zero' ? [] : [
        { id: 'QA-1', source_record_id:'defect-1', project_id:mode==='foreign-row'?'other-project':body.project_id||'project-a', workspace_id:body.workspace_id||'workspace-fixture', title: 'Actual selected defect', project: 'Provider project name', status: 'In Progress', priority: 'High', source: 'jira', url:mode==='unsafe'?'https://attacker.example/browse/QA-1':'https://example.atlassian.net/browse/QA-1' },
        ...(mode === 'partial' ? [] : [{ id: '2', source_record_id:'defect-2', project_id:body.project_id||'project-b', workspace_id:mode==='foreign-workspace'?'other-workspace':body.workspace_id||'workspace-fixture', title: 'Second selected defect', project: 'Provider project name', status: 'Not In Progress', priority: 'Low', source: 'azure_devops', url:'https://dev.azure.com/test/project/_workitems/edit/2' }]),
      ],
      provenance: { project_id: mode === 'foreign' ? 'foreign-project' : body.project_id, workspace_id: body.workspace_id||'workspace-fixture' },
    }));
    return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id, cards } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=quality&role=${encodeURIComponent(role)}`);
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Open Defects', { exact: true }) });
  await article.getByText(mode === 'missing' ? 'Selected source inventory unavailable.' : 'Current complete source inventory.', { exact: true }).first().waitFor();
  await article.getByRole('button', { name: 'View Defects', exact: true }).click();
  return { context, page, dialog: page.getByRole('dialog', { name: 'Defect Management', exact: true }) };
}

for (const role of ['QA Engineer', 'QA Lead']) test(`${role} defect review shows all scoped source rows`, async () => {
  const f = await qualityDefectsFixture('ready', role);
  try {
    await f.dialog.getByText('Actual selected defect', { exact: true }).waitFor();
    await f.dialog.getByText('Second selected defect', { exact: true }).waitFor();
    assert.equal(await f.dialog.getByRole('link',{name:'QA-1',exact:true}).getAttribute('href'),'https://example.atlassian.net/browse/QA-1');
    assert.equal(await f.dialog.getByRole('link',{name:'2',exact:true}).getAttribute('href'),'https://dev.azure.com/test/project/_workitems/edit/2');
    assert.match(await f.dialog.innerText(), /Recognized active states\s*1/);
    assert.match(await f.dialog.innerText(), /not a severity or triage decision/);
    await f.dialog.getByRole('button', { name: 'Triage', exact: true }).click();
    await f.dialog.getByText('Provider project name', { exact: true }).waitFor();
    assert.match(await f.dialog.innerText(), /2 open/);
    await f.page.getByRole('button', { name: 'Select Project B', exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
  } finally { await f.context.close(); }
});

for (const mode of ['missing', 'partial', 'foreign', 'foreign-row', 'foreign-workspace', 'zero']) test(`defect review handles ${mode} evidence without inventing zeroes`, async () => {
  const f = await qualityDefectsFixture(mode);
  try {
    if (mode === 'zero') {
      await f.dialog.getByText('No open defects were present in the latest complete source inventory.', { exact: true }).waitFor();
      assert.match(await f.dialog.innerText(), /Recognized active states\s*0/);
    } else {
      await f.dialog.getByText('Defect rows are unavailable.', { exact: true }).waitFor();
      assert.match(await f.dialog.innerText(), /Recognized active states\s*N\/A/);
      assert.doesNotMatch(await f.dialog.innerText(), /Actual selected defect/);
      if (mode === 'partial') assert.match(await f.dialog.innerText(), /details are incomplete or do not match the selected scope/);
    }
  } finally { await f.context.close(); }
});

test('defect review disables untrusted provider links', async () => {
  const f = await qualityDefectsFixture('unsafe');
  try {
    await f.dialog.getByText('Actual selected defect', { exact:true }).waitFor();
    assert.equal(await f.dialog.getByRole('link',{name:'QA-1',exact:true}).count(),0);
    await f.dialog.getByText('Provider link unavailable',{exact:true}).waitFor();
  } finally { await f.context.close(); }
});

test('workspace defect triage separates projects with identical names', async () => {
  const f = await qualityDefectsFixture();
  try {
    await f.dialog.getByRole('button',{name:'Close',exact:true}).click();
    await f.page.getByRole('button',{name:'Select workspace',exact:true}).evaluate(el=>el.click());
    const card=f.page.getByRole('article').filter({has:f.page.locator('.card-title').getByText('Open Defects',{exact:true})});
    await card.getByText('Current complete source inventory.',{exact:true}).first().waitFor();
    await card.getByRole('button',{name:'View Defects',exact:true}).click();
    await f.dialog.getByText('Actual selected defect',{exact:true}).waitFor();
    assert.match(await f.dialog.innerText(),/Projects represented\s*2/);
    await f.dialog.getByRole('button',{name:'Triage',exact:true}).click();
    await f.dialog.getByText('Provider project name (project-a)',{exact:true}).waitFor();
    await f.dialog.getByText('Provider project name (project-b)',{exact:true}).waitFor();
  } finally { await f.context.close(); }
});

async function qualityPipelineFixture(role = 'QA Engineer') {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', delay: 0, calls: [] };
  await context.route('**/api/**', async route => {
    const request = route.request();
    state.calls.push({ method: request.method(), url: request.url() });
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
    const body = request.postDataJSON();
    const mode = state.mode;
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    const cards = body.card_instances.map(instance => ({
      id: instance.id, card_instance_id: instance.id, title: instance.title,
      metric: { value: instance.title === 'Pipeline Run Status' && mode !== 'missing' ? '3' : instance.title === 'Automated Execution' ? '27' : 'N/A', label: instance.title === 'Pipeline Run Status' ? 'active runs' : 'test executions' },
      description: mode === 'missing' ? 'No current selected pipeline inventory.' : 'Current selected active runs.',
      details: instance.title === 'Pipeline Run Status' ? [{label: 'Scheduled running', value: '2'}, {label: 'Manual running', value: '1'}] : [],
      provenance: { project_id: mode === 'foreign' ? 'foreign-project' : body.project_id, workspace_id: body.workspace_id, source: 'current_selected_active_pipeline_runs', formula: 'Count selected active runs.' },
    }));
    return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id, cards } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=quality&role=${encodeURIComponent(role)}`);
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Pipeline Run Status', { exact: true }) });
  await article.getByText('3', { exact: true }).waitFor();
  return { context, page, state, article, dialog: page.getByRole('dialog', { name: 'Pipeline run evidence', exact: true }) };
}

for (const role of ['QA Engineer', 'QA Lead']) test(`${role} pipeline evidence shows active runs and refresh never triggers a pipeline`, async () => {
  const f = await qualityPipelineFixture(role);
  try {
    assert.equal(await f.article.getByRole('button', { name: 'Trigger Manual', exact: true }).count(), 0);
    await f.article.getByRole('button', { name: 'Review pipeline evidence', exact: true }).click();
    await f.dialog.getByRole('heading', { name: '3 active runs', exact: true }).waitFor();
    assert.match(await f.dialog.innerText(), /Scheduled running/);
    assert.match(await f.dialog.innerText(), /does not start a pipeline/);
    assert.doesNotMatch(await f.dialog.innerText(), /27 test executions/);
    f.state.mode = 'missing';
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('No current selected pipeline inventory.', { exact: true }).waitFor();
    assert.equal(await f.dialog.getByText('3 active runs', { exact: true }).count(), 0);
    assert.doesNotMatch(await f.dialog.innerText(), /27 test executions/);
    f.state.mode = 'foreign';
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('No current pipeline evidence for the selected scope.', { exact: true }).waitFor();
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally { await f.context.close(); }
});

test('quality pipeline evidence closes and discards pending results when projects switch', async () => {
  const f = await qualityPipelineFixture();
  try {
    await f.article.getByRole('button', { name: 'Review pipeline evidence', exact: true }).click();
    await f.dialog.getByRole('heading', { name: '3 active runs', exact: true }).waitFor();
    f.state.delay = 350;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current pipeline evidence...', { exact: true }).waitFor();
    await f.page.getByRole('button', { name: 'Select Project B', exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
  } finally { await f.context.close(); }
});

test('regression suite evidence never substitutes automated executions or pipeline runs', async () => {
  const f = await qualityPipelineFixture();
  try {
    const suites = f.page.getByRole('article').filter({ has: f.page.locator('.card-title').getByText('Regression Suites', { exact: true }) });
    await suites.getByRole('button', { name: 'Review regression results', exact: true }).click();
    const modal = f.page.getByRole('dialog', {name:'Regression suite evidence'});
    await modal.getByText('Current selected active runs.', { exact: true }).waitFor();
    assert.doesNotMatch(await modal.innerText(), /27/);
    assert.doesNotMatch(await modal.innerText(), /3 active runs/);
    assert.match(await modal.innerText(), /does not schedule or start a test run/);
    assert.equal(await suites.getByRole('button',{name:'Schedule Suite',exact:true}).count(),0);
  } finally { await f.context.close(); }
});

for (const role of ['QA Engineer','QA Lead']) test(`${role} reviews scoped mapped regression evidence`, async () => {
  const context=await browser.newContext(); context.setDefaultTimeout(5000);
  const page=await context.newPage(), state={mode:'ready',calls:[],delay:0};
  await context.route('**/api/**', async route => {
    const request=route.request(), url=new URL(request.url());
    state.calls.push({method:request.method(),path:url.pathname});
    if (!url.pathname.endsWith('/cards/live')) return route.fulfill({json:{actions:[],assignees:[]}});
    const body=request.postDataJSON(), mode=state.mode;
    if (state.delay) await new Promise(resolve=>setTimeout(resolve,state.delay));
    if (mode==='error') return route.fulfill({status:503,json:{detail:'Regression evidence unavailable'}}).catch(()=>{});
    return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:body.card_instances.map(row=>({
      id:row.id,card_instance_id:row.id,title:row.title,
      metric:{value:row.title==='Regression Suites' && mode!=='missing' ? mode==='zero'?'0%':'75%' : 'N/A',label:'regression pass rate'},
      description:mode==='missing'?'Map the exact regression suites and sync.':'Latest mapped completed runs.',
      status_line:mode==='ready'?'2 mapped suites':'No current result',
      details:row.title==='Regression Suites' && mode!=='missing'?[{label:'Tests passed / total',value:mode==='zero'?'0 / 4':'3 / 4'},{label:'Mapped suites',value:'2'}]:[],
      provenance:{project_id:mode==='foreign'?'another-project':body.project_id,workspace_id:body.workspace_id,source:'selected_testrail_regression_suite_runs',formula:'Passed mapped tests / total mapped tests'},
    }))}}).catch(()=>{});
  });
  try {
    await page.goto(`${origin}/?view=quality&role=${encodeURIComponent(role)}`);
    const card=page.getByRole('article').filter({has:page.locator('.card-title').getByText('Regression Suites',{exact:true})});
    await card.getByText('75%',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Review regression results',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Regression suite evidence'});
    await dialog.getByRole('heading',{name:'75% regression pass rate',exact:true}).waitFor();
    await dialog.getByRole('cell',{name:'3 / 4',exact:true}).waitFor();
    state.mode='zero'; await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('heading',{name:'0% regression pass rate',exact:true}).waitFor();
    state.mode='missing'; await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('Map the exact regression suites and sync.',{exact:true}).waitFor();
    state.mode='foreign'; await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('No current test-run evidence for the selected scope.',{exact:true}).waitFor();
    assert.equal(await dialog.getByRole('heading',{name:'75% regression pass rate'}).count(),0);
    state.mode='error'; await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByRole('alert').getByText('Regression evidence unavailable',{exact:true}).waitFor();
    state.mode='ready';state.delay=350; await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('Loading current test-run evidence...',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Select Project B',exact:true}).evaluate(el=>el.click());
    await dialog.waitFor({state:'detached'});
    assert.ok(state.calls.every(c=>c.method==='GET'||c.path==='/api/cards/live'));
  } finally {await context.close();}
});

async function coverageReportFixture(role = 'Admin') {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', delay: 0, calls: [] };
  await context.route('**/api/**', async route => {
    const request = route.request();
    state.calls.push({ method: request.method(), url: request.url() });
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
    const body = request.postDataJSON();
    const mode = state.mode;
    const workspace = !body.project_id && Boolean(body.workspace_id);
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    if (mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Coverage source unavailable' } }).catch(() => {});
    const cards = body.card_instances.map(instance => ({
      id: instance.id, card_instance_id: instance.id, title: instance.title,
      metric: { value: instance.title === 'Test Coverage' && mode !== 'missing' && mode !== 'foreign-missing' ? mode === 'zero' ? '0.0%' : '75.0%' : 'N/A', label: workspace ? 'weighted line coverage' : 'line coverage' },
      description: ['missing', 'foreign-missing'].includes(mode) ? 'Sync selected coverage reports first.' : 'Measured files only, not whole-repository coverage.',
      details: instance.title !== 'Test Coverage' ? [] : workspace ? [
        { label: 'Projects with coverage', value: '1 / 2' },
        { label: 'Covered / total lines', value: '15 / 20' },
        { label: 'Measured project', value: '75.0% - 15 / 20 lines' },
      ] : mode === 'uploaded' ? [
        { label: 'Latest report', value: 'coverage.info' },
        { label: 'Covered / total lines', value: '15 / 20' },
      ] : [
        { label: 'Covered / total lines', value: mode === 'zero' ? '0 / 20' : '15 / 20' },
        { label: 'Covered / total branches', value: '2 / 4' },
        { label: 'Branch coverage', value: '50.0%' },
        { label: 'Repository', value: 'test-owner/coverage-fixture' },
        { label: 'Commit', value: 'fixture-commit' },
        { label: 'Workflow run / attempt', value: '123 / 1' },
      ],
      provenance: { project_id: ['foreign', 'foreign-missing'].includes(mode) ? 'foreign-project' : body.project_id,
        workspace_id: body.workspace_id, source: workspace ? 'workspace_selected_coverage_and_uploaded_reports' : mode === 'uploaded' ? 'latest_ingested_lcov_coverage' : 'github_actions_coverage', formula: 'Covered lines divided by measured lines.', calculated_at: '2026-10-21T03:00:00Z' },
    }));
    return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id, cards } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=quality&role=${encodeURIComponent(role)}`);
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Test Coverage', { exact: true }) });
  await article.getByText('75.0%', { exact: true }).waitFor();
  await article.getByRole('button', { name: 'Coverage Report', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Coverage Report', exact: true });
  return { context, page, state, article, dialog };
}

for (const role of ['QA Engineer', 'QA Lead']) test(`${role} Test Coverage opens scoped report and refreshes saved evidence`, async () => {
  const f = await coverageReportFixture(role);
  try {
    await f.dialog.getByRole('heading',{name:'75.0% line coverage'}).waitFor();
    await f.dialog.getByRole('cell',{name:'15 / 20',exact:true}).waitFor();
    assert.match(await f.dialog.innerText(), /not whole-application coverage/);
    await f.page.keyboard.press('Escape');
    await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.article.getByRole('button',{name:'Coverage Map',exact:true}).count(),0);
    assert.equal(await f.article.getByRole('button',{name:'Run Full Scan',exact:true}).count(),0);
    const before = f.state.calls.length;
    const refreshed = f.page.waitForResponse(response => response.url().endsWith('/cards/live') && response.request().method() === 'POST');
    await f.article.getByRole('button',{name:'Refresh evidence',exact:true}).click();
    await refreshed;
    await f.article.getByText('75.0%',{exact:true}).waitFor();
    assert.ok(f.state.calls.length > before);
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally { await f.context.close(); }
});

test('Coverage Report opens real scoped line and branch evidence without preview or writes', async () => {
  const f = await coverageReportFixture();
  try {
    await f.dialog.getByRole('heading', { name: '75.0% line coverage' }).waitFor({ timeout: 1500 });
    assert.match(await f.dialog.innerText(), /15 \/ 20/);
    assert.match(await f.dialog.innerText(), /2 \/ 4/);
    assert.match(await f.dialog.innerText(), /fixture-commit/);
    assert.match(await f.dialog.innerText(), /123 \/ 1/);
    assert.equal(await f.page.getByText(/is preview-only/).count(), 0);
    await f.page.keyboard.press('Shift+Tab');
    assert.equal(await f.dialog.getByText('Source and measurement limits', { exact: true }).evaluate(el => document.activeElement === el), true);
    await f.page.keyboard.press('Tab');
    assert.equal(await f.dialog.getByRole('button', { name: 'Close', exact: true }).evaluate(el => document.activeElement === el), true);
    await f.dialog.getByText('Source and measurement limits', { exact: true }).click();
    await f.dialog.getByText(/github_actions_coverage/).waitFor();
    await f.page.keyboard.press('Escape');
    await f.dialog.waitFor({ state: 'detached' });
    assert.equal(await f.article.getByRole('button', { name: 'Coverage Report', exact: true }).evaluate(el => el === document.activeElement), true);
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally { await f.context.close(); }
});

for (const mode of ['zero', 'uploaded', 'missing', 'error', 'foreign', 'foreign-missing']) test(`Coverage Report refresh handles ${mode} without old evidence`, async () => {
  const f = await coverageReportFixture();
  try {
    await f.dialog.getByRole('heading', { name: '75.0% line coverage' }).waitFor();
    f.state.mode = mode; f.state.delay = 150;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current coverage evidence...', { exact: true }).waitFor();
    assert.equal(await f.dialog.getByRole('table').count(), 0);
    if (mode === 'zero') {
      await f.dialog.getByRole('heading', { name: '0.0% line coverage' }).waitFor();
      await f.dialog.getByRole('cell', { name: '0 / 20', exact: true }).waitFor();
    } else if (mode === 'uploaded') {
      await f.dialog.getByRole('cell', { name: 'coverage.info', exact: true }).waitFor();
      assert.equal(await f.dialog.getByText(/fixture-commit/).count(), 0);
      assert.equal(await f.dialog.getByText('Workflow run / attempt', { exact: true }).count(), 0);
    } else {
      await f.dialog.getByText(mode === 'error' ? 'Coverage source unavailable' : mode === 'missing' ? 'Sync selected coverage reports first.' : 'No current coverage evidence for the selected scope.', { exact: true }).waitFor();
      assert.equal(await f.dialog.getByRole('table').count(), 0);
      assert.equal(await f.dialog.getByText(/fixture-commit/).count(), 0);
    }
  } finally { await f.context.close(); }
});

test('Coverage Report workspace shows measured project participation without claiming missing projects have zero coverage', async () => {
  const f = await coverageReportFixture();
  try {
    await f.dialog.getByRole('heading', { name: '75.0% line coverage' }).waitFor();
    await f.page.getByRole('button', { name: 'Select workspace', exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
    await f.article.getByText('weighted line coverage', { exact: true }).waitFor();
    await f.article.getByRole('button', { name: 'Coverage Report', exact: true }).click();
    await f.dialog.getByRole('heading', { name: '75.0% weighted line coverage' }).waitFor();
    await f.dialog.getByRole('cell', { name: '1 / 2', exact: true }).waitFor();
    assert.match(await f.dialog.innerText(), /Missing reports are not treated as zero/);
  } finally { await f.context.close(); }
});

for (const target of ['Select Project B', 'Select workspace', 'Change persona', 'Change account', 'Change environment', 'Sign out']) test(`Coverage Report drops pending evidence on ${target}`, async () => {
  const f = await coverageReportFixture();
  try {
    await f.dialog.getByRole('heading', { name: '75.0% line coverage' }).waitFor();
    f.state.delay = 350;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current coverage evidence...', { exact: true }).waitFor();
    await f.page.getByRole('button', { name: target, exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
    await f.page.waitForTimeout(450);
    assert.equal(await f.dialog.count(), 0);
  } finally { await f.context.close(); }
});

async function dependencyMapFixture() {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', delay: 0, calls: [] };
  await context.route('**/api/**', async route => {
    const request = route.request();
    state.calls.push({ method: request.method(), url: request.url() });
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
    const body = request.postDataJSON();
    const mode = state.mode;
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    if (mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Dependency source unavailable' } });
    const name = body.workspace_id ? 'Workspace graph' : body.project_id === 'project-b' ? 'Project B graph' : 'Project A graph';
    const graph = { id: body.project_id ?? 'workspace-project', name, source: 'Indexed GitHub SPDX',
      relationships_declared: mode !== 'no-edges', nodes_truncated: mode === 'truncated', edges_truncated: mode === 'truncated',
      nodes: ['application', 'feature', 'runtime', '<unsafe-package>'].map(id => ({ id, name: id, version: '1.0', ecosystem: 'npm', type: 'library', group: '' })),
      edges: [{ from: 'application', to: 'feature' }, { from: 'feature', to: 'runtime' }, { from: 'runtime', to: 'application' }],
    };
    const cards = (body.card_instances ?? []).map(instance => ({
      id: instance.id, card_instance_id: instance.id, title: instance.title,
      metric: { value: instance.title === 'Shared Dependency Map' && mode !== 'missing' ? '4' : 'N/A', label: mode === 'partial' ? 'observed shared package identities (partial)' : 'mapped components' },
      description: mode === 'missing' ? 'Sync selected dependency graphs first.' : 'Current indexed package graph.',
      status_line: mode === 'partial' && instance.title === 'Shared Dependency Map' ? 'Partial coverage: 2 of 3 projects have usable graphs; 0 package inventories are truncated. The observed count is a lower bound.' : undefined,
      provenance: { project_id: mode === 'wrong' && instance.title === 'Shared Dependency Map' ? 'foreign-project' : body.project_id, workspace_id: body.workspace_id,
        source: 'selected_github_dependency_graphs', formula: 'Declared normalized package graph only.' },
      details: [{ label: 'Projects with indexed dependency graphs', value: body.workspace_id ? '2 / 2' : '1 / 1' }],
      dependency_analysis: instance.title === 'Shared Dependency Map' ? { projects_truncated: false,
        projects: body.workspace_id ? [graph, { ...graph, id: 'workspace-project-2', name: 'Second project graph' }] : [graph] } : undefined,
      dependency_change_history: instance.title === 'Shared Dependency Map' && ['history', 'history-empty'].includes(mode) ? {
        untracked_repositories: mode === 'history' ? ['example/legacy'] : ['example/engos'],
        repositories: mode === 'history' ? [{ repository: 'example/engos', tracked_since: '2026-11-18T09:00:00+00:00', last_compared_at: '2026-11-21T09:00:00+00:00', comparisons: 3, entries: [
          { observed_at: '2026-11-21T09:00:00+00:00', previous_observed_at: '2026-11-20T09:00:00+00:00', added_count: 1, removed_count: 1, version_changed_count: 1,
            added: ['<script>vite</script> (npm)'], removed: ['left-pad (npm)'], version_changed: [{ package: 'react (npm)', from: '18.3.1', to: '19.0.0' }] },
          { observed_at: '2026-11-19T09:00:00+00:00', previous_observed_at: '2026-11-18T09:00:00+00:00', comparable: false, reason: 'A dependency graph was truncated to API limits, so differences were not calculated.' },
        ] }] : [],
      } : undefined,
    }));
    return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id, cards } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=insights`);
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Shared Dependency Map', { exact: true }) });
  await article.getByText('4', { exact: true }).waitFor();
  await article.getByRole('button', { name: 'Explore Map', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Dependency Map', exact: true });
  await dialog.getByRole('heading', { name: 'Selected: application@1.0', exact: true }).waitFor();
  return { context, page, state, article, dialog };
}

test('Dependency Map displays partial coverage on both card and evidence dialog',async()=>{
  const f=await dependencyMapFixture();
  try{
    f.state.mode='partial';await f.dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await f.dialog.getByText(/Partial coverage: 2 of 3 projects/).waitFor();
    await f.article.getByText(/Partial coverage: 2 of 3 projects/).waitFor();
    await f.dialog.getByRole('heading',{name:'4 observed shared package identities (partial)'}).waitFor();
  }finally{await f.context.close();}
});

test('Dependency Map shows GitHub dependency change history as text and N/A before tracking', async () => {
  const f = await dependencyMapFixture();
  try {
    f.state.mode = 'history'; await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    const history = f.dialog.getByRole('region', { name: 'Dependency change history', exact: true });
    await history.getByText('example/engos: tracked since 2026-11-18, 3 sync comparisons').waitFor();
    await history.getByText('Added <script>vite</script> (npm)', { exact: true }).waitFor();
    await history.getByText('Removed left-pad (npm)', { exact: true }).waitFor();
    await history.getByText('react (npm): 18.3.1 → 19.0.0', { exact: true }).waitFor();
    await history.getByText(/2026-11-19: not compared · A dependency graph was truncated/).waitFor();
    await history.getByText('No change history yet: example/legacy').waitFor();
    assert.equal(await f.page.locator('script', { hasText: 'vite' }).count(), 0);
    assert.match(await history.innerText(), /not when or why the repository changed/);
    f.state.mode = 'history-empty'; await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await history.getByText(/N\/A · change history starts after the next completed GitHub sync/).waitFor();
    assert.equal(await history.getByText('example/engos: tracked since', { exact: false }).count(), 0);
    f.state.mode = 'ready'; await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await history.waitFor({ state: 'detached' });
  } finally { await f.context.close(); }
});

test('Dependency Map explores declared edges, searches identities and handles transitive cycles without runtime-impact claims', async () => {
  const f = await dependencyMapFixture();
  try {
    await f.dialog.getByRole('region', { name: 'Direct dependencies', exact: true }).getByRole('button', { name: 'feature@1.0' }).waitFor();
    await f.dialog.getByRole('region', { name: 'Direct dependents', exact: true }).getByRole('button', { name: 'runtime@1.0' }).waitFor();
    await f.dialog.getByRole('textbox', { name: 'Find package', exact: true }).fill('runtime');
    await f.dialog.getByRole('button', { name: 'runtime@1.0', exact: true }).first().click();
    await f.dialog.getByRole('heading', { name: 'Selected: runtime@1.0' }).waitFor();
    await f.dialog.getByRole('button', { name: 'Impact Analysis', exact: true }).click();
    await f.dialog.getByRole('heading', { name: '2 reachable dependent packages in this graph' }).waitFor();
    assert.equal(await f.dialog.getByRole('region', { name: 'Transitive dependents' }).getByRole('button', { name: 'runtime@1.0' }).count(), 0);
    assert.match(await f.dialog.innerText(), /does not prove affected applications/);
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
    await f.page.keyboard.press('Escape');
    await f.dialog.waitFor({ state: 'detached' });
    assert.equal(await f.article.getByRole('button', { name: 'Explore Map', exact: true }).evaluate(el => document.activeElement === el), true);
    await f.article.getByRole('button', { name: 'Impact Analysis', exact: true }).click();
    await f.dialog.getByRole('heading', { name: '2 reachable dependent packages in this graph' }).waitFor();
  } finally { await f.context.close(); }
});

for (const mode of ['no-edges', 'truncated', 'missing', 'error', 'wrong']) test(`Dependency Map handles ${mode} without retaining prior graph evidence`, async () => {
  const f = await dependencyMapFixture();
  try {
    f.state.mode = mode; f.state.delay = 150;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current dependency evidence...', { exact: true }).waitFor();
    assert.equal(await f.dialog.getByRole('heading', { name: /Selected:/ }).count(), 0);
    if (mode === 'no-edges') {
      await f.dialog.getByText('Package identities are available, but dependencies and impact cannot be determined from this source.', { exact: true }).waitFor();
      assert.equal(await f.dialog.getByRole('region', { name: 'Direct dependents' }).count(), 0);
    } else if (mode === 'truncated') await f.dialog.getByText(/Bounded graph:/).waitFor();
    else {
      await f.dialog.getByText(mode === 'error' ? 'Dependency source unavailable' : mode === 'missing' ? 'Sync selected dependency graphs first.' : 'No current dependency graph for this scope.', { exact: true }).waitFor();
      assert.equal(await f.dialog.getByRole('textbox').count(), 0);
    }
  } finally { await f.context.close(); }
});

for (const button of ['Select Project B', 'Select workspace', 'Change account', 'Change persona', 'Change environment']) test(`Dependency Map rejects pending old context on ${button}`, async () => {
  const f = await dependencyMapFixture();
  try {
    f.state.delay = 350;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current dependency evidence...', { exact: true }).waitFor();
    await f.page.getByRole('button', { name: button, exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
    await f.page.waitForTimeout(450);
    assert.equal(await f.dialog.count(), 0);
    if (button === 'Select workspace') {
      await f.article.getByRole('button', { name: 'Explore Map', exact: true }).click();
      await f.dialog.getByRole('table', { name: 'Workspace comparison and coverage' }).waitFor();
      await f.dialog.getByRole('combobox', { name: 'Project graph' }).selectOption('workspace-project-2');
      assert.equal(await f.dialog.getByRole('combobox', { name: 'Project graph' }).inputValue(), 'workspace-project-2');
    }
  } finally { await f.context.close(); }
});

async function testHistoryFixture() {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', delay: 0, calls: [], retry: false };
  await context.route('**/api/**', async route => {
    const request = route.request();
    state.calls.push({ method: request.method(), url: request.url() });
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
    const body = request.postDataJSON();
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    if (state.mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Test inventory unavailable' } });
    const cards = (body.card_instances ?? []).map(instance => ({
      id: instance.id, card_instance_id: instance.id, title: instance.title,
      metric: { value: instance.title !== 'Quality Trends' || state.mode === 'missing' ? 'N/A' : state.mode === 'zero' ? '0.0%' : '75.0%', label: 'latest test pass rate' },
      description: state.mode === 'missing' ? 'Sync complete test evidence first.' : 'Validated imported JUnit evidence.',
      details: instance.title === 'Quality Trends' ? [
        { label: 'Latest run passed / total', value: state.mode === 'zero' ? '0 / 4' : '3 / 4' },
        { label: 'Recent run history (oldest first)', value: state.mode === 'zero' ? '2026-10-20 10:00Z 0.0% (0/4)' : state.mode.startsWith('single') ? '2026-10-20 10:00Z 75.0% (3/4)' : '2026-10-19 10:00Z 50.0% (2/4); 2026-10-20 10:00Z 75.0% (3/4)' },
        { label: 'Prior pipeline run pass rate', value: state.mode.startsWith('single') ? 'N/A - a second completed run is required' : '50.0%' },
        { label: 'JUnit history scope', value: state.mode.includes('limited') ? 'History stopped before an unavailable older run; no runs across the gap are included.' : 'Newest whole runs within the bounded artifact window.' },
      ] : [],
      provenance: { project_id: state.mode === 'wrong' && instance.title === 'Quality Trends' ? 'other-project' : body.project_id, workspace_id: body.workspace_id,
        source: 'github_actions_junit_test_run_summaries', formula: 'Validated complete test counts; at most five recent runs.' },
    }));
    return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id, retry_after_seconds: state.retry ? 1 : null, cards } });
  });
  await page.goto(`${origin}/?view=insights`);
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Quality Trends', { exact: true }) });
  await article.getByText('75.0%', { exact: true }).waitFor();
  await article.getByRole('button', { name: 'Test run history', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Test run history', exact: true });
  await dialog.getByRole('heading', { name: '75.0% latest test pass rate' }).waitFor();
  return { context, page, state, dialog, article };
}

test('Test run history shows imported counts, chronology, provenance and keyboard focus without mutations', async () => {
  const f = await testHistoryFixture();
  try {
    await f.dialog.getByText('2026-10-19 10:00Z 50.0% (2/4); 2026-10-20 10:00Z 75.0% (3/4)', { exact: true }).waitFor();
    await f.dialog.getByText('Source and measurement limits', { exact: true }).click();
    await f.dialog.getByText('Source: github_actions_junit_test_run_summaries', { exact: true }).waitFor();
    assert.equal(await f.article.getByRole('button', { name: 'Judge batch unavailable', exact: true }).isEnabled(), false);
    assert.equal(await f.page.getByText(/Test run history is preview-only/).count(), 0);
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
    await f.page.keyboard.press('Escape');
    await f.dialog.waitFor({ state: 'detached' });
    assert.equal(await f.article.getByRole('button', { name: 'Test run history', exact: true }).evaluate(el => document.activeElement === el), true);
  } finally { await f.context.close(); }
});

test('Current Sprints opens scoped imported evidence and clears it on refresh failure', async () => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const state = { fail: false, calls: [] };
  try {
    await context.route('**/api/**', async route => {
      const request = route.request();
      state.calls.push({ method: request.method(), url: request.url() });
      if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
      if (state.fail) return route.fulfill({ status: 503, json: { detail: 'Sprint inventory unavailable' } });
      const body = request.postDataJSON();
      const cards = (body.card_instances ?? []).map(instance => ({
        card_instance_id: instance.id, title: instance.title,
        metric: { value: instance.title === 'Sprint / Release Orchestration' ? '2' : 'N/A', label: 'current sprints / iterations' },
        description: 'Current selected sprint evidence; release coordination is unavailable.',
        details: instance.title === 'Sprint / Release Orchestration' ? [
          { label: 'Selected boards / teams with current work', value: '2' },
          { label: 'Current work items', value: '4' },
          { label: 'Release coordination', value: 'N/A - no sprint-to-release mapping' },
          { label: 'Current sprint', value: 'Jira: Sprint A' },
          { label: 'Current sprint', value: 'Azure DevOps: Sprint B' },
        ] : [], provenance: { project_id: body.project_id, workspace_id: body.workspace_id, source: 'selected_current_sprint_membership_and_workflow_states', formula: 'Complete current sprint snapshots.' },
      }));
      return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id, cards } });
    });
    await page.goto(`${origin}/?view=insights`);
    const card = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Sprint / Release Orchestration', { exact: true }) });
    await card.getByText('2', { exact: true }).first().waitFor();
    await card.getByRole('button', { name: 'View Sprints', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Current Sprints', exact: true });
    await dialog.getByText('Jira: Sprint A', { exact: true }).waitFor();
    await dialog.getByText('Azure DevOps: Sprint B', { exact: true }).waitFor();
    await dialog.getByText('N/A - no sprint-to-release mapping', { exact: true }).waitFor();
    state.fail = true;
    await dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await dialog.getByText('Sprint inventory unavailable', { exact: true }).waitFor();
    assert.equal(await dialog.getByText('Jira: Sprint A').count(), 0);
    await page.getByRole('button', { name: 'Select Project B', exact: true }).evaluate(element => element.click());
    await dialog.waitFor({ state: 'detached' });
    assert.ok(state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally { await context.close(); }
});

for (const provider of ['github', 'azure_devops']) test(`Sprint release links use scoped ${provider} choices and can be removed`, async () => {
  const context = await browser.newContext();
  const page = await context.newPage();
  const state = { links: [], writes: [] };
  const sprint = { id: 'sprint-a', provider: 'jira', name: 'Sprint A', fingerprint: 'a'.repeat(64) };
  const release = { id: 'release-a', provider, name: 'v1', state: provider === 'github' ? 'published' : 'draft', fingerprint: 'b'.repeat(64) };
  try {
    await context.route('**/api/**', async route => {
      const req = route.request(), url = new URL(req.url());
      if (url.pathname.endsWith('/sprint-release-links') && req.method() === 'GET') {
        const project = url.pathname.split('/')[3];
        return route.fulfill({ json: { project_id: project, workspace_id: 'fixture', can_manage: true,
          sprints: [sprint], releases: [release], links: state.links, sprint_reason: null, release_reason: null } });
      }
      if (url.pathname.endsWith('/sprint-release-links') && req.method() === 'POST') {
        state.writes.push(req.postDataJSON());
        state.links = [{ id: 'link-1', sprint, release, current: true }];
        return route.fulfill({ status: 201, json: { id: 'link-1' } });
      }
      if (url.pathname.endsWith('/sprint-release-links/link-1') && req.method() === 'DELETE') {
        state.links = []; state.writes.push('delete'); return route.fulfill({ json: { deleted: true } });
      }
      if (!url.pathname.endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
      const body = req.postDataJSON();
      return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id,
        cards: (body.card_instances ?? []).map(instance => ({ card_instance_id: instance.id, title: instance.title,
          metric: { value: instance.title === 'Sprint / Release Orchestration' ? '1' : 'N/A', label: 'current sprints / iterations' },
          description: 'Current selected sprint evidence.', details: [], provenance: { project_id: body.project_id, workspace_id: body.workspace_id } })) } });
    });
    await page.goto(`${origin}/?view=insights`);
    const card = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Sprint / Release Orchestration', { exact: true }) });
    await card.getByText('1', { exact: true }).waitFor();
    await card.getByRole('button', { name: 'View Sprints', exact: true }).click();
    const dialog = page.getByRole('dialog', { name: 'Current Sprints' });
    await dialog.getByRole('option', { name: `${provider === 'github' ? 'GitHub' : 'Azure DevOps'}: v1 (${release.state})` }).waitFor({ state: 'attached' });
    const sprintSelect = dialog.getByLabel('Sprint or iteration');
    assert.equal(await sprintSelect.evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(10, 18, 40)');
    await sprintSelect.focus();
    assert.equal(await sprintSelect.evaluate(el => el === document.activeElement), true);
    await page.evaluate(() => { document.documentElement.dataset.theme = 'light'; });
    assert.equal(await sprintSelect.evaluate(el => getComputedStyle(el).color), 'rgb(26, 34, 64)');
    await page.evaluate(() => { document.documentElement.dataset.theme = 'dark'; });
    await dialog.getByLabel('Sprint or iteration').selectOption('sprint-a');
    await dialog.getByLabel(/^Release/).selectOption('release-a');
    await dialog.getByRole('button', { name: 'Link sprint to release' }).click();
    await dialog.getByText('Sprint A → v1').waitFor();
    assert.equal(state.writes[0].sprint_id, 'sprint-a');
    assert.equal(state.writes[0].release_id, 'release-a');
    await dialog.getByRole('button', { name: 'Remove link link-1' }).click();
    await dialog.getByText('No sprint-to-release links have been saved.').waitFor();
    assert.equal(state.writes[1], 'delete');
    await page.getByRole('button', { name: 'Select Project B', exact: true }).evaluate(element => element.click());
    await dialog.waitFor({ state: 'detached' });
  } finally { await context.close(); }
});

test('Test run history automatically recovers after a pending GitHub import', async () => {
  const f = await testHistoryFixture();
  try {
    f.state.mode = 'missing'; f.state.retry = true;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Sync complete test evidence first.', { exact: true }).waitFor();
    f.state.mode = 'ready'; f.state.retry = false;
    await f.dialog.getByRole('heading', { name: '75.0% latest test pass rate' }).waitFor({ timeout: 5000 });
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally { await f.context.close(); }
});

for (const mode of ['limited', 'single-limited']) test(`Test run history discloses ${mode} evidence without crossing a gap`, async () => {
  const f = await testHistoryFixture();
  try {
    f.state.mode = mode;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('History stopped before an unavailable older run; no runs across the gap are included.', { exact: true }).waitFor();
    await f.dialog.getByRole('heading', { name: '75.0% latest test pass rate' }).waitFor();
    await f.dialog.getByText(mode === 'limited' ? '50.0%' : 'N/A - a second completed run is required', { exact: true }).waitFor();
    if (mode === 'single-limited') assert.equal(await f.dialog.getByText(/2026-10-19/).count(), 0);
    assert.ok(f.state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
  } finally { await f.context.close(); }
});

for (const mode of ['zero', 'single', 'missing', 'error', 'wrong']) test(`Test run history refresh clears old evidence on ${mode}`, async () => {
  const f = await testHistoryFixture();
  try {
    f.state.mode = mode;
    f.state.delay = 150;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current test-run evidence...', { exact: true }).waitFor();
    assert.equal(await f.dialog.getByRole('table').count(), 0);
    if (mode === 'zero') await f.dialog.getByRole('heading', { name: '0.0% latest test pass rate' }).waitFor();
    else if (mode === 'single') await f.dialog.getByText('N/A - a second completed run is required', { exact: true }).waitFor();
    else {
      await f.dialog.getByText(mode === 'error' ? 'Test inventory unavailable' : mode === 'missing' ? 'Sync complete test evidence first.' : 'No current test-run evidence for the selected scope.', { exact: true }).waitFor();
      assert.equal(await f.dialog.getByRole('table').count(), 0);
    }
  } finally { await f.context.close(); }
});

for (const button of ['Select Project B', 'Change persona', 'Select workspace', 'Change account', 'Change environment']) test(`Test run history rejects pending old evidence on ${button}`, async () => {
  const f = await testHistoryFixture();
  try {
    f.state.delay = 350;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText('Loading current test-run evidence...', { exact: true }).waitFor();
    await f.page.getByRole('button', { name: button, exact: true }).evaluate(el => el.click());
    await f.dialog.waitFor({ state: 'detached' });
    await f.page.waitForTimeout(450);
    assert.equal(await f.dialog.count(), 0);
  } finally { await f.context.close(); }
});

async function collaborationFixture(source = 'slack') {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const title = source === 'slack' ? 'Team Collaboration' : 'Collaboration Rate';
  const state = { mode: 'ready', delay: 0, calls: [] };
  await context.route('**/api/**', async route => {
    const request = route.request();
    state.calls.push({ method: request.method(), url: request.url() });
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
    const body = request.postDataJSON();
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    if (state.mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Collaboration source unavailable' } });
    const cards = (body.card_instances ?? []).map(instance => ({
      id: instance.id, card_instance_id: instance.id, title: instance.title,
      metric: { value: instance.title !== title || state.mode === 'missing' ? 'N/A' : state.mode === 'zero' ? '0' : source === 'slack' ? '2' : '50.0%', label: source === 'slack' ? 'threads with replies in sampled Slack history' : 'eligible members active' },
      description: state.mode === 'missing' ? 'Sync selected channels first.' : 'Complete current aggregate inventory.',
      status_line: 'Bounded source sample',
      details: instance.title === title ? [{ label: source === 'slack' ? 'Sampled messages' : 'Eligible team members', value: source === 'slack' ? '12' : '10' }] : [],
      provenance: { project_id: state.mode === 'wrong' && instance.title === title ? 'other-project' : body.project_id, workspace_id: body.workspace_id,
        source: source === 'slack' ? 'slack_thread_activity' : 'teams_participation', formula: 'Source-backed aggregate only.' },
    }));
    return route.fulfill({ json: { project_id: body.project_id, workspace_id: body.workspace_id, cards } });
  });
  await page.goto(`${origin}/?view=insights&collaboration=${source}`);
  const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText(title, { exact: true }) });
  await article.getByText(source === 'slack' ? '2' : '50.0%', { exact: true }).waitFor();
  await article.getByRole('button', { name: 'Collaboration Report', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: 'Collaboration Report' });
  await dialog.getByRole('heading', { name: source === 'slack' ? '2 threads with replies in sampled Slack history' : '50.0% eligible members active' }).waitFor();
  return { context, page, state, dialog };
}

for (const source of ['slack', 'teams']) test(`${source} Collaboration Report shows only its real aggregate card evidence`, async () => {
  const { context, page, state, dialog } = await collaborationFixture(source);
  try {
    await dialog.getByText(source === 'slack' ? 'Sampled messages' : 'Eligible team members', { exact: true }).waitFor();
    assert.equal(await page.getByText(/Collaboration Report is preview-only/).count(), 0);
    assert.ok((await dialog.innerText()).includes('not collaboration quality') || (await dialog.innerText()).includes('not total workspace activity'));
    assert.ok(state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
    await page.keyboard.press('Escape');
    assert.equal(await dialog.count(), 0);
  } finally { await context.close(); }
});

for (const mode of ['zero', 'missing', 'error', 'wrong']) test(`Collaboration Report refresh clears old evidence on ${mode}`, async () => {
  const { context, state, dialog } = await collaborationFixture();
  try {
    state.mode = mode;
    await dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    if (mode === 'zero') await dialog.getByRole('heading', { name: '0 threads with replies in sampled Slack history' }).waitFor();
    else await dialog.getByText(mode === 'error' ? 'Collaboration source unavailable' : mode === 'missing' ? 'Sync selected channels first.' : 'Select and sync an authorized collaboration source.', { exact: true }).waitFor();
    assert.equal(await dialog.getByRole('heading', { name: '2 threads with replies in sampled Slack history' }).count(), 0);
    if (mode !== 'zero') assert.equal(await dialog.getByText('12', { exact: true }).count(), 0);
  } finally { await context.close(); }
});

for (const button of ['Select Project B', 'Change persona', 'Select workspace', 'Change account', 'Change environment']) test(`Collaboration Report rejects pending old context on ${button}`, async () => {
  const { context, page, state, dialog } = await collaborationFixture();
  try {
    state.delay = 350;
    await dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await dialog.getByText('Loading current collaboration evidence...', { exact: true }).waitFor();
    await page.getByRole('button', { name: button, exact: true }).evaluate(element => element.click());
    await dialog.waitFor({ state: 'detached' });
    await page.waitForTimeout(450);
    assert.equal(await dialog.count(), 0);
  } finally { await context.close(); }
});

for (const button of ['Change account', 'Change environment']) test(`live card cache reloads on ${button}`, async () => {
  const { context, page, state, dialog } = await collaborationFixture();
  try {
    await page.keyboard.press('Escape');
    state.mode = 'zero';
    const before = state.calls.filter(call => call.url.endsWith('/cards/live')).length;
    await page.getByRole('button', { name: button, exact: true }).click();
    const article = page.getByRole('article').filter({ has: page.locator('.card-title').getByText('Team Collaboration', { exact: true }) });
    await article.getByText('0', { exact: true }).waitFor();
    assert.ok(state.calls.filter(call => call.url.endsWith('/cards/live')).length > before);
    await article.getByRole('button', { name: 'Collaboration Report', exact: true }).click();
    await dialog.getByRole('heading', { name: '0 threads with replies in sampled Slack history' }).waitFor();
    assert.equal(await dialog.getByRole('heading', { name: '2 threads with replies in sampled Slack history' }).count(), 0);
  } finally { await context.close(); }
});

async function auditFixture() {
  const context = await browser.newContext();
  const page = await context.newPage();
  const state = { mode: 'ready', calls: [], delay: 0 };
  await context.route('**/api/**', async route => {
    const request = route.request();
    state.calls.push({ url: request.url(), method: request.method(), body: request.postData() });
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    if (state.mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Audit unavailable' } });
    if (request.url().endsWith('/release-gate-policies')) return route.fulfill({ json: {
      project_id: state.mode === 'wrong' ? 'other' : 'browser-fixture', policies: state.mode === 'empty' ? [] : [
        { name: 'Saved quality threshold', family: 'quality', source: 'test_pass_rate', operator: 'at_least', threshold: 90 },
      ],
    } });
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: {} });
    const body = request.postDataJSON();
    const title = body.card_titles[0];
    const unavailable = title === 'Gate Override Log' || state.mode === 'missing';
    return route.fulfill({ json: { project_id: state.mode === 'wrong' ? 'other' : body.project_id, workspace_id: body.workspace_id, cards: [{
      id: 'audit', title, metric: { value: unavailable ? 'N/A' : state.mode === 'empty' ? '0' : '17', label: 'persisted events' },
      description: 'Persisted override workflow unavailable', details: unavailable ? [] : [{ label: '2026-10-20T10:00:00Z', value: 'integration: sync' }],
      provenance: { project_id: body.project_id, workspace_id: body.workspace_id },
    }] } });
  });
  await page.goto(`${origin}/?view=audit`);
  await page.getByRole('button', { name: 'Open audit evidence' }).click();
  await page.getByRole('heading', { name: '17 persisted events' }).waitFor();
  return { context, page, state, dialog: page.getByRole('dialog', { name: 'Gate Override Log' }) };
}

test('audit evidence uses persisted scope and saved gate policies without mutations', async () => {
  const { context, page, state, dialog } = await auditFixture();
  try {
    await dialog.getByText('integration: sync', { exact: true }).waitFor();
    assert.equal(await dialog.getByText(/FlowLine|InsightEdge|worknest/).count(), 0);
    assert.equal(await dialog.getByRole('button', { name: /Revoke|Approve/ }).count(), 0);
    await dialog.getByRole('button', { name: 'Saved policies', exact: true }).click();
    await dialog.getByText('Saved quality threshold', { exact: true }).waitFor();
    assert.equal(state.calls.filter(call => call.url.endsWith('/release-gate-policies'))[0].method, 'GET');
    assert.ok(state.calls.every(call => call.method === 'GET' || call.url.endsWith('/cards/live')));
    await page.keyboard.press('Escape');
    assert.equal(await dialog.count(), 0);
    assert.equal(await page.getByRole('button', { name: 'Open audit evidence' }).evaluate(element => element === document.activeElement), true);
  } finally { await context.close(); }
});

for (const mode of ['empty', 'wrong', 'error']) test(`saved policies show honest ${mode} state without old thresholds`, async () => {
  const { context, state, dialog } = await auditFixture();
  try {
    await dialog.getByRole('button', { name: 'Saved policies', exact: true }).click();
    await dialog.getByText('Saved quality threshold', { exact: true }).waitFor();
    state.mode = mode;
    await dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    const expected = { empty: 'No saved release gate policies in this project.', wrong: 'Policy evidence did not match the selected project.', error: 'Audit unavailable' }[mode];
    await dialog.getByText(expected, { exact: true }).waitFor();
    assert.equal(await dialog.getByText('Saved quality threshold', { exact: true }).count(), 0);
  } finally { await context.close(); }
});

test('audit keyboard focus wraps within the dialog', async () => {
  const { context, page, dialog } = await auditFixture();
  try {
    await dialog.getByRole('button', { name: 'Close', exact: true }).focus();
    await page.keyboard.press('Shift+Tab');
    assert.equal(await dialog.getByRole('button', { name: 'Refresh evidence' }).evaluate(element => element === document.activeElement), true);
    await page.keyboard.press('Tab');
    assert.equal(await dialog.getByRole('button', { name: 'Close', exact: true }).evaluate(element => element === document.activeElement), true);
  } finally { await context.close(); }
});

for (const mode of ['empty', 'error', 'wrong', 'missing']) test(`audit refresh clears old evidence on ${mode}`, async () => {
  const { context, state, dialog } = await auditFixture();
  try {
    state.mode = mode;
    await dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    const expected = { empty: 'No persisted audit events in the selected scope.', error: 'Audit unavailable', wrong: 'Audit evidence did not match the selected scope.', missing: 'Persisted override workflow unavailable' }[mode];
    await dialog.getByText(expected, { exact: true }).waitFor();
    assert.equal(await dialog.getByText('integration: sync', { exact: true }).count(), 0);
  } finally { await context.close(); }
});

for (const button of ['Select Project B', 'Change persona', 'Select workspace']) test(`audit pending refresh is discarded on ${button}`, async () => {
  const { context, page, state, dialog } = await auditFixture();
  try {
    state.delay = 350;
    await dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await dialog.getByText('Loading persisted evidence...', { exact: true }).waitFor();
    assert.equal(await dialog.getByText('integration: sync', { exact: true }).count(), 0);
    await page.getByRole('button', { name: button, exact: true }).evaluate(element => element.click());
    await dialog.waitFor({ state: 'detached' });
    await page.waitForTimeout(450);
    assert.equal(await dialog.count(), 0);
    if (button === 'Select workspace') {
      state.delay = 0;
      await page.getByRole('button', { name: 'Open audit evidence' }).click();
      await dialog.getByRole('heading', { name: '17 persisted events' }).waitFor();
      await dialog.getByRole('button', { name: 'Saved policies', exact: true }).click();
      await dialog.getByText('Select one project to view its saved release gate policies.', { exact: true }).waitFor();
      assert.equal(state.calls.filter(call => call.url.endsWith('/release-gate-policies')).length, 0);
    }
  } finally { await context.close(); }
});
before(async () => {
  server = createServer(async (req, res) => {
    const pathname = new URL(req.url, 'http://fixture').pathname;
    const file = pathname === '/' ? 'index.html' : pathname.slice(1);
    if (!/^(index\.html|assets\/[\w.-]+|(integration-oauth-complete|session-complete)\.(html|js))$/.test(file)) {
      res.writeHead(404).end(); return;
    }
    try {
      const contents = await readFile(resolve('test-results/integration-browser-app', file));
      res.setHeader('Content-Type', file.endsWith('.js') ? 'text/javascript' : file.endsWith('.css') ? 'text/css' : 'text/html');
      res.end(contents);
    } catch { res.writeHead(404).end(); }
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  origin = `http://127.0.0.1:${server.address().port}`;
  browser = await chromium.launch({ headless: true, executablePath: process.env.ENGOS_BROWSER_EXECUTABLE });
});
after(async () => { await browser?.close(); await new Promise(resolve => server?.close(resolve)); });

async function waiverFixture(entry='direct',mode='ready') {
  const context=await browser.newContext();context.setDefaultTimeout(6000);const page=await context.newPage();
  const stamp='2026-10-25T13:00:00Z',fp='a'.repeat(64),source='b'.repeat(64),base='c'.repeat(64);
  const gate={name:'Recorded coverage gate',family:'quality',source:'ac_coverage',operator:'at_least',threshold:100};
  const raw={...gate,source_label:'Requirements with acceptance criteria',source_title:'AC Coverage',unit:'percent',value:50,status:'failed',source_fingerprint:source};
  const state={mode,calls:[],policy:null,policies:[],rows:[],reviewer:false,holdRead:false,holdWrite:false,started:null,releaseRead:null,releaseWrite:null};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url()),body=req.method()==='POST'?req.postDataJSON():null;
    state.calls.push({method:req.method(),path:url.pathname,body});
    if(url.pathname.endsWith('/cards/live'))return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||body.card_titles.map(title=>({id:title,title}))).map(r=>({...r,metric:{value:'0',label:'active scoped gate waivers'},details:[],description:'Saved scoped waiver evidence',provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}}).catch(()=>{});
    const match=url.pathname.match(/\/api\/(projects|workspaces)\/([^/]+)\/(gate-overrides|gate-override-policies)(?:\/([^/]+)\/(transitions|history))?$/);
    if(!match)return route.fulfill({json:{providers:[],connections:[],actions:[]}}).catch(()=>{});
    const project=match[1]==='projects'?match[2]:null,workspace='workspace-fixture';
    const root={project_id:project,workspace_id:workspace};
    if(req.method()==='GET'&&state.holdRead){state.started?.();await new Promise(resolve=>state.releaseRead=resolve);}
    if(req.method()==='POST'&&state.holdWrite){state.started?.();await new Promise(resolve=>state.releaseWrite=resolve);}
    const send=json=>route.fulfill({json}).catch(()=>{});
    if(state.mode==='error')return route.fulfill({status:503,json:{detail:'Saved waiver evidence unavailable'}}).catch(()=>{});
    if(req.method()==='POST'&&state.mode==='conflict')return route.fulfill({status:409,json:{detail:'Policy or source changed. Refresh before deciding.'}}).catch(()=>{});
    if(match[3]==='gate-override-policies'){
      if(req.method()==='POST'){
        const p={...root,id:`policy-${body.expected_version+1}`,version:body.expected_version+1,name:body.name,rationale:body.rationale,rules:body.rules,
          gates_snapshot:[gate],gate_policy_fingerprint:base,approved_by_name:'Saved policy manager',created_at:stamp,current:true,reason:null};
        state.policy=p;state.policies.unshift(p);return send(state.mode==='wrong-save'?{...p,project_id:'foreign'}:p);
      }
      const start=url.searchParams.has('before_version')?50:0;
      return send({...root,policies:state.policies.slice(start,start+50).map(p=>({...p,current:p.id===state.policy?.id,reason:p.id===state.policy?.id?null:'Superseded policy version'})),next_before_version:state.policies.length>50&&!start?state.policies[49].version:null});
    }
    if(match[5]==='history')return send({...root,override_id:state.mode==='foreign-journal'?'foreign':match[4],events:(state.rows.find(r=>r.id===match[4])?.events||[]).toReversed(),next_before_version:null});
    const visible=r=>{const {events,...row}=r;return {...row,actions:!project||state.mode==='read-only'?[]:row.status==='pending'?state.reviewer?['approve','reject','revoke']:['cancel','revoke']:row.status==='approved'?['revoke']:[],
      effective_status:state.mode==='stale'&&['pending','approved'].includes(row.status)?'source_changed':row.effective_status};};
    if(match[5]==='transitions'){
      const row=state.rows.find(r=>r.id===match[4]);row.version++;row.status={approve:'approved',reject:'rejected',revoke:'revoked',cancel:'cancelled'}[body.action];row.effective_status=row.status==='approved'?'active':row.status;
      row.events.push({version:row.version,action:body.action,actor_name:'Independent reviewer',note:body.note,created_at:stamp});return send(visible(row));
    }
    if(req.method()==='POST'){
      const row={...root,id:`waiver-${state.rows.length+1}`,project_name:'Browser fixture',policy_id:state.policy.id,policy_version:body.policy_version,gate_fingerprint:fp,source_fingerprint:source,snapshot:raw,
        requested_by:'requester',reviewer_id:body.reviewer_id,requester_name:'Saved requester',reviewer_name:'Independent reviewer',release_reference:body.release_reference,target_environment:body.target_environment,
        rationale:body.rationale,compensating_controls:body.compensating_controls,expires_at:body.expires_at,status:'pending',effective_status:'pending',version:1,created_at:stamp,updated_at:stamp,
        events:[{version:1,action:'requested',actor_name:'Saved requester',note:body.rationale,created_at:stamp}]};state.rows.unshift(row);return send(visible(row));
    }
    const summary=Object.fromEntries(['pending','active','rejected','revoked','cancelled','expired','policy_changed','authority_unavailable','source_changed','record_unavailable'].map(s=>[s,0]));
    const all=state.rows.map(visible);all.forEach(r=>summary[r.effective_status]++);
    const start=url.searchParams.has('after')?50:0;
    const rule=state.policy?.rules[0];
    const d={...root,source:'persisted_gate_overrides',limit:'A scoped waiver is not a passed gate, release approval or provider deployment.',read_only:!project,can_manage:!!project&&state.mode!=='read-only',can_request:!!project&&!!rule&&state.mode!=='read-only',
      policy:project?state.policy:null,policy_reason:project&&!state.policy?'No explicit waiver policy is configured. No gate can be waived.':null,gate_policy_fingerprint:project?base:null,
      gate_options:project?[{gate_fingerprint:fp,policy:gate}]:[],reviewer_role_options:project?['admin','release manager','eng manager']:[],
      members:project?[{id:'requester',name:'Saved requester',role:'Admin'},{id:'reviewer',name:'Independent reviewer',role:'Release Manager'}]:[],
      candidates:project&&rule?[{gate_fingerprint:fp,snapshot:raw,rule,reviewer_ids:state.reviewer?['requester']:['reviewer']}]:[],summary,total:all.length,next_cursor:all.length>50&&!start?all[49].id:null,requests:all.slice(start,start+50),calculated_at:stamp};
    if(state.mode==='foreign')d.project_id='foreign';
    if(state.mode==='foreign-row'&&d.requests.length)d.requests[0]={...d.requests[0],workspace_id:'foreign'};
    if(state.mode==='invented')d.summary.active=87;
    if(state.mode==='bad-candidate'&&d.candidates.length)d.candidates[0].reviewer_ids=['foreign'];
    return send(d);
  });
  await page.goto(`${origin}/?view=waivers&entry=${entry}`);
  const open=async()=>{if(entry==='native')await page.locator('article.card').filter({has:page.getByText('Gate Override Log',{exact:true})}).getByRole('button',{name:'View All',exact:true}).click();else await page.getByRole('button',{name:entry==='release'?'Gate waivers':entry==='generic'?'Override history':'Open gate waivers',exact:true}).click();};
  await open();const dialog=page.getByRole('dialog',{name:'Gate waivers',exact:true});await dialog.waitFor();
  return {context,page,state,dialog,open};
}
async function configureWaiver(f){
  await f.dialog.getByRole('button',{name:'Waiver policy',exact:true}).click();
  await f.dialog.getByLabel('Policy name',{exact:true}).fill('Disposable scoped waiver policy');
  await f.dialog.getByLabel('Allow scoped review for Recorded coverage gate',{exact:true}).check();
  await f.dialog.getByLabel('Maximum hours for Recorded coverage gate',{exact:true}).fill('1');
  await f.dialog.getByLabel('release manager for Recorded coverage gate',{exact:true}).check();
  await f.dialog.getByLabel('Policy rationale',{exact:true}).fill('Explicit independent test review only; no provider execution.');
  await f.dialog.getByRole('button',{name:'Save new waiver policy version',exact:true}).click();
  await f.dialog.getByText(/Saved policy: Disposable scoped waiver policy, version 1/).waitFor();
  await f.dialog.getByRole('button',{name:'Saved requests',exact:true}).click();
}
async function fillWaiver(f){
  try {await f.dialog.getByLabel('Eligible gate',{exact:true}).selectOption({label:'Recorded coverage gate / failed / 50'});}
  catch(error){throw new Error(`${error.message}\nFixture policy: ${JSON.stringify(f.state.policy)}\nDialog: ${await f.dialog.innerText()}`);}
  await f.dialog.getByLabel('Independent reviewer',{exact:true}).selectOption('reviewer');
  await f.dialog.getByLabel('Exact release reference',{exact:true}).fill('disposable-release');
  await f.dialog.getByLabel('Waiver rationale',{exact:true}).fill('Disposable independent waiver rationale');
  await f.dialog.getByLabel('Compensating controls',{exact:true}).fill('Human approval still required; never execute providers.');
}
for(const entry of ['direct','signal','generic','native','release'])test(`gate waiver ${entry} entry contains no sample waivers and requires explicit policy`,async()=>{
  const f=await waiverFixture(entry);try{
    await f.dialog.getByText('No explicit waiver policy is configured. No gate can be waived.',{exact:true}).waitFor();
    assert.doesNotMatch(await f.dialog.innerText(),/InsightEdge|FlowLine|J\. Vossough|Gate bypass activated/);
    assert.equal(await f.dialog.getByRole('button',{name:'Request independent waiver review',exact:true}).count(),0);
    assert.equal(f.state.calls.filter(c=>c.method==='POST'&&!c.path.endsWith('/cards/live')).length,0);
  }finally{await f.context.close();}
});
test('gate waiver saves explicit policy, independently approves, revokes and retains original failed evidence and journal',async()=>{
  const f=await waiverFixture();try{
    await configureWaiver(f);await fillWaiver(f);await f.dialog.getByRole('button',{name:'Request independent waiver review',exact:true}).click();
    await f.dialog.getByText(/Effective state: pending\. Saved decision: pending\. Version 1/).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Approve waiver',exact:true}).count(),0);
    f.state.reviewer=true;f.state.policy.rules[0].reviewer_roles.push('admin');
    await f.dialog.getByRole('button',{name:'Refresh waivers',exact:true}).click();
    await f.dialog.getByLabel('Decision note for waiver-1',{exact:true}).fill('Independent approval of this exact test scope');
    await f.dialog.getByRole('button',{name:'Approve waiver',exact:true}).click();
    await f.dialog.getByText(/Effective state: active\. Saved decision: approved\. Version 2/).waitFor();
    await f.dialog.getByText(/Raw gate: Recorded coverage gate: failed; 50 %/).waitFor();
    await f.dialog.getByLabel('Decision note for waiver-1',{exact:true}).fill('Revoke this disposable test waiver');
    await f.dialog.getByRole('button',{name:'Revoke waiver',exact:true}).click();
    await f.dialog.getByText(/Effective state: revoked\. Saved decision: revoked\. Version 3/).waitFor();
    await f.dialog.getByRole('button',{name:'Decision history for waiver-1',exact:true}).click();
    await f.dialog.getByText(/Version 1: requested by Saved requester/).waitFor();await f.dialog.getByText(/Version 2: approve by Independent reviewer/).waitFor();await f.dialog.getByText(/Version 3: revoke by Independent reviewer/).waitFor();
    assert.equal(f.state.calls.filter(c=>c.path.endsWith('/transitions')).length,2);
    await f.dialog.getByRole('button',{name:'Policy history',exact:true}).click();await f.dialog.getByText(/Archived threshold: Recorded coverage gate \/ ac_coverage/).waitFor();
    await f.dialog.getByRole('button',{name:'Waiver policy',exact:true}).click();await f.dialog.getByLabel('Allow scoped review for Recorded coverage gate',{exact:true}).uncheck();
    await f.dialog.getByLabel('Policy rationale',{exact:true}).fill('Explicitly disable all future waiver requests.');await f.dialog.getByRole('button',{name:'Save new waiver policy version',exact:true}).click();
    await f.dialog.getByText(/Saved policy: Disposable scoped waiver policy, version 2/).waitFor();assert.equal(f.state.policy.rules.length,0);
  }finally{await f.context.close();}
});
for(const mode of ['foreign','invented','error','read-only'])test(`gate waiver handles ${mode} without invented authority or values`,async()=>{
  const f=await waiverFixture('direct',mode);try{
    if(mode==='read-only'){await f.dialog.getByRole('button',{name:'Waiver policy',exact:true}).click();await f.dialog.getByText('Your actual workspace membership does not permit editing waiver policy.',{exact:true}).waitFor();}
    else await f.dialog.getByRole('alert').waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Save new waiver policy version',exact:true}).count(),0);
  }finally{await f.context.close();}
});
for(const mode of ['foreign-row','bad-candidate','invented','error','stale'])test(`gate waiver refresh clears old data and handles ${mode}`,async()=>{
  const f=await waiverFixture();try{
    await configureWaiver(f);await fillWaiver(f);await f.dialog.getByRole('button',{name:'Request independent waiver review',exact:true}).click();await f.dialog.getByText(/Effective state: pending/).waitFor();
    f.state.mode=mode;await f.dialog.getByRole('button',{name:'Refresh waivers',exact:true}).click();
    if(mode==='stale'){await f.dialog.getByText(/Effective state: source changed/).waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Approve waiver',exact:true}).count(),0);}
    else{await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByText(/Raw gate: Recorded coverage gate/).count(),0);}
  }finally{await f.context.close();}
});
test('gate waiver conflict preserves draft, never replays writes and uses explicit refresh',async()=>{
  const f=await waiverFixture();try{
    await configureWaiver(f);await fillWaiver(f);f.state.mode='conflict';await f.dialog.getByRole('button',{name:'Request independent waiver review',exact:true}).click();
    await f.dialog.getByText('Policy or source changed. Refresh before deciding.',{exact:true}).waitFor();assert.equal(await f.dialog.getByLabel('Exact release reference',{exact:true}).inputValue(),'disposable-release');
    assert.equal(f.state.calls.filter(c=>c.path.endsWith('/gate-overrides')&&c.method==='POST').length,1);
  }finally{await f.context.close();}
});
test('gate waiver workspace shows scoped records without mutation controls',async()=>{
  const f=await waiverFixture();try{
    await configureWaiver(f);await fillWaiver(f);await f.dialog.getByRole('button',{name:'Request independent waiver review',exact:true}).click();await f.dialog.getByText(/Effective state: pending/).waitFor();
    await f.page.getByRole('button',{name:'Change waiver workspace',exact:true}).evaluate(e=>e.click());await f.dialog.waitFor({state:'detached'});await f.open();
    await f.dialog.getByText(/Workspace history is read-only/).waitFor();assert.equal(await f.dialog.getByRole('button',{name:/Approve waiver|Revoke waiver|Request independent waiver review/}).count(),0);
  }finally{await f.context.close();}
});
test('gate waiver request and policy history pages retain exact scoped immutable versions',async()=>{
  const f=await waiverFixture();try{
    await configureWaiver(f);await fillWaiver(f);await f.dialog.getByRole('button',{name:'Request independent waiver review',exact:true}).click();await f.dialog.getByText(/Effective state: pending/).waitFor();
    const first=f.state.rows[0];f.state.rows=Array.from({length:51},(_,i)=>({...first,id:`waiver-${51-i}`,release_reference:`release-${51-i}`}));
    await f.dialog.getByRole('button',{name:'Refresh waivers',exact:true}).click();await f.dialog.getByRole('article',{name:'Waiver waiver-51',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('article').count(),50);await f.dialog.getByRole('button',{name:'Next requests page',exact:true}).click();
    await f.dialog.getByRole('article',{name:'Waiver waiver-1',exact:true}).waitFor();assert.equal(await f.dialog.getByRole('article').count(),1);
    const policy=f.state.policy;f.state.policies=Array.from({length:51},(_,i)=>({...policy,id:`policy-${51-i}`,version:51-i}));f.state.policy=f.state.policies[0];
    await f.dialog.getByRole('button',{name:'Policy history',exact:true}).click();await f.dialog.getByRole('heading',{name:'Disposable scoped waiver policy / version 51',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Earlier policy versions',exact:true}).click();await f.dialog.getByRole('heading',{name:'Disposable scoped waiver policy / version 1',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('heading',{name:'Disposable scoped waiver policy / version 51',exact:true}).count(),0);
  }finally{await f.context.close();}
});
test('gate waiver refuses foreign decision journal and ignores a late journal after changing tabs',async()=>{
  const f=await waiverFixture();try{
    await configureWaiver(f);await fillWaiver(f);await f.dialog.getByRole('button',{name:'Request independent waiver review',exact:true}).click();await f.dialog.getByText(/Effective state: pending/).waitFor();
    f.state.mode='foreign-journal';await f.dialog.getByRole('button',{name:'Decision history for waiver-1',exact:true}).click();await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Saved decision journal',exact:true}).count(),0);
    f.state.mode='ready';f.state.holdRead=true;const started=new Promise(resolve=>f.state.started=resolve);await f.dialog.getByRole('button',{name:'Decision history for waiver-1',exact:true}).click();await started;
    await f.dialog.getByRole('button',{name:'Waiver policy',exact:true}).click();f.state.releaseRead();await f.page.waitForTimeout(100);
    await f.dialog.getByRole('heading',{name:'Save an explicit waiver policy',exact:true}).waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Saved decision journal',exact:true}).count(),0);
  }finally{f.state.releaseRead?.();await f.context.close();}
});
test('gate waiver mismatched save response requires refresh without replaying the write',async()=>{
  const f=await waiverFixture();try{
    f.state.mode='wrong-save';await f.dialog.getByRole('button',{name:'Waiver policy',exact:true}).click();await f.dialog.getByLabel('Policy name',{exact:true}).fill('Disposable rejected response');
    await f.dialog.getByLabel('Policy rationale',{exact:true}).fill('Explicitly disable all waiver authority for this project.');await f.dialog.getByRole('button',{name:'Save new waiver policy version',exact:true}).click();await f.dialog.getByRole('alert').waitFor();
    assert.equal(f.state.calls.filter(c=>c.path.endsWith('/gate-override-policies')&&c.method==='POST').length,1);assert.equal(await f.dialog.getByText(/Saved policy: Disposable rejected response/).count(),0);
    f.state.mode='ready';await f.dialog.getByRole('button',{name:'Refresh waivers',exact:true}).click();await f.dialog.getByText(/Saved policy: Disposable rejected response, version 1/).waitFor();
  }finally{await f.context.close();}
});
for(const kind of ['read','write'])for(const change of ['project','workspace','account','subject','persona','environment','authentication'])test(`gate waiver pending ${kind} cannot leak after ${change} change`,async()=>{
  const f=await waiverFixture();try{
    await configureWaiver(f);await fillWaiver(f);const started=new Promise(resolve=>f.state.started=resolve);
    if(kind==='write'){f.state.holdWrite=true;await f.dialog.getByRole('button',{name:'Request independent waiver review',exact:true}).click();}
    else{f.state.holdRead=true;await f.dialog.getByRole('button',{name:'Refresh waivers',exact:true}).click();}
    await started;await f.page.getByRole('button',{name:`Change waiver ${change}`,exact:true}).evaluate(e=>e.click());await f.dialog.waitFor({state:'detached'});
    (kind==='write'?f.state.releaseWrite:f.state.releaseRead)();await f.page.waitForTimeout(100);assert.equal(await f.dialog.count(),0);
  }finally{f.state.releaseRead?.();f.state.releaseWrite?.();await f.context.close();}
});

test('Gantt Chart shows planned dates without inferring a completion percentage', async () => {
  const context = await browser.newContext();
  const page = await context.newPage();
  try {
    await context.route('**/api/**', async route => {
      if (!route.request().url().endsWith('/cards/live')) return route.fulfill({json:{actions:[],assignees:[]}});
      const body = route.request().postDataJSON();
      const cards = body.card_instances.map(row => ({...row,card_instance_id:row.id,
        metric:{value:row.title === 'Gantt Chart' ? '1' : 'N/A',label:'scheduled work items'},
        description:'Explicit planned dates.',details:[],
        tasks:row.title === 'Gantt Chart' ? [{id:'schedule-1',name:'Realistic dated story',start:'2026-11-01',end:'2026-11-10',status:'In Progress',progress:null,dependencies:[],type:'task'}] : [],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}));
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards}});
    });
    await page.goto(`${origin}/?view=development`);
    const chart = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Gantt Chart',{exact:true})});
    await chart.getByText('Bars show planned dates only. Completion percentages and dependencies are unavailable.',{exact:true}).waitFor();
    await chart.getByText('Realistic dated story',{exact:true}).first().waitFor();
    assert.equal(await chart.getByText('50%',{exact:true}).count(),0);
    await chart.locator('g.bar > g:first-child g[tabindex]').hover();
    const tooltip = chart.locator('.gantt-evidence-tooltip');
    await tooltip.getByText('Status: In Progress',{exact:true}).waitFor();
    await tooltip.getByText('Completion percentage unavailable',{exact:true}).waitFor();
    assert.equal(await tooltip.getByText('0%',{exact:true}).count(),0);
  } finally { await context.close(); }
});

test('Milestone Roadmap uses dated source milestones and clears them on project change', async () => {
  const context = await browser.newContext();
  const page = await context.newPage();
  try {
    await context.route('**/api/**', async route => {
      if (!route.request().url().endsWith('/cards/live')) return route.fulfill({json:{actions:[],assignees:[]}});
      const body = route.request().postDataJSON();
      const isB = body.project_id === 'project-b';
      const cards = body.card_instances.map(row => ({...row,card_instance_id:row.id,
        metric:{value:row.title === 'Milestone Roadmap' ? isB ? '0' : '1' : 'N/A',label:'dated milestones'},
        description:'No synchronized schedule data.', details:[], tasks:[],
        milestone_items:row.title === 'Milestone Roadmap' && !isB ? [{id:'epic-1',name:'Target-only epic',planned_date:'2026-12-12',status:'Active'}] : [],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}));
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards}});
    });
    await page.goto(`${origin}/?view=development`);
    const card = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Milestone Roadmap',{exact:true})});
    await card.getByText('Target-only epic',{exact:true}).waitFor();
    await card.getByText('Target: 2026-12-12',{exact:true}).waitFor();
    await card.getByText('Active',{exact:true}).waitFor();
    assert.equal(await card.getByText('50%',{exact:true}).count(),0);
    await page.getByRole('button',{name:'Select Project B',exact:true}).click();
    await card.getByText('No dated milestones in the current selected inventory.',{exact:true}).waitFor();
    assert.equal(await card.getByText('Target-only epic',{exact:true}).count(),0);
  } finally { await context.close(); }
});

async function scheduleFixture() {
  const context = await browser.newContext();
  const page = await context.newPage();
  const state = { mode: 'ready', calls: 0, delay: 0 };
  await context.route('**/api/**', async route => {
    const request = route.request();
    if (!request.url().endsWith('/cards/live')) return route.fulfill({ json: { actions: [], assignees: [] } });
    state.calls++;
    const body = request.postDataJSON();
    if (state.delay) await new Promise(resolve => setTimeout(resolve, state.delay));
    if (state.mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Schedule API unavailable' } });
    const name = body.project_id === 'project-b' ? 'Project B work' : body.workspace_id ? 'Workspace work' : 'Project A work';
    const unavailable = state.mode === 'missing' || state.mode === 'wrong-missing';
    const cards = body.card_instances.map(instance => ({
      id: instance.id, card_instance_id: instance.id, title: instance.title,
      metric: { value: instance.title === 'Delivery Timeline' && !unavailable ? '2' : 'N/A', label: 'scheduled work items' },
      description: unavailable ? 'No selected work items contain explicit planned start and end dates.' : 'Explicit planned dates, not a completion forecast.',
      status_line: 'Schedule window 2026-10-11 to 2026-10-20',
      tasks: unavailable ? [] : [
        { id: 'later', name: `${name} later`, start: '2026-10-13', end: '2026-10-20', progress: 50, dependencies: [], type: 'task' },
        { id: 'first', name: `${name} first`, start: '2026-10-11', end: '2026-10-15', progress: 100, dependencies: [], type: 'task' },
      ],
      provenance: { project_id: ['wrong-scope', 'wrong-missing'].includes(state.mode) && instance.title === 'Delivery Timeline' ? 'other-project' : body.project_id, workspace_id: body.workspace_id,
        source: 'complete_work_item_inventory_with_schedule', formula: 'Explicit planned dates only' },
    }));
    return route.fulfill({ json: { source: 'project_live_data', project_id: body.project_id, workspace_id: body.workspace_id, cards } }).catch(() => {});
  });
  await page.goto(`${origin}/?view=insights`);
  await page.getByRole('article').filter({ has: page.getByRole('button', { name: 'Timeline Analysis', exact: true }) }).getByText('2', { exact: true }).waitFor();
  const open = async () => {
    await page.getByRole('button', { name: 'Timeline Analysis', exact: true }).click();
    return page.getByRole('dialog', { name: 'Timeline Analysis', exact: true });
  };
  return { context, page, state, open };
}

async function reviewFixture(personal = false, total = 2) {
  const context = await browser.newContext();
  context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', calls: 0, titles: [], pageMode:'ready' };
  await context.route('**/api/**', async route => {
    if (route.request().url().endsWith('/github-user-identities')) return route.fulfill({json:{configured:false,connections:[]}});
    const body = route.request().postDataJSON();
    if (route.request().url().endsWith('/cards/review-queue')) {
      if (state.pageMode === 'changed' && body.offset) return route.fulfill({status:409,json:{detail:'The review inventory changed. Refresh the queue to start again.'}});
      const all = Array.from({length:total}, (_,i) => ({label:i===0?'Open PR #17':i===1?'Unsafe link':`Open PR #${i+17}`,
        value:'fixture/repo · Open',url:i===1?'javascript:alert(1)':`https://github.com/fixture/repo/pull/${i+17}`}));
      return route.fulfill({json:{available:true,project_id:body.project_id,workspace_id:body.workspace_id,offset:body.offset,limit:body.limit,total,revision:'a'.repeat(64),items:all.slice(body.offset,body.offset+body.limit)}}).catch(()=>{});
    }
    state.titles = body.card_instances.map(instance => instance.title);
    state.calls++;
    if (state.mode === 'error') return route.fulfill({ status: 503, json: { detail: 'Review API unavailable' } });
    const missing = state.mode === 'missing';
    const name = body.project_id === 'project-b' ? 'Project B request' : body.workspace_id ? 'Workspace request' : 'Project A request';
    const cards = body.card_instances.map(instance => ({ id: instance.id, card_instance_id: instance.id, title: instance.title,
      source: 'project_live_data', metric: { value: missing ? 'N/A' : String(total), label: 'open pull requests' },
      description: missing ? 'Sync the selected code resources.' : 'Current provider review inventory', status_line: 'One complete repository',
      details: missing ? [] : [{ label: `PR #17 - ${name}`, value: 'fixture/repo - Review requested' }],
      review_items: missing ? [] : [{label:'Open PR #17',url:'https://github.com/fixture/repo/pull/17'},{label:'Unsafe link',url:'javascript:alert(1)'}],
      provenance: { source: 'selected_complete_inventory', project_id: body.project_id, workspace_id: body.workspace_id },
    }));
    return route.fulfill({ json: { source: 'project_live_data', project_id: body.project_id, workspace_id: body.workspace_id, cards } });
  });
  await page.goto(`${origin}/?view=reviews${personal ? '&personal=1' : ''}`);
  await page.getByRole('button', { name: 'Review Queue', exact: true }).click();
  const dialog = page.getByRole('dialog', { name: personal ? 'Review Requests' : 'Code Review Queue', exact: true });
  await dialog.getByText('PR #17 - Project A request', { exact: true }).waitFor();
  return { context, page, dialog, state };
}

test('Workspace blocker cards automatically recover after a pending import', async () => {
  const context = await browser.newContext();
  context.setDefaultTimeout(6000);
  const page = await context.newPage();
  const calls = [], state = { pending: true };
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    if (url.pathname === '/api/onboarding/workspaces') return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Eng Manager',projects:[]}]}});
    if (url.pathname === '/api/cards/live') {
      const body = req.postDataJSON(); calls.push({project:body.project_id,workspace:body.workspace_id});
      const pending = state.pending;
      const cards = (body.card_instances||[]).map(row=>({...row,card_instance_id:row.id,
        metric:{value:row.title==='Active Blockers'&&!pending?'1':'N/A',label:'active blockers'},
        description:pending?'The selected work-tracking import is in progress; wait for it to finish.':'Current workspace blocker evidence.',
        status_line:pending?'Import in progress':'Current inventory',
        details:row.title==='Active Blockers'&&!pending?[{label:'Blocked work item',value:'Project A · Jira project · ENG-1 · Blocked story'}]:[],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}));
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,retry_after_seconds:pending?1:null,cards}}).catch(()=>{});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=Eng+Manager&section=insights&project-name=All+Projects`);
    const card = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Active Blockers',{exact:true})});
    await card.getByText(/import is in progress/).first().waitFor();
    state.pending = false;
    await card.getByText('Project A · Jira project · ENG-1 · Blocked story',{exact:true}).waitFor();
    assert.ok(calls.length>=2);
    assert.ok(calls.every(call=>call.project===null&&call.workspace==='catalog-workspace'));
  } finally { await context.close(); }
});

test('Active Blockers board shows scoped evidence and clears it after refresh or project change', async () => {
  const context = await browser.newContext();
  context.setDefaultTimeout(6000);
  const page = await context.newPage();
  const state = { missing: false };
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    if (url.pathname === '/api/onboarding/workspaces') return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Eng Manager',projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if (url.pathname === '/api/cards/live') {
      const body = req.postDataJSON(), missing = state.missing || body.project_id === 'refresh-b';
      const card = row => ({...row,card_instance_id:row.id,metric:{value:missing||row.title!=='Active Blockers'?'N/A':'1',label:'active blockers'},
        description:missing?'Complete selected blocker inventory is unavailable.':'Current selected blocker evidence.',
        status_line:missing?'Unavailable':'Current inventory',details:missing?[]:[{label:'Current blocker count',value:'1'},
          {label:'Blocked work item',value:'Azure project · 4 · Test blocked story'}],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id,calculated_at:'2026-11-14T12:00:00Z'}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(card)}}).catch(()=>{});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=Eng+Manager&section=insights&project-name=FlowLine&refresh-controls=1#/insights/refresh-a`);
    const card = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Active Blockers',{exact:true})});
    await card.getByText('Azure project · 4 · Test blocked story',{exact:true}).waitFor();
    await card.getByRole('button',{name:'Blocker Board'}).click();
    const dialog = page.getByRole('dialog',{name:'Active blocker evidence'});
    await dialog.getByText('Azure project · 4 · Test blocked story',{exact:true}).waitFor();
    assert.match(await dialog.innerText(),/read-only snapshot/);
    state.missing = true;
    await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('Complete selected blocker inventory is unavailable.').waitFor();
    assert.equal(await dialog.getByText(/Test blocked story/).count(),0);
    state.missing = false;
    await dialog.getByRole('button',{name:'Refresh evidence'}).click();
    await dialog.getByText('Azure project · 4 · Test blocked story',{exact:true}).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).evaluate(element=>element.click());
    await dialog.waitFor({state:'detached'});
    await card.getByText('Complete selected blocker inventory is unavailable.').first().waitFor();
    assert.equal(await card.getByText(/Test blocked story/).count(),0);
    await card.getByRole('button',{name:'Blocker Board'}).click();
    await dialog.getByText('Complete selected blocker inventory is unavailable.').waitFor();
    await page.keyboard.press('Escape');
    await dialog.waitFor({state:'detached'});
    assert.equal(await card.getByRole('button',{name:'Blocker Board'}).evaluate(element=>document.activeElement===element),true);
  } finally { await context.close(); }
});

test('Development cards show scoped review and security evidence and clear it on a missing project', async () => {
  const context = await browser.newContext();
  context.setDefaultTimeout(6000);
  const page = await context.newPage();
  await context.route('**/*', async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    if (url.pathname === '/api/onboarding/workspaces') return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Developer',projects:[{id:'refresh-a',slug:'refresh-a',name:'FlowLine',workspace_id:'catalog-workspace'},{id:'refresh-b',slug:'refresh-b',name:'Project B',workspace_id:'catalog-workspace'}]}]}});
    if (url.pathname === '/api/cards/live') {
      const body = req.postDataJSON(), missing = body.project_id === 'refresh-b';
      const card = row => ({...row,card_instance_id:row.id,metric:{value:missing?'N/A':row.title==='Policy Violations'?'9':'1',label:'open pull requests'},description:missing?'Sync the selected code resources.':'Current review inventory',details:missing?[]:row.title==='Code Review Queue'?[{label:'Complete selected repositories/projects',value:'1'},{label:'ADO PR #17 - Test request',value:'Test repository · Open pull request · No Azure DevOps reviewer votes recorded'}]:row.title==='Policy Violations'?[{label:'Critical findings',value:'2'},{label:'High findings',value:'3'},{label:'Medium / low findings',value:'4'},{label:'Code Scanning inventory',value:'N/A · provider unavailable'}]:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id}});
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:[...(body.card_instances||[]).map(card),...(body.card_titles||[]).filter(title=>!(body.card_instances||[]).some(row=>row.title===title)).map(title=>card({title}))]}}).catch(()=>{});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source configured'}});
  });
  try {
    await page.goto(`${origin}/?view=catalog-audit&role=Developer&section=development&project-name=FlowLine&refresh-controls=1#/development/refresh-a`);
    const card = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Code Review Queue',{exact:true})});
    await card.getByText('ADO PR #17 - Test request',{exact:true}).waitFor();
    await card.getByText(/No Azure DevOps reviewer votes recorded/).waitFor();
    const findings = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Policy Violations',{exact:true})});
    await findings.getByText('Critical findings',{exact:true}).waitFor();
    assert.match(await findings.innerText(),/Critical findings\s+2/);
    assert.match(await findings.innerText(),/High findings\s+3/);
    await findings.getByText(/Code Scanning inventory: N\/A/).waitFor();
    await page.getByRole('button',{name:'Refresh fixture project B'}).click();
    await card.getByText('N/A',{exact:true}).first().waitFor();
    await card.getByText('Sync the selected code resources.',{exact:true}).waitFor();
    const branch = page.locator('article.card').filter({has:page.locator('.card-title').getByText('Branch & Version Health',{exact:true})});
    await branch.getByText('Sync the selected code resources.',{exact:true}).waitFor();
    assert.equal(await card.getByText('ADO PR #17 - Test request',{exact:true}).count(),0);
    assert.doesNotMatch(await findings.innerText(),/Critical findings\s+2/);
  } finally { await context.close(); }
});

test('Personal Review Requests uses the personal card, not the project-wide queue', async () => {
  const f = await reviewFixture(true);
  try {
    assert.deepEqual(f.state.titles, ['Review Requests']);
    assert.match(await f.dialog.innerText(), /Review Requests - read-only/);
    assert.match(await f.dialog.innerText(), /PR #17 - Project A request/);
  } finally { await f.context.close(); }
});

test('Review Queue exposes trusted provider links and rejects unsafe links', async () => {
  const f=await reviewFixture();
  try {
    const link=f.dialog.getByRole('link',{name:'Open PR #17',exact:true});
    assert.equal(await link.getAttribute('href'),'https://github.com/fixture/repo/pull/17');
    assert.equal(await link.getAttribute('rel'),'noopener noreferrer');
    assert.equal(await f.dialog.getByRole('link',{name:'Unsafe link',exact:true}).count(),0);
    await f.dialog.getByText('Unsafe link · provider link unavailable',{exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Change review account',exact:true}).click();
    await f.dialog.waitFor({state:'hidden'});
  } finally { await f.context.close(); }
});

test('Review Queue pages the complete inventory and rejects changed pages', async () => {
  const f = await reviewFixture(false, 25);
  try {
    await f.dialog.getByText('Showing 1–20 of 25 open reviews.',{exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Next reviews',exact:true}).click();
    await f.dialog.getByText('Showing 21–25 of 25 open reviews.',{exact:true}).waitFor();
    await f.dialog.getByRole('link',{name:'Open PR #41',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('link',{name:'Open PR #17',exact:true}).count(),0);
    await f.dialog.getByRole('button',{name:'Previous reviews',exact:true}).click();
    await f.dialog.getByText('Showing 1–20 of 25 open reviews.',{exact:true}).waitFor();
    f.state.pageMode = 'changed';
    await f.dialog.getByRole('button',{name:'Next reviews',exact:true}).click();
    await f.dialog.getByRole('alert').getByText(/inventory changed/).waitFor();
    assert.equal(await f.dialog.getByRole('link',{name:'Open PR #41',exact:true}).count(),0);
  } finally { await f.context.close(); }
});

test('Review Queue shows scoped API evidence, never fixture approvals or branch mutations, and restores focus', async () => {
  const f = await reviewFixture();
  try {
    assert.match(await f.dialog.innerText(), /2 open pull requests/);
    assert.doesNotMatch(await f.dialog.innerText(), /LHDI|InsightEdge|Claude|Cursor|#143/);
    assert.equal(await f.dialog.getByRole('button', { name: /^(Approve|Delete|Rebase|Request Changes)/ }).count(), 0);
    await f.page.keyboard.press('Shift+Tab');
    assert.equal(await f.dialog.getByText('Source and limitations', { exact: true }).evaluate(el => document.activeElement === el), true);
    await f.dialog.getByRole('button', { name: 'Approval history', exact: true }).click();
    await f.dialog.getByText(/No approval action is available/).waitFor();
    await f.dialog.getByRole('button', { name: 'Stale branches', exact: true }).click();
    await f.dialog.getByText(/No branch changes can be made/).waitFor();
    await f.page.keyboard.press('Escape');
    await f.dialog.waitFor({ state: 'hidden' });
    assert.equal(await f.page.getByRole('button', { name: 'Review Queue', exact: true }).evaluate(el => document.activeElement === el), true);
  } finally { await f.context.close(); }
});

for (const mode of ['missing', 'error']) test(`Review Queue refresh clears previous request on ${mode}`, async () => {
  const f = await reviewFixture();
  try {
    f.state.mode = mode;
    await f.dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await f.dialog.getByText(mode === 'error' ? /Review API unavailable/ : /Sync the selected/).waitFor();
    assert.equal(await f.dialog.getByText(/Project A request/).count(), 0);
    assert.equal(await f.dialog.getByRole('table').count(), 0);
  } finally { await f.context.close(); }
});

for (const target of ['Select Project B', 'Change persona', 'Select workspace']) test(`Review Queue closes and clears old context on ${target}`, async () => {
  const f = await reviewFixture();
  try {
    await f.page.getByRole('button', { name: target, exact: true }).click();
    await f.dialog.waitFor({ state: 'hidden' });
    await f.page.getByRole('button', { name: 'Review Queue', exact: true }).click();
    await f.dialog.getByText(target === 'Select Project B' ? /Project B request/ : target === 'Select workspace' ? /Workspace request/ : /Project A request/).waitFor();
    if (target !== 'Change persona') assert.equal(await f.dialog.getByText(/Project A request/).count(), 0);
  } finally { await f.context.close(); }
});

test('Timeline Analysis opens real schedule rows instead of preview and restores keyboard focus', async () => {
  const f = await scheduleFixture();
  try {
    const dialog = await f.open();
    const rows = dialog.getByRole('table', { name: 'Synced planned schedule' }).getByRole('row');
    assert.match(await rows.nth(1).innerText(), /Project A work first.*2026-10-11.*2026-10-15/s);
    assert.match(await rows.nth(2).innerText(), /Project A work later.*2026-10-13.*2026-10-20/s);
    assert.equal(await f.page.getByText(/is preview-only/).count(), 0);
    assert.equal(await dialog.getByRole('meter').count(), 0);
    await f.page.keyboard.press('Shift+Tab');
    assert.equal(await dialog.getByText('Source and limitations', { exact: true }).evaluate(el => document.activeElement === el), true);
    await f.page.keyboard.press('Tab');
    assert.equal(await dialog.getByRole('button', { name: 'Close', exact: true }).evaluate(el => document.activeElement === el), true);
    await f.page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(await f.page.getByRole('button', { name: 'Timeline Analysis', exact: true }).evaluate(el => document.activeElement === el), true);
  } finally { await f.context.close(); }
});

for (const mode of ['missing', 'error', 'wrong-scope']) test(`Timeline Analysis refresh hides old dates on ${mode}`, async () => {
  const f = await scheduleFixture();
  try {
    const dialog = await f.open();
    await dialog.getByRole('table').waitFor();
    const calls = f.state.calls;
    f.state.mode = mode;
    await dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await dialog.getByText(mode === 'missing' ? /No selected work items/ : mode === 'error' ? /Schedule API unavailable/ : /No current schedule evidence/).waitFor();
    assert.ok(f.state.calls > calls);
    assert.equal(await dialog.getByRole('table').count(), 0);
    assert.equal(await dialog.getByText(/Project A work/).count(), 0);
  } finally { await f.context.close(); }
});

for (const target of ['Select Project B', 'Change persona', 'Select workspace']) test(`Timeline Analysis closes on ${target} without leaking prior scope`, async () => {
  const f = await scheduleFixture();
  try {
    const dialog = await f.open();
    await dialog.getByRole('table').waitFor();
    await f.page.getByRole('button', { name: target, exact: true }).click();
    await dialog.waitFor({ state: 'hidden' });
    const reopened = await f.open();
    await reopened.getByText(target === 'Select Project B' ? 'Project B work first' : target === 'Select workspace' ? 'Workspace work first' : 'Project A work first', { exact: true }).waitFor();
    if (target !== 'Change persona') assert.equal(await reopened.getByText(/Project A work/).count(), 0);
  } finally { await f.context.close(); }
});

for (const action of ['Flow Analysis', 'Bottleneck Report', 'Velocity Chart', 'Sprint Report', 'Timeline Analysis']) {
  for (const target of ['Change account', 'Change environment']) test(`${action} closes pending evidence on ${target}`, async () => {
    const f = await scheduleFixture();
    try {
      await f.page.getByRole('button', { name: action, exact: true }).click();
      const dialog = f.page.getByRole('dialog');
      await dialog.waitFor({ state: 'attached' });
      f.state.delay = 350;
      await dialog.getByRole('button', { name: 'Refresh evidence' }).click();
      await dialog.getByText(/Loading current/).waitFor();
      await f.page.getByRole('button', { name: target, exact: true }).evaluate(el => el.click());
      await dialog.waitFor({ state: 'detached', timeout: 1500 });
      await f.page.waitForTimeout(450);
      assert.equal(await f.page.getByRole('dialog').count(), 0);
    } finally { await f.context.close(); }
  });
}

test('Timeline Analysis rejects unavailable evidence with foreign provenance', async () => {
  const f = await scheduleFixture();
  try {
    const dialog = await f.open();
    await dialog.getByRole('table').waitFor();
    f.state.mode = 'wrong-missing';
    await dialog.getByRole('button', { name: 'Refresh evidence' }).click();
    await dialog.getByText(/No current schedule evidence/).waitFor({ timeout: 1500 });
    assert.equal(await dialog.getByText('No selected work items contain explicit planned start and end dates.', { exact: true }).count(), 0);
  } finally { await f.context.close(); }
});

async function fixture(provider, { unavailable = false, blocked = false, onboarding = false, fields = [], session = false } = {}) {
  const [id, label, authorization] = provider;
  const context = await browser.newContext();
  context.setDefaultTimeout(8000);
  const page = await context.newPage();
  const errors = [];
  if (process.env.ENGOS_BROWSER_DEBUG) await page.addInitScript(() => {
    const open = window.open;
    window.open = (...args) => { window.fixturePopup = open(...args); return window.fixturePopup; };
    window.fixtureMessages = [];
    window.addEventListener('message', event => window.fixtureMessages.push({ data: event.data, origin: event.origin, sourceMatches: event.source === window.fixturePopup }));
  });
  page.on('pageerror', error => errors.push(error.message));
  const state = { connections: [], starts: [], cancels: [], selections: [], syncs: [], disconnects: [], account: 'Account A' };
  if(session)Object.assign(state,{session:{authenticated:true,development_enabled:true,authorization_revision:'a'.repeat(64),user:{subject:'provider-subject-a',name:'Provider test user',role:'Admin',email_verified:true}},renewals:[],reads:0});
  let attempt;
  const callback = (status, reason = '', overrides = {}) => {
    const params = new URLSearchParams(id === 'github' ? {
      github_app_status: status, github_app_project_id: 'browser-fixture',
      github_app_connection_id: 'connection-fixture', github_app_reason: reason,
      github_app_popup_nonce: attempt.nonce,
    } : {
      integration_oauth_status: status, integration_oauth_provider: id,
      integration_oauth_project_id: 'browser-fixture', integration_oauth_connection_id: 'connection-fixture',
      integration_oauth_reason: reason, integration_oauth_nonce: attempt.nonce,
    });
    for (const [key, value] of Object.entries(overrides)) params.set(key, value);
    return `${origin}/${id === 'github' ? '' : 'integration-oauth-complete.html'}#/dashboard?${params}`;
  };
  const connect = () => {
    state.connections = [{ id: 'connection-fixture', project_id: 'browser-fixture', provider: id,
      account_id: state.account, account_name: state.account, status: 'connected', settings: {},
      resources: [{ id: 'resource-fixture', external_id: 'fixture', name: `${state.account} resource`,
        resource_type: id === 'github' ? 'repository' : id === 'slack' ? 'channel' : id === 'jira' ? 'jira_board' : 'ado_team',
        selected: false, metadata: {}, url: null }], latest_sync: null }];
  };
  const deliver = async (popup, status, reason = '', overrides = {}) => {
    await popup.goto(callback(status, reason, overrides)).catch(error => { if (!popup.isClosed()) throw error; });
  };
  await context.route('**/*', async route => {
    const req = route.request(); const url = new URL(req.url());
    const json = (body, status = 200) => route.fulfill({ status, json: body });
    if (url.origin === new URL(authorization).origin) {
      // All provider traffic is intercepted: no real account, credentials or grant.
      return route.fulfill({ contentType: 'text/html', body: '<h1>Disposable provider consent</h1><button id="approve">Approve</button><button id="deny">Deny</button>' });
    }
    if (url.origin !== origin) return route.abort();
    if (!url.pathname.startsWith('/api/')) return route.continue();
    const path = url.pathname.slice(4), method = req.method();
    if(session){
      if(path==='/auth/session')return json(state.session);
      if(path==='/auth/login'){state.renewals.push(url);return route.fulfill({contentType:'text/html',body:'<h1>Disposable EngOS sign-in</h1>'});}
      if(path==='/auth/complete')return route.fulfill({contentType:'text/html',body:await readFile(resolve('test-results/integration-browser-app/session-complete.html'),'utf8')});
      if(!state.session.authenticated)return json({detail:'Sign in required'},401);
      if(path==='/projects/browser-fixture/integrations')state.reads++;
    }
    if (path === '/model-route' && method === 'GET') return json({ provider: 'Test provider', model: 'test-model', configured: true });
    if (path === '/integration-catalog') return json({ providers: [{ id, label, category: 'test',
      auth_type: id === 'github' ? 'github_app' : 'oauth_authorization_code', auth_method: id === 'github' ? 'github_app' : 'oauth',
      connect_available: !unavailable, status: unavailable ? 'unavailable' : state.connections.length ? 'connected' : 'ready_to_connect',
      availability_reason: unavailable ? 'EngOS operator configuration is missing.' : null, fields, note: '', access_mode: 'read_only' }] });
    if (path.endsWith('/github-app/install') || path.endsWith('/oauth/start')) {
      const body = req.postDataJSON(); state.starts.push(body);
      const query = new URLSearchParams(body.return_hash.split('?')[1]);
      attempt = { nonce: query.get(id === 'github' ? 'github_app_popup_nonce' : 'integration_oauth_nonce'), state: `fixture-state-${state.starts.length}` };
      return json({ authorization_url: `${authorization}?state=${attempt.state}` });
    }
    if (path.endsWith('/cancel')) { state.cancels.push(req.postDataJSON()); return json({ status: 'cancelled' }); }
    if (path === '/projects/browser-fixture/integrations') {
      const connections=structuredClone(state.connections),status=state.readStatus||200;
      if(state.holdConfirmation){state.onConfirmation?.();await new Promise(resolve=>{state.releaseConfirmation=resolve;});}
      return status===200?json({connections}):json({detail:'Saved connection temporarily unavailable'},status);
    }
    if (path.endsWith('/resources') && method === 'PATCH') {
      const selection = req.postDataJSON(); state.selections.push(selection);
      state.connections[0].resources[0].selected = selection.resource_ids.includes('resource-fixture');
      return json({ connection: state.connections[0] });
    }
    if (path.endsWith('/sync')) {
      state.syncs.push(path);
      const syncStatus = state.syncStatus || 'completed';
      state.connections[0].latest_sync = { id: 'sync-fixture', status: syncStatus, records_saved: 1, records_seen: 1, error_code: null };
      return json({ run: { id: 'sync-fixture', status: syncStatus } });
    }
    if (path.endsWith('/assignee-identities/mapping-fixture') && method === 'DELETE') {
      state.removedIdentity = true;
      state.identityData = null;
      return json({ status: 'unmapped' });
    }
    if (path.endsWith('/assignee-identities')) {
      state.identityReads = (state.identityReads || 0) + 1;
      if (['queued', 'running'].includes(state.connections[0]?.latest_sync?.status)) return json({ status: 'unavailable', reason: 'The latest selected work-tracking sync did not complete; current work-item metrics are unavailable until a successful sync.', test_case_status: 'ready', identities: [], members: [], unmappable_assignment_count: 0 });
      return json(state.identityData || { status: 'ready', test_case_status: 'ready', identities: [], members: [], unmappable_assignment_count: 0 });
    }
    if (path === '/integrations/connection-fixture' && method === 'DELETE') {
      state.disconnects.push(path); state.connections = []; return json({ status: 'disconnected', provider_revocation: 'revoked' });
    }
    errors.push(`Unexpected API call: ${method} ${path}`); return json({ detail: 'Unexpected fixture API' }, 500);
  });
  if (blocked) await page.addInitScript(() => { window.open = () => null; });
  await page.goto(`${origin}/${session?`?view=auth&provider=${id}`:onboarding ? `?provider=${id}` : ''}#/dashboard`);
  const dialog = page.getByRole('dialog');
  if(session)await page.getByRole('button',{name:'Open session integration',exact:true}).click();
  else if (!onboarding && !unavailable) await page.getByRole('button', { name: `Connect ${label}`, exact: true }).click();
  const start = () => dialog.getByRole('button', { name: id === 'github' ? 'Open GitHub approval' : `Continue to ${label}`, exact: true }).click();
  const open = async () => {
    const popupPromise = context.waitForEvent('page'); await start(); const popup = await popupPromise;
    await popup.waitForURL(`${new URL(authorization).origin}/**`); return popup;
  };
  const approve = async popup => {
    await popup.getByRole('button', { name: 'Approve', exact: true }).click(); connect();
    await deliver(popup, 'connected');
    await page.waitForFunction(() => !Array.from(document.querySelectorAll('button')).some(b => b.textContent?.includes('Waiting for')));
  };
  const close = async () => {
    if (process.env.ENGOS_BROWSER_DEBUG) console.log(JSON.stringify({ body: await page.locator('body').innerText(), pages: context.pages().map(p => p.url()), state,
      debug: await page.evaluate(() => { let href; try { href = window.fixturePopup?.location.href; } catch(e) { href = e.message; } return { href, messages: window.fixtureMessages }; }) }));
    try { assert.deepEqual(errors, []); } finally { await context.close(); }
  };
  return { context, page, dialog, state, start, open, approve, callback, deliver, connect, close };
}

for (const finalStatus of ['completed', 'failed']) test(`Azure assignee dialog follows queued sync through ${finalStatus}`, async () => {
  const f = await fixture(providers.find(provider => provider[0] === 'azure_devops'));
  try {
    const popup = await f.open();
    await f.approve(popup);
    await f.dialog.getByRole('checkbox').first().check();
    f.state.syncStatus = 'queued';
    await f.dialog.getByRole('button', { name: 'Save selection (1)', exact: true }).click();
    await f.dialog.getByRole('status').filter({ hasText: /Syncing selected resources/ }).waitFor({ timeout: 2500 });
    assert.equal(await f.dialog.getByText(/sync did not complete/).count(), 0);
    assert.equal(f.state.identityReads || 0, 0);
    f.state.connections[0].latest_sync.status = 'running';
    await f.page.waitForTimeout(1200);
    assert.equal(await f.dialog.getByRole('status').filter({ hasText: /Syncing selected resources/ }).count(), 1);
    assert.equal(f.state.identityReads || 0, 0);
    f.state.connections[0].latest_sync = { ...f.state.connections[0].latest_sync, id: 'older-sync', status: 'completed' };
    await f.page.waitForTimeout(1200);
    assert.equal(await f.dialog.getByRole('status').filter({ hasText: /Syncing selected resources/ }).count(), 1);
    assert.equal(f.state.identityReads || 0, 0);
    f.state.connections[0].latest_sync.id = 'sync-fixture';
    f.state.connections[0].latest_sync.status = finalStatus;
    if (finalStatus === 'completed') {
      await f.dialog.getByText(/No assignees need mapping/).waitFor({ timeout: 4000 });
      assert.equal(f.state.identityReads, 1);
    } else {
      await f.dialog.getByRole('alert').filter({ hasText: /sync failed/i }).waitFor({ timeout: 4000 });
      assert.equal(f.state.identityReads || 0, 0);
    }
  } finally { await f.close(); }
});

test('Azure assignee dialog can retry when sync status cannot be read', async () => {
  const f = await fixture(providers.find(provider => provider[0] === 'azure_devops'));
  try {
    const popup = await f.open();
    await f.approve(popup);
    await f.dialog.getByRole('checkbox').first().check();
    f.state.syncStatus = 'queued';
    await f.dialog.getByRole('button', { name: 'Save selection (1)', exact: true }).click();
    await f.dialog.getByRole('status').filter({ hasText: /Syncing selected resources/ }).waitFor();
    f.state.readStatus = 503;
    await f.dialog.getByRole('alert').filter({ hasText: /Could not confirm/ }).waitFor({ timeout: 6000 });
    assert.equal(f.state.identityReads || 0, 0);
    f.state.readStatus = 200;
    f.state.connections[0].latest_sync.status = 'completed';
    await f.dialog.getByRole('button', { name: 'Check sync status' }).click();
    await f.dialog.getByText(/No assignees need mapping/).waitFor({ timeout: 4000 });
    assert.equal(f.state.identityReads, 1);
  } finally { await f.close(); }
});

test('Azure assignee dialog exposes and removes a conflicting email mapping', async () => {
  const f = await fixture(providers.find(provider => provider[0] === 'azure_devops'));
  try {
    const popup = await f.open();
    await f.approve(popup);
    await f.dialog.getByRole('checkbox').first().check();
    f.state.identityData = { status: 'ready', test_case_status: 'ready', unmappable_assignment_count: 1,
      members: [{ id: 'member-a', display_name: 'Member A', role: 'Developer' }],
      identities: [{ source_record_id: 'item-a', identity_index: 0, display_name: 'Provider assignee', record_count: 1,
        record_types: ['Work item'], mapping_id: 'mapping-fixture', mapped_user_id: 'member-a',
        mapped_user_name: 'Member A', automatic_email_match: true }] };
    await f.dialog.getByRole('button', { name: 'Save selection (1)', exact: true }).click();
    await f.dialog.getByText(/resolve any duplicate member emails/).waitFor();
    await f.dialog.getByText(/missing or ambiguous identity information/).waitFor();
    assert.equal(await f.dialog.getByRole('combobox', { name: 'EngOS workspace member for Provider assignee' }).isDisabled(), true);
    assert.equal(await f.dialog.getByRole('button', { name: 'Save mapping' }).isDisabled(), true);
    await f.dialog.getByRole('button', { name: 'Remove mapping' }).click();
    await f.dialog.getByText(/No assignees need mapping/).waitFor();
    assert.equal(f.state.removedIdentity, true);
  } finally { await f.close(); }
});

for(const provider of providers.filter(row=>['github','slack','jira','azure_devops'].includes(row[0])))test(`Provider session recovery ${provider[1]} retains completed approval across expiry without another start or write`,async()=>{
  const f=await fixture(provider,{session:true});try{
    const popup=await f.open(),verified=await expireSession(f);
    f.connect();await f.deliver(popup,'connected');
    if(!popup.isClosed())await popup.waitForEvent('close');
    // Keep the session expired past the connector's five 800ms confirmation reads.
    await f.page.waitForTimeout(4200);
    const renewal=await renewalPopup(f);f.state.session=verified;await renewal.complete();
    if(provider[0]==='github')await f.page.getByLabel('Session connected integration').filter({hasText:'connection-fixture'}).waitFor();
    else await f.dialog.getByText(/Verified account:.*Account A/).waitFor();
    assert.equal(f.state.starts.length,1);assert.equal(f.state.cancels.length,0);
    assert.equal(f.state.selections.length,0);assert.equal(f.state.syncs.length,0);
  }finally{await f.close();}
});

for(const provider of providers.filter(row=>['github','slack','jira','azure_devops'].includes(row[0])))for(const scenario of ['late confirmation','different account','unavailable confirmation'])test(`Provider session recovery ${provider[1]} handles ${scenario} without foreign data or replayed writes`,async()=>{
  const f=await fixture(provider,{session:true});try{
    const popup=await f.open();let verified;
    if(scenario==='late confirmation'){
      const started=new Promise(resolve=>{f.state.onConfirmation=resolve;});f.state.holdConfirmation=true;
      f.connect();await f.deliver(popup,'connected');await started;verified=await expireSession(f);
    }else{
      verified=await expireSession(f);f.connect();await f.deliver(popup,'connected');
      if(!popup.isClosed())await popup.waitForEvent('close');
    }
    const renewal=await renewalPopup(f);
    f.state.session=scenario==='different account'?{...verified,user:{...verified.user,subject:'provider-subject-b'}}:verified;
    if(scenario==='unavailable confirmation')f.state.readStatus=503;
    await renewal.complete();await f.page.getByLabel('Signed-in identity').waitFor();
    if(scenario==='late confirmation'){f.state.holdConfirmation=false;f.state.releaseConfirmation();}
    if(scenario==='different account'){
      assert.equal(await f.page.getByLabel('Session connected integration').innerText(),'');assert.equal(await f.dialog.count(),0);
      assert.match(await f.page.getByLabel('Signed-in identity').innerText(),/provider-subject-b/);
    }else if(scenario==='unavailable confirmation'){
      await f.dialog.getByRole('alert').filter({hasText:/could not confirm/}).waitFor();
      assert.equal(await f.dialog.getByText(/Verified account:/).count(),0);
    }else if(provider[0]==='github')await f.page.getByLabel('Session connected integration').filter({hasText:'connection-fixture'}).waitFor();
    else await f.dialog.getByText(/Verified account:.*Account A/).waitFor();
    assert.equal(f.state.starts.length,1);assert.equal(f.state.selections.length,0);assert.equal(f.state.syncs.length,0);
  }finally{f.state.releaseConfirmation?.();await f.close();}
});

for (const override of [false, true]) test(`Azure DevOps directory routing: ${override ? 'optional advanced override' : 'organization URL alone'}`, async () => {
  const f = await fixture(providers.find(provider => provider[0] === 'azure_devops'), { fields: [
    { key: 'organization_url', label: 'Organization URL', required: true },
    { key: 'tenant_id', label: 'Directory (tenant) ID', required: false },
  ] });
  try {
    await f.dialog.getByLabel('Organization URL').fill('https://dev.azure.com/example');
    const directory = f.dialog.getByLabel('Directory (tenant) ID');
    assert.equal(await directory.isVisible(), false);
    if (override) {
      await f.dialog.getByText('Advanced directory override', { exact: true }).click();
      await directory.fill('30772cba-acfb-469a-bfd0-655310cec7fb');
    }
    const popup = await f.open();
    assert.equal(f.state.starts[0].context.organization_url, 'https://dev.azure.com/example');
    assert.equal(f.state.starts[0].context.tenant_id || '', override ? '30772cba-acfb-469a-bfd0-655310cec7fb' : '');
    await f.approve(popup);
    await f.dialog.getByText(/Verified account:/).waitFor();
    if (!popup.isClosed()) await popup.waitForEvent('close');
    assert.equal(popup.isClosed(), true);
  } finally { await f.close(); }
});

for (const provider of providers) {
  const [id, label] = provider;
  test(`${label}: blocked popup starts no authorization`, async () => {
    const f = await fixture(provider, { blocked: true });
    try { await f.start(); await f.dialog.getByRole('alert').filter({ hasText: 'blocked' }).waitFor(); assert.equal(f.state.starts.length, 0); }
    finally { await f.close(); }
  });
  test(`${label}: missing configuration has no Connect or secret form`, async () => {
    const f = await fixture(provider, { unavailable: true });
    try { await f.page.getByText('Unavailable - no customer credentials accepted').waitFor(); assert.equal(await f.page.getByRole('button', { name: `Connect ${label}`, exact: true }).count(), 0); assert.equal(await f.page.locator('input').count(), 0); }
    finally { await f.close(); }
  });
  test(`${label}: denial returns an actionable error`, async () => {
    const f = await fixture(provider, { onboarding: true });
    try { const popup = await f.open(); await popup.getByRole('button', { name: 'Deny', exact: true }).click(); await f.deliver(popup, 'cancelled'); await f.dialog.getByRole('alert').filter({ hasText: /cancel/i }).waitFor(); assert.equal(f.state.connections.length, 0); }
    finally { await f.close(); }
  });
  test(`${label}: closing provider cancels the attempt`, async () => {
    const f = await fixture(provider);
    try { const popup = await f.open(); await popup.close(); await f.dialog.getByRole('alert').filter({ hasText: /closed/i }).waitFor(); assert.equal(f.state.cancels.length, 1); assert.equal(f.state.connections.length, 0); }
    finally { await f.close(); }
  });
  test(`${label}: invalid state does not connect`, async () => {
    const f = await fixture(provider);
    try { const popup = await f.open(); await f.deliver(popup, 'error', 'invalid_state'); await f.dialog.getByRole('alert').filter({ hasText: /match/i }).waitFor(); assert.equal(f.state.connections.length, 0); }
    finally { await f.close(); }
  });
  test(`${label}: wrong callback nonce is ignored, then the real callback succeeds`, async () => {
    const f = await fixture(provider);
    try {
      const popup = await f.open();
      const key = id === 'github' ? 'github_app_popup_nonce' : 'integration_oauth_nonce';
      // A same-origin callback URL with another attempt's nonce must not finish this dialog.
      await f.deliver(popup, 'connected', '', { [key]: 'different-attempt-nonce' });
      await popup.waitForTimeout(900);
      assert.equal(await f.dialog.getByText(/Verified account:/).count(), 0);
      assert.equal(f.state.connections.length, 0);
      await popup.goto(provider[2]);
      await f.approve(popup);
      if (id === 'github') await f.dialog.waitFor({ state: 'hidden' });
      else await f.dialog.getByText(/Verified account:/).waitFor();
      assert.equal(f.state.connections.length, 1);
    } finally { await f.close(); }
  });
  test(`${label}: cancel in EngOS closes popup and consumes state`, async () => {
    const f = await fixture(provider);
    try {
      const popup = await f.open();
      await f.dialog.getByRole('button', { name: id === 'github' ? 'Cancel' : 'Cancel sign-in', exact: true }).click();
      await f.page.waitForFunction(() => !Array.from(document.querySelectorAll('button')).some(b => b.textContent?.includes('Waiting for')));
      if (!popup.isClosed()) await popup.waitForEvent('close');
      assert.equal(popup.isClosed(), true);
      assert.equal(f.state.cancels.length, 1);
      assert.equal(f.state.connections.length, 0);
    } finally { await f.close(); }
  });
  test(`${label}: approve, review, select, disconnect and switch account`, async () => {
    const f = await fixture(provider);
    try {
      let popup = await f.open(); await f.approve(popup);
      if (id === 'github') await f.page.getByRole('button', { name: 'Manage resources', exact: true }).click();
      await f.dialog.getByText('Account A resource', { exact: true }).waitFor();
      assert.equal(await f.dialog.getByRole('checkbox').first().isChecked(), false);
      assert.equal(f.state.syncs.length, 0);
      await f.dialog.getByRole('checkbox').first().check();
      await f.dialog.getByRole('button', { name: 'Save selection (1)', exact: true }).click();
      if (['jira', 'azure_devops'].includes(id)) await f.dialog.getByRole('button', { name: 'Done', exact: true }).click();
      await f.dialog.waitFor({ state: 'hidden' });
      assert.deepEqual(f.state.selections[0].resource_ids, ['resource-fixture']); assert.equal(f.state.syncs.length, 1);
      if (!popup.isClosed()) await popup.waitForEvent('close');
      assert.equal(popup.isClosed(), true);
      await f.page.getByRole('button', { name: 'Disconnect', exact: true }).click();
      await f.page.getByRole('button', { name: 'Confirm disconnect', exact: true }).click();
      await f.page.getByRole('button', { name: `Connect ${label}`, exact: true }).waitFor();
      assert.equal(f.state.connections.length, 0); assert.equal(f.state.disconnects.length, 1);
      f.state.account = 'Account B';
      await f.page.getByRole('button', { name: `Connect ${label}`, exact: true }).click();
      popup = await f.open(); await f.approve(popup);
      assert.equal(f.state.starts.length, 2);
      if (id === 'github') await f.page.getByRole('button', { name: 'Manage resources', exact: true }).click();
      await f.dialog.getByText('Account B resource', { exact: true }).waitFor();
      assert.equal(await f.dialog.getByText('Account A resource', { exact: true }).count(), 0);
      assert.equal(await f.dialog.getByRole('checkbox').first().isChecked(), false);
      assert.equal(f.state.syncs.length, 1);
    } finally { await f.close(); }
  });
}

async function handoffFixture(entry='native',mode='ready') {
  const context=await browser.newContext();context.setDefaultTimeout(5000);const page=await context.newPage();
  const state={mode,rows:[],events:[],calls:[],delayRead:0,holdWrite:false,releaseWrite:null,writeStarted:null};
  const stamp='2026-10-25T12:00:00Z';
  const candidate={source_record_id:'work-1',external_id:'E2E-1',title:'Disposable mapped provider item',provider:'jira',resource_name:'Fixture Jira project',status:'Ready',source_updated_at:stamp,fingerprint:'a'.repeat(64)};
  const actions=(row,reviewer)=>['accepted','returned','cancelled'].includes(row.status)?[]:reviewer?(row.status==='pending'?(state.mode==='stale'?['return']:['accept','return']):[]):row.status==='paused'?(state.mode==='stale'?['cancel']:['cancel','resume']):['cancel','pause'];
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url()),body=req.method()==='POST'?req.postDataJSON():null;
    const reviewer=req.headers()['x-dev-user']==='handoff-reviewer';state.calls.push({method:req.method(),path:url.pathname,body});
    const current=state.mode;
    if(req.method()==='GET'&&state.delayRead)await new Promise(resolve=>setTimeout(resolve,state.delayRead));
    const root={project_id:current==='foreign'?'foreign-project':url.pathname.includes('/workspaces/')?null:url.pathname.includes('/project-b/')?'project-b':'browser-fixture',workspace_id:current==='foreign-workspace'?'other-workspace':'workspace-fixture'};
    if(url.pathname.endsWith('/cards/live')) {
      const instances=body.card_instances||body.card_titles.map(title=>({id:title,title}));
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id||'workspace-fixture',cards:instances.map(row=>({...row,metric:{value:String(state.rows.filter(r=>['pending','paused'].includes(r.status)).length),label:'unresolved QA handoff requests'},description:'Saved request states only',details:[],provenance:{project_id:body.project_id,workspace_id:body.workspace_id||'workspace-fixture'}}))}}).catch(()=>{});
    }
    if(url.pathname.endsWith('/handoff-candidates')) {
      const rows=current==='pages'&&!url.searchParams.has('after')?Array.from({length:50},(_,i)=>({...candidate,source_record_id:`page-${i}`})):[candidate];
      return route.fulfill({json:{...root,reason:current==='unavailable'?'Map provider states and complete a fresh sync.':null,covered_resources:current==='unavailable'?0:1,total:current==='unavailable'?0:current==='pages'?51:1,candidates:current==='unavailable'?[]:rows,next_cursor:current==='pages'&&!url.searchParams.has('after')?'page-49':null}}).catch(()=>{});
    }
    if(url.pathname.endsWith('/history')) {
      const events=state.events.toReversed().filter(row=>!url.searchParams.has('before_version')||row.version<Number(url.searchParams.get('before_version')));
      return route.fulfill({json:{...root,review_id:current==='foreign-history'?'wrong-review':url.pathname.match(/handoff-reviews\/([^/]+)\/history/)[1],events:events.slice(0,50),next_before_version:events.length>50?events[49].version:null}}).catch(()=>{});
    }
    if(req.method()==='POST'&&/handoff-reviews/.test(url.pathname)) {
      if(state.writeStarted)state.writeStarted();
      if(state.holdWrite)await new Promise(resolve=>{state.releaseWrite=resolve;});
      if(current==='conflict')return route.fulfill({status:409,json:{detail:'This review changed. Refresh before changing its status.'}}).catch(()=>{});
      let row;
      if(url.pathname.endsWith('/transitions')) {
        row=state.rows.find(row=>url.pathname.includes(row.id));
        if(!row||body.version!==row.version)return route.fulfill({status:409,json:{detail:'Version changed'}}).catch(()=>{});
        row.status={pause:'paused',resume:'pending',accept:'accepted',return:'returned',cancel:'cancelled'}[body.action];row.version++;
      } else {
        row={id:'review-1',project_id:'browser-fixture',workspace_id:'workspace-fixture',project_name:'Browser fixture',requested_by:'requester',requester_name:'Fixture requester',reviewer_id:'qa',reviewer_name:'Independent QA',reviewer_available:true,source_current:true,snapshot:Object.fromEntries(Object.entries(candidate).filter(([key])=>key!=='fingerprint')),note:body.note,status:'pending',version:1,created_at:stamp,updated_at:stamp};state.rows.push(row);
      }
      state.events.push({version:row.version,action:body.action||'created',note:body.note,actor_name:reviewer?'Independent QA':'Fixture requester',created_at:stamp});
      return route.fulfill({status:url.pathname.endsWith('/transitions')?200:201,json:{...row,
        ...(current==='wrong-save-source'?{snapshot:{...row.snapshot,source_record_id:'other-source'}}:{}),
        ...(current==='wrong-save-version'?{version:99}:{}),actions:actions(row,reviewer)}}).catch(()=>{});
    }
    if(url.pathname.endsWith('/handoff-reviews')) {
      if(current==='error')return route.fulfill({status:503,json:{detail:'Handoff inventory unavailable'}}).catch(()=>{});
      const summary=Object.fromEntries(['pending','paused','accepted','returned','cancelled'].map(status=>[status,state.rows.filter(row=>row.status===status).length]));
      const readOnly=root.project_id===null;
      const rows=state.rows.slice(url.searchParams.has('after')?50:0,url.searchParams.has('after')?100:50);
      return route.fulfill({json:{...root,read_only:readOnly,can_request:!readOnly&&current!=='readonly',total:current==='invalid'?-1:state.rows.length,summary,next_cursor:state.rows.length>50&&!url.searchParams.has('after')?state.rows[49].id:null,
        reviewers:readOnly?[]:[{id:reviewer?'requester':'qa',name:reviewer?'Fixture requester':'Independent QA',role:'QA Engineer'}],candidate_status:{reason:current==='unavailable'?'Map provider states and complete a fresh sync.':null,total:current==='unavailable'?0:1,covered_resources:current==='unavailable'?0:1},
        requests:rows.map(row=>({...row,source_current:readOnly?null:current!=='stale',actions:readOnly||current==='readonly'?[]:actions(row,reviewer)}))}}).catch(()=>{});
    }
    return route.fulfill({json:{actions:[],assignees:[],runs:[],policies:[],members:[]}}).catch(()=>{});
  });
  await page.goto(`${origin}/?view=handoff&entry=${entry}`);
  const open=()=>page.getByRole('button',{name:['native','generic','release'].includes(entry)?'QA handoff reviews':'Open legacy handoff',exact:true}).click();
  await open();const dialog=page.getByRole('dialog',{name:entry==='branches'?'Governance branch evidence':entry==='audit'?'Gate Override Log':'QA handoff reviews',exact:true});
  await dialog.waitFor();return {context,page,state,dialog,open};
}
async function requestHandoff(f) {
  await f.dialog.getByLabel('Current mapped work item',{exact:true}).selectOption('work-1');
  await f.dialog.getByLabel('Assigned independent reviewer',{exact:true}).selectOption('qa');
  await f.dialog.getByLabel('Handoff request note',{exact:true}).fill('Disposable request note; no gate approval.');
  await f.dialog.getByRole('button',{name:'Request review',exact:true}).click();
  await f.dialog.getByRole('button',{name:'Review history E2E-1',exact:true}).waitFor();
}
async function changeHandoff(f,action) {
  await f.dialog.getByRole('button',{name:`${action} review E2E-1`,exact:true}).click();
  await f.dialog.getByLabel('Transition note',{exact:true}).fill(`Disposable ${action} note`);
  await f.dialog.getByRole('button',{name:`Record ${action}`,exact:true}).click();
  await f.dialog.getByRole('button',{name:'Review history E2E-1',exact:true}).waitFor();
}
for(const entry of ['native','generic','legacy','direct'])test(`QA handoff ${entry} entry uses scoped live records instead of sample gates`,async()=>{
  const f=await handoffFixture(entry);try{
    await f.dialog.getByRole('heading',{name:'Request QA handoff review',exact:true}).waitFor();
    assert.match(await f.dialog.innerText(),/0 recorded requests/);assert.match(await f.dialog.innerText(),/Acceptance acknowledges receipt/);
    assert.doesNotMatch(await f.dialog.innerText(),/ENG-4419|FlowLine|100%|5 \/ 5|broadcasting|confidence 94/);
    await f.page.keyboard.press('Escape');await f.dialog.waitFor({state:'detached'});
    assert.equal(await f.page.getByRole('button',{name:['native','generic'].includes(entry)?'QA handoff reviews':'Open legacy handoff',exact:true}).evaluate(el=>document.activeElement===el),true);
  }finally{await f.context.close();}
});
test('QA handoff persists a request, pause/resume, independent receipt and recorded history across reopening',async()=>{
  const f=await handoffFixture();try{
    await requestHandoff(f);await changeHandoff(f,'pause');await f.dialog.getByText(/paused \/ version 2/).waitFor();
    await changeHandoff(f,'resume');await f.dialog.getByText(/pending \/ version 3/).waitFor();
    await f.page.getByRole('button',{name:'Become handoff reviewer',exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});
    await f.open();await changeHandoff(f,'accept');await f.dialog.getByText(/accepted \/ version 4/).waitFor();
    await f.dialog.getByRole('button',{name:'Review history E2E-1',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'Version 4 / accept',exact:true}).waitFor();
    assert.match(await f.dialog.innerText(),/Disposable resume note/);assert.equal(f.state.events.length,4);
    await f.dialog.getByRole('button',{name:'Close QA handoff reviews',exact:true}).click();await f.page.reload();await f.open();
    await f.dialog.getByText(/accepted \/ version 4/).waitFor();
    const posts=f.state.calls.filter(call=>call.method==='POST'&&!call.path.endsWith('/cards/live'));
    assert.equal(posts.length,4);assert.ok(posts.every(call=>call.path.startsWith('/api/projects/browser-fixture/handoff-reviews')));
    assert.deepEqual(posts.slice(1).map(call=>call.body.version),[1,2,3]);
  }finally{await f.context.close();}
});
for(const mode of ['error','foreign','foreign-workspace','invalid','unavailable','readonly'])test(`QA handoff handles ${mode} without invented readiness or editable sample requests`,async()=>{
  const f=await handoffFixture('native',mode);try{
    if(['error','foreign','foreign-workspace','invalid'].includes(mode)){
      await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Request review',exact:true}).count(),0);
    }else if(mode==='unavailable'){
      await f.dialog.getByText('Map provider states and complete a fresh sync.',{exact:true}).waitFor();
      assert.equal(await f.dialog.getByRole('button',{name:'Request review',exact:true}).isEnabled(),false);
    }else{await f.dialog.getByText(/actual workspace role can read/).waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Request review',exact:true}).count(),0);}
    assert.equal(f.state.calls.filter(call=>call.method==='POST'&&!call.path.endsWith('/cards/live')).length,0);
  }finally{await f.context.close();}
});
test('QA handoff rejects conflicting writes and shows stale source without receipt controls',async()=>{
  const f=await handoffFixture();try{
    await requestHandoff(f);f.state.mode='stale';await f.dialog.getByRole('button',{name:'Refresh handoff queue',exact:true}).click();
    await f.dialog.getByText(/Source changed, disconnected/).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'accept review E2E-1',exact:true}).count(),0);
    f.state.mode='conflict';await changeHandoff(f,'cancel');await f.dialog.getByRole('alert').filter({hasText:/review changed/}).waitFor();
    assert.equal(f.state.rows[0].status,'pending');
    f.state.mode='foreign-history';await f.dialog.getByRole('button',{name:'Review history E2E-1',exact:true}).click();
    await f.dialog.getByRole('alert').filter({hasText:/history did not match/}).waitFor();
    assert.equal(await f.dialog.getByRole('heading',{name:'Recorded review history',exact:true}).count(),0);
  }finally{await f.context.close();}
});
for(const target of ['Select handoff project B','Select handoff workspace','Become handoff reviewer','Change handoff subject','Change handoff authentication','Change handoff persona','Change handoff environment','Handoff sign out'])for(const pending of ['read','write'])test(`QA handoff discards late ${pending} UI after ${target}`,async()=>{
  const f=await handoffFixture();try{
    await f.dialog.getByRole('heading',{name:'Request QA handoff review',exact:true}).waitFor();
    if(pending==='read'){
      f.state.delayRead=300;await f.dialog.getByRole('button',{name:'Refresh handoff queue',exact:true}).click();
      await f.dialog.getByText('Loading handoff evidence...',{exact:true}).waitFor();
    }else{
      await f.dialog.getByLabel('Current mapped work item',{exact:true}).selectOption('work-1');
      await f.dialog.getByLabel('Assigned independent reviewer',{exact:true}).selectOption('qa');
      await f.dialog.getByLabel('Handoff request note',{exact:true}).fill('Pending scoped request');
      f.state.holdWrite=true;const started=new Promise(resolve=>{f.state.writeStarted=resolve;});
      await f.dialog.getByRole('button',{name:'Request review',exact:true}).click();await started;
    }
    await f.page.getByRole('button',{name:target,exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});
    f.state.releaseWrite?.();await f.page.waitForTimeout(400);assert.equal(await f.dialog.count(),0);
    assert.ok(f.state.calls.filter(call=>call.method==='POST'&&!call.path.endsWith('/cards/live')).every(call=>call.path==='/api/projects/browser-fixture/handoff-reviews'));
  }finally{f.state.releaseWrite?.();await f.context.close();}
});

for(const mode of ['wrong-save-source','wrong-save-version'])test(`QA handoff validates ${mode} and requires refresh to verify an uncertain outcome`,async()=>{
  const f=await handoffFixture();try{
    await f.dialog.getByLabel('Current mapped work item',{exact:true}).selectOption('work-1');
    await f.dialog.getByLabel('Assigned independent reviewer',{exact:true}).selectOption('qa');
    await f.dialog.getByLabel('Handoff request note',{exact:true}).fill('Disposable uncertain response');f.state.mode=mode;
    await f.dialog.getByRole('button',{name:'Request review',exact:true}).click();
    await f.dialog.getByRole('alert').filter({hasText:/saved response did not match/}).waitFor();
    assert.equal(f.state.rows.length,1);assert.equal(await f.dialog.getByRole('button',{name:'Review history E2E-1',exact:true}).count(),0);
    f.state.mode='ready';await f.dialog.getByRole('button',{name:'Refresh handoff queue',exact:true}).click();
    await f.dialog.getByRole('button',{name:'Review history E2E-1',exact:true}).waitFor();
    assert.equal(f.state.calls.filter(call=>call.method==='POST'&&call.path.endsWith('/handoff-reviews')).length,1);
    await f.dialog.getByLabel('Current mapped work item',{exact:true}).selectOption('work-1');
    await f.dialog.getByLabel('Assigned independent reviewer',{exact:true}).selectOption('qa');
    await f.dialog.getByLabel('Handoff request note',{exact:true}).fill('A fresh draft after verifying the first outcome');
    f.state.mode='conflict';
    await f.dialog.getByRole('button',{name:'Request review',exact:true}).click();
    await f.dialog.getByRole('alert').filter({hasText:/review changed/}).waitFor();
    const writes=f.state.calls.filter(call=>call.method==='POST'&&call.path.endsWith('/handoff-reviews'));
    assert.equal(writes.length,2);assert.notEqual(writes[0].body.request_id,writes[1].body.request_id);
  }finally{await f.context.close();}
});
test('QA handoff pages candidates, complete request totals and older recorded events',async()=>{
  const f=await handoffFixture('native','pages');try{
    await f.dialog.getByRole('button',{name:'Load more candidate items',exact:true}).click();await requestHandoff(f);
    const row=f.state.rows[0];f.state.rows=Array.from({length:51},(_,i)=>({...row,id:`page-review-${i}`,snapshot:{...row.snapshot,external_id:`E2E-${i}`}}));
    f.state.rows[0].version=56;f.state.events=Array.from({length:56},(_,i)=>({version:i+1,action:i?'pause':'created',note:`Recorded note ${i+1}`,actor_name:'Fixture requester',created_at:'2026-10-25T12:00:00Z'}));
    await f.dialog.getByRole('button',{name:'Refresh handoff queue',exact:true}).click();await f.dialog.getByText(/51 recorded requests/).waitFor();
    assert.equal(await f.dialog.getByRole('article').count(),50);
    await f.dialog.getByRole('button',{name:'Review history E2E-0',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'Version 56 / pause',exact:true}).waitFor();
    await f.dialog.getByRole('button',{name:'Older review events',exact:true}).click();await f.dialog.getByRole('heading',{name:'Version 1 / created',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('heading',{name:'Version 56 / pause',exact:true}).count(),0);
    await f.dialog.getByRole('button',{name:'Next review requests',exact:true}).click();
    await f.dialog.getByRole('button',{name:'Review history E2E-50',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('article').count(),1);assert.match(await f.dialog.innerText(),/51 recorded requests/);
  }finally{await f.context.close();}
});
for(const entry of ['branches','audit'])test(`QA handoff legacy ${entry} routes to real evidence without sample governance records`,async()=>{
  const f=await handoffFixture(entry);try{
    assert.doesNotMatch(await f.dialog.innerText(),/AI commit volume|68%|hotfix\/auth-token|Quality Bypass|5\/5|100%|LHDI Sandbox/);
    assert.equal(f.state.calls.filter(call=>call.method==='POST'&&!call.path.endsWith('/cards/live')).length,0);
  }finally{await f.context.close();}
});

test('QA handoff workspace readiness stays unmeasured and its requests remain read-only',async()=>{
  const f=await handoffFixture('direct');try{
    await f.dialog.getByRole('heading',{name:'Request QA handoff review',exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Select handoff workspace',exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});
    await f.open();await f.dialog.getByRole('button',{name:'Source readiness',exact:true}).click();
    await f.dialog.getByText('Select a project to inspect current provider-item readiness.',{exact:true}).waitFor();
    assert.doesNotMatch(await f.dialog.innerText(),/0 items in mapped handoff-ready states/);
    assert.equal(await f.dialog.getByRole('button',{name:'Request review',exact:true}).count(),0);
  }finally{await f.context.close();}
});
test('QA handoff reviewer can return stale evidence without accepting it or relabeling the historical outcome',async()=>{
  const f=await handoffFixture();try{
    await requestHandoff(f);
    await f.page.getByRole('button',{name:'Become handoff reviewer',exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});
    f.state.mode='stale';await f.open();await f.dialog.getByRole('button',{name:'return review E2E-1',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'accept review E2E-1',exact:true}).count(),0);
    await changeHandoff(f,'return');await f.dialog.getByText(/returned \/ version 2/).waitFor();
    await f.dialog.getByText(/The historical outcome remains recorded/).waitFor();
    assert.doesNotMatch(await f.dialog.innerText(),/Return or cancel this request/);
  }finally{await f.context.close();}
});

async function riskReductionFixture(mode='ready',entry='generic'){
  const context=await browser.newContext();context.setDefaultTimeout(5000);const page=await context.newPage();
  const state={rows:[],holdRead:false,holdWrite:false,started:null,release:null};
  const scope={project_id:'browser-fixture',workspace_id:'workspace-fixture'};
  const policy={...scope,id:'policy-1',version:1,name:'Test policy',rationale:'Approved test policy',approved_by:'Manager',created_at:'2026-10-27T07:00:00Z',
    definition:{impact_labels:['I1','I2','I3','I4','I5'],likelihood_labels:['L1','L2','L3','L4','L5'],low_max:4,high_min:15,max_review_age_days:30}};
  const makeReview=(id,version,impact,likelihood,date,band)=>({...scope,id,risk_id:'risk-1',version,policy_id:policy.id,owner_id:'owner-1',owner_name:'Owner',reviewed_by:'Owner',impact,likelihood,score:impact*likelihood,band,rationale:'Recorded review',mitigation_plan:'Monitor',source_was_linked:true,source_record_id:'source-1',created_at:date,due_at:'2026-11-02T00:00:00Z'});
  const oldest=makeReview('oldest',1,5,5,'2026-10-27T07:50:00Z','high'),before=makeReview('before',2,4,4,'2026-10-27T08:00:00Z','high'),after=makeReview('after',3,2,2,'2026-10-27T08:20:00Z','low');
  const risk={...scope,id:'risk-1',version:3,title:'Capacity test risk',description:'Selected work item',status:'open',owner_id:'owner-1',owner_name:'Owner',
    source_record_id:'source-1',source:{...scope,id:'source-1',external_id:'TEST-1',title:'Test work item'},review:after,review_current:true,review_reason:null,can_review:mode!=='read-only',created_at:before.created_at,updated_at:after.created_at};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url()),body=req.method()==='POST'?req.postDataJSON():null;
    if(url.pathname.endsWith('/cards/live'))return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(row=>({...row,metric:{value:'N/A',label:'recorded lower risk reviews'},description:'No recorded outcomes',provenance:{project_id:mode==='foreign-card'&&row.title==='Risk Reduction'?'foreign-project':body.project_id,workspace_id:body.workspace_id}}))}}).catch(()=>{});
    if(url.pathname.endsWith('/executive-actions'))return route.fulfill({json:{actions:[],assignees:[],can_assign:false,viewer_user_id:'fixture',truncated:false,assignees_truncated:false}}).catch(()=>{});
    if(url.pathname.endsWith('/risk-reduction')){
      if(state.holdRead&&req.method()==='GET'||state.holdWrite&&req.method()==='POST'){state.started?.();await new Promise(resolve=>state.release=resolve);}
      if(mode==='error')return route.fulfill({status:503,json:{detail:'Outcome evidence unavailable'}}).catch(()=>{});
      if(req.method()==='POST'){
        const row={...scope,id:'outcome-1',risk_id:body.risk_id,risk_title:risk.title,before_review_id:body.before_review_id,after_review_id:body.after_review_id,before_score:16,after_score:4,action:body.action,action_completed_at:body.action_completed_at,outcome:body.outcome,outcome_observed_at:body.outcome_observed_at,recorded_by:'Owner',created_at:'2026-10-27T08:30:00Z',current:true};state.rows.push(row);
        return route.fulfill({json:{...scope,outcome_id:row.id,replayed:false}}).catch(()=>{});
      }
      const before=url.searchParams.get('before'), start=before?state.rows.findIndex(row=>row.id===before)+1:0;
      const outcomes=state.rows.slice(start,start+50), next_cursor=start+50<state.rows.length?outcomes.at(-1).id:null;
      return route.fulfill({json:{...scope,project_id:mode==='foreign'?'foreign-project':scope.project_id,outcomes,
        review_outcome_ids:state.rows.some(row=>row.after_review_id==='after')?['after']:[],next_cursor,limit:'Recorded outcomes only.'}}).catch(()=>{});
    }
    if(url.pathname.endsWith('/owners'))return route.fulfill({json:{...scope,owners:[{id:'owner-1',workspace_id:scope.workspace_id,name:'Owner'}]}}).catch(()=>{});
    if(url.pathname.endsWith('/source-options'))return route.fulfill({json:{...scope,sources:[risk.source],next_cursor:null}}).catch(()=>{});
    if(url.pathname.endsWith('/reviews'))return route.fulfill({json:{...scope,risk_id:'risk-1',reviews:[after,before,oldest],next_cursor:null}}).catch(()=>{});
    if(url.pathname.endsWith('/risk-assessments'))return route.fulfill({json:{...scope,can_manage:true,policy,risks:[risk],summary:{recorded_open:1,current_reviews:1,needs_review:0,highest_band:'low'},limit:'Recorded risks only.'}}).catch(()=>{});
    return route.fulfill({json:[]}).catch(()=>{});
  });
  await page.goto(`${origin}/?view=risk-reduction&entry=${entry}`);
  if(mode!=='foreign-card')await page.getByRole('button',{name:'Mitigation outcomes',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'Risk Reduction',exact:true});if(mode!=='foreign-card')await dialog.waitFor();
  return {context,page,state,dialog};
}
async function fillRiskOutcome(f){
  await f.dialog.getByLabel('Source-linked risk').selectOption('risk-1');
  await f.dialog.getByLabel('Earlier review').locator('option[value="before"]').waitFor({state:'attached'});
  assert.equal(await f.dialog.getByLabel('Earlier review').locator('option').count(),2);
  await f.dialog.getByLabel('Earlier review').selectOption('before');
  await f.dialog.getByLabel('Completed mitigation').fill('Completed disposable test mitigation');
  await f.dialog.getByLabel('Mitigation completed').fill('2026-10-27T08:10');
  await f.dialog.getByLabel('Observed outcome').fill('Recorded disposable test observation');
  await f.dialog.getByLabel('Outcome observed').fill('2026-10-27T08:15');
}
test('Risk reduction records source-linked action and observation with comparable reviews',async()=>{
  const f=await riskReductionFixture();try{
    await f.dialog.getByText('No mitigation outcomes have been recorded.').waitFor();await fillRiskOutcome(f);
    await f.dialog.getByRole('button',{name:'Record mitigation outcome'}).click();
    await f.dialog.getByText(/Current \/ review scores 16 to 4/).waitFor();await f.dialog.getByText(/Recorded disposable test observation/).waitFor();
    await f.dialog.getByText(/An outcome is already recorded for this review/).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Record mitigation outcome'}).count(),0);
    assert.match(await f.dialog.innerText(),/do not prove the action caused/);
  }finally{await f.context.close();}
});
test('Risk reduction is available in the native Insights view',async()=>{
  const f=await riskReductionFixture('ready','native');try{await f.dialog.getByText('No mitigation outcomes have been recorded.').waitFor();}finally{await f.context.close();}
});
test('Risk reduction pages older outcomes without hiding an existing current review outcome',async()=>{
  const f=await riskReductionFixture();try{
    await f.dialog.getByText('No mitigation outcomes have been recorded.').waitFor();await fillRiskOutcome(f);
    await f.dialog.getByRole('button',{name:'Record mitigation outcome'}).click();
    await f.dialog.getByText(/An outcome is already recorded for this review/).waitFor();
    const current=f.state.rows[0];
    f.state.rows=Array.from({length:51},(_,i)=>({...current,id:`old-${i}`,after_review_id:`old-review-${i}`,risk_title:`Old outcome ${i}`,current:false}));
    f.state.rows.push(current);
    await f.dialog.getByRole('button',{name:'Refresh outcomes'}).click();
    await f.dialog.getByRole('button',{name:'Older outcomes'}).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Record mitigation outcome'}).count(),0);
    assert.equal(await f.dialog.getByRole('article').count(),50);
    await f.dialog.getByRole('button',{name:'Older outcomes'}).click();
    await f.dialog.getByText(/Current \/ review scores 16 to 4/).waitFor();
    assert.equal(await f.dialog.getByRole('article').count(),52);
    assert.equal(await f.dialog.getByRole('button',{name:'Older outcomes'}).count(),0);
  }finally{await f.context.close();}
});
test('Risk reduction opens the existing risk register to review updated evidence',async()=>{
  const f=await riskReductionFixture();try{await f.dialog.getByRole('button',{name:'Open risk register'}).click();
    await f.page.getByRole('dialog',{name:'Risk Assessment'}).getByText(/1 open \/ 1 current reviews/).waitFor();
  }finally{await f.context.close();}
});
for(const mode of ['foreign','error'])test(`Risk reduction rejects ${mode} evidence`,async()=>{
  const f=await riskReductionFixture(mode);try{await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByLabel('Source-linked risk').count(),0);}finally{await f.context.close();}
});
test('Risk reduction rejects foreign card scope',async()=>{
  const f=await riskReductionFixture('foreign-card');try{await f.page.getByText(/Risk reduction response does not match/).waitFor();}finally{await f.context.close();}
});
for(const operation of ['read','write'])for(const boundary of ['project B','persona','subject','environment','sign out'])test(`Risk reduction pending ${operation} cannot cross ${boundary}`,async()=>{
  const f=await riskReductionFixture();try{
    await f.dialog.getByText('No mitigation outcomes have been recorded.').waitFor();if(operation==='write')await fillRiskOutcome(f);
    const started=new Promise(resolve=>f.state.started=resolve);if(operation==='read')f.state.holdRead=true;else f.state.holdWrite=true;
    await f.dialog.getByRole('button',{name:operation==='read'?'Refresh outcomes':'Record mitigation outcome'}).click();await started;
    const controls={'project B':'Select reduction project B',persona:'Change reduction persona',subject:'Change reduction subject',environment:'Change reduction environment','sign out':'Reduction sign out'};
    await f.page.getByRole('button',{name:controls[boundary],exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});f.state.release();assert.equal(await f.dialog.count(),0);
  }finally{f.state.release?.();await f.context.close();}
});

async function ciPolicyFixture(mode='manager'){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  const scope={project_id:'refresh-a',workspace_id:'catalog-workspace'};
  const state={policy:null,posts:[]};
  const workflows=[{id:'acme/engos:1',name:'EngOS Integration Regressions',path:'.github/workflows/engos-integration-regressions.yml',state:'active'},
    {id:'acme/engos:2',name:'EngOS Coverage',path:'.github/workflows/engos-coverage.yml',state:'active'}];
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'DevSecOps',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=req.postDataJSON();
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||[]).map(row=>({...row,card_instance_id:row.id,
        metric:{value:row.title==='Policy Compliance Score'&&state.policy?'50%':'N/A',label:'commits meeting the CI policy'},description:'CI policy fixture',details:[],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}}).catch(()=>{});
    }
    if(url.pathname==='/api/projects/refresh-a/ci-policy'){
      if(req.method()==='POST'){
        const body=req.postDataJSON();state.posts.push(body);
        state.policy={...scope,id:'ci-policy-1',version:body.expected_version+1,name:body.name,rationale:body.rationale,definition:body.definition,approved_by:'Fixture manager',created_at:'2026-11-24T08:00:00Z'};
        return route.fulfill({json:{...scope,policy:state.policy}});
      }
      return route.fulfill({json:{...scope,can_manage:mode==='manager',policy:state.policy,workflows,
        preview:state.policy?{counts:{compliant:1,failed:1,missing:0,pending:0},evaluated:2,since:'2026-10-25T08:00:00Z'}:null,
        reason:state.policy?null:'No CI policy has been approved for this project.',limitation:'fixture'}});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source supplied'}});
  });
  const query=new URLSearchParams({view:'catalog-audit',role:'DevSecOps',section:'quality','project-name':'Browser fixture','refresh-controls':'1'});
  await page.goto(`${origin}/?${query}#/quality/refresh-a`);
  await page.locator('.api-seed-status').filter({hasText:/mapped API data|mapped source-health data/}).waitFor();
  const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Policy Compliance Score',{exact:true})});
  await card.getByRole('button',{name:'Review CI policy',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'CI policy',exact:true});await dialog.waitFor();
  return {context,page,state,dialog,card};
}

test('Policy Compliance Score approves a CI policy from synced workflows only',async()=>{
  const f=await ciPolicyFixture('manager');
  try{
    await f.dialog.getByText('No CI policy is approved. The Policy Compliance Score stays N/A until one is.',{exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Approve CI policy'}).isDisabled(),true);
    await f.dialog.getByLabel('EngOS Integration Regressions (.github/workflows/engos-integration-regressions.yml)').check();
    await f.dialog.getByLabel('Policy name').fill('EngOS main CI');
    await f.dialog.getByLabel('Approval rationale').fill('Every push to main must pass the integration regressions.');
    await f.dialog.getByRole('button',{name:'Approve CI policy'}).click();
    await f.dialog.getByText('Approved policy: EngOS main CI / version 1 / Fixture manager.',{exact:true}).waitFor();
    await f.dialog.getByText(/1 of 2 pushes met the policy/).waitFor();
    assert.deepEqual(f.state.posts[0].definition,{branch:'main',required_workflows:['acme/engos:1'],window_days:30});
    assert.equal(f.state.posts[0].expected_version,0);
  }finally{await f.context.close();}
});

test('Policy Compliance Score read-only roles cannot approve a CI policy',async()=>{
  const f=await ciPolicyFixture('viewer');
  try{
    await f.dialog.getByText(/Only an authorized workspace governance manager/).waitFor();
    assert.equal(await f.dialog.getByLabel('Policy name').isDisabled(),true);
    assert.equal(await f.dialog.getByRole('button',{name:'Approve CI policy'}).isDisabled(),true);
    assert.equal(f.state.posts.length,0);
  }finally{await f.context.close();}
});

async function signoffFixture(section='dashboard'){
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  const state={posts:[],signoffs:[]};
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'BA / PO',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/cards/live'){
      const body=req.postDataJSON(),rows=body.card_instances||(body.card_titles||[]).map(title=>({id:title,title}));
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:rows.map(row=>({...row,card_instance_id:body.card_instances?row.id:undefined,
        metric:{value:row.title!=='Stakeholder Alignment'?'17':state.signoffs.some(item=>item.status==='approved')?'100%':'N/A',label:'requested sign-offs approved'},description:'Sign-off fixture',details:[],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}}).catch(()=>{});
    }
    if(url.pathname.startsWith('/api/projects/refresh-a/stakeholder-signoffs')){
      if(req.method()==='POST'){
        const body=req.postDataJSON();state.posts.push({path:url.pathname,body});
        if(url.pathname.endsWith('/decision')){const row=state.signoffs[0];Object.assign(row,{status:body.decision,decision_note:body.note,version:row.version+1,decided_at:'2026-11-24T10:00:00Z'});return route.fulfill({json:row});}
        const row={id:'signoff-1',project_id:'refresh-a',requirement_id:body.requirement_id,requirement_title:'Export audit trail',stakeholder_user_id:body.stakeholder_user_id,
          stakeholder_name:'Fixture BA',stakeholder_available:true,due_on:body.due_on,status:'pending',decision_note:'',decided_at:null,version:1,created_at:'2026-11-24T09:00:00Z'};
        state.signoffs=[row];return route.fulfill({status:201,json:row});
      }
      const count=status=>state.signoffs.filter(row=>row.status===status).length;
      return route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',can_manage:true,current_user_id:'fixture-user',limitation:'fixture',
        summary:{approved:count('approved'),pending:count('pending'),rejected:count('rejected'),overdue:0},
        requirements:[{id:'req-1',title:'Export audit trail'}],members:[{id:'fixture-user',name:'Fixture BA',role:'BA / PO'}],signoffs:state.signoffs}});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source supplied'}});
  });
  const query=new URLSearchParams({view:'catalog-audit',role:'BA / PO',section,'project-name':'Browser fixture','refresh-controls':'1'});
  await page.goto(`${origin}/?${query}#/${section}/refresh-a`);
  const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Stakeholder Alignment',{exact:true})});
  await card.getByRole('button',{name:'Requirement sign-offs',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'Stakeholder sign-offs',exact:true});await dialog.waitFor();
  return {context,page,state,dialog};
}

for(const section of ['intelligence'])test(`Stakeholder Alignment ${section} requests and records a real sign-off`,async()=>{
  const f=await signoffFixture(section);
  try{
    await f.dialog.getByText('No sign-offs have been requested.',{exact:true}).waitFor();
    await f.dialog.getByLabel('Requirement',{exact:true}).selectOption('req-1');
    await f.dialog.getByLabel('Stakeholder',{exact:true}).selectOption('fixture-user');
    await f.dialog.getByLabel('Due date',{exact:true}).fill('2026-12-01');
    await f.dialog.getByRole('button',{name:'Request sign-off',exact:true}).click();
    await f.dialog.getByText('Fixture BA · pending · due 2026-12-01',{exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Reject',exact:true}).isDisabled(),true);
    await f.dialog.getByRole('button',{name:'Approve',exact:true}).click();
    await f.dialog.getByText(/Fixture BA · approved · due 2026-12-01/).waitFor();
    assert.deepEqual(f.state.posts.map(row=>row.path.split('/').pop()),['stakeholder-signoffs','decision']);
    assert.deepEqual(f.state.posts[1].body,{decision:'approved',note:'',version:1});
  }finally{await f.context.close();}
});

test('Stakeholder Alignment dashboard opens requirement sign-offs beside release sign-off evidence',async()=>{
  const f=await dashboardRefreshFixture('BA / PO','project','dashboard');try{
    const posts=[];
    await f.page.route(/\/api\/projects\/refresh-a\/stakeholder-signoffs/,route=>{
      if(route.request().method()!=='GET'){posts.push(route.request().url());return route.fulfill({status:500,json:{detail:'unexpected'}});}
      return route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',can_manage:false,current_user_id:'viewer',limitation:'fixture',
        summary:{approved:0,pending:0,rejected:0,overdue:0},requirements:[],members:[],signoffs:[]}});
    });
    const card=f.page.locator('article.card').filter({has:f.page.locator('.card-title').getByText('Stakeholder Alignment',{exact:true})});
    await card.getByRole('button',{name:'Requirement sign-offs',exact:true}).click();
    const dialog=f.page.getByRole('dialog',{name:'Stakeholder sign-offs',exact:true});
    await dialog.getByText('Your workspace role can record your own sign-offs but cannot request new ones.',{exact:true}).waitFor();
    await dialog.getByText('No sign-offs have been requested.',{exact:true}).waitFor();
    assert.equal(posts.length,0);assert.equal(f.state.writes,0);
  }finally{await f.context.close();}
});

test('Automation Impact approves a declared baseline against measured runs',async()=>{
  const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
  const state={baseline:null,posts:[]};
  await context.route('**/*',async route=>{
    const req=route.request(),url=new URL(req.url());
    if(url.origin!==origin)return route.abort();
    if(!url.pathname.startsWith('/api/'))return route.continue();
    if(url.pathname==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:'Admin',projects:[{id:'refresh-a',slug:'refresh-a',name:'Browser fixture',workspace_id:'catalog-workspace'}]}]}});
    if(url.pathname==='/api/projects/refresh-a/automation-baseline'){
      if(req.method()==='POST'){const body=req.postDataJSON();state.posts.push(body);state.baseline={id:'b1',version:1,rationale:body.rationale,definition:body.definition,approved_by:'Fixture admin',created_at:'2026-11-24T10:00:00Z'};return route.fulfill({json:{project_id:'refresh-a',version:1}});}
      return route.fulfill({json:{project_id:'refresh-a',workspace_id:'catalog-workspace',can_manage:true,limitation:'fixture',window_days:30,gaps:[],
        activities:[{id:'engos_task:ri_analysis',label:'EngOS RI analysis',successful_runs:3},{id:'github_workflow:acme/engos:1',label:'GitHub workflow: CI',successful_runs:12}],baseline:state.baseline}});
    }
    return route.fulfill({status:503,json:{detail:'No unrelated source supplied'}});
  });
  try{
    const query=new URLSearchParams({view:'catalog-audit',role:'Admin',section:'insights','project-name':'Browser fixture','refresh-controls':'1'});
    await page.goto(`${origin}/?${query}#/insights/refresh-a`);
    await page.waitForLoadState('networkidle');
    const card=page.locator('article.card').filter({has:page.locator('.card-title').getByText('Automation Impact',{exact:true})});
    await card.getByRole('button',{name:'Review automation baseline',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Automation baseline',exact:true});
    await dialog.getByText('No baseline is approved. Automation Impact stays N/A until one is.',{exact:true}).waitFor();
    await dialog.getByLabel('GitHub workflow: CI (12 successful runs)').fill('5');
    await dialog.getByLabel('Approval rationale').fill('Manual smoke check replaced by CI.');
    await dialog.getByRole('button',{name:'Approve baseline',exact:true}).click();
    await dialog.getByText('Approved baseline: version 1 / Fixture admin.',{exact:true}).waitFor();
    assert.deepEqual(state.posts[0],{expected_version:0,rationale:'Manual smoke check replaced by CI.',definition:{minutes:{'github_workflow:acme/engos:1':5}}});
  }finally{await context.close();}
});

async function qualityScoreFixture(mode='ready',entry='generic'){
  const context=await browser.newContext();context.setDefaultTimeout(5000);const page=await context.newPage();
  const state={policy:null,evaluations:[],hold:false,holdWrite:false,started:null,release:null};
  const scope={project_id:'browser-fixture',workspace_id:'workspace-fixture'},stamp='2026-10-27T08:00:00Z',fingerprint='c'.repeat(64);
  const preview=()=>state.policy?{score:77.5,band:'medium',inputs:state.policy.definition.inputs.map(rule=>({source:rule.source,value:rule.source==='quality_trend'?80:75,weight:rule.weight,normalized:rule.source==='quality_trend'?80:75,observed_at:stamp})),missing:[]}:{score:null,band:null,inputs:[],missing:[]};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url()),body=req.method()==='POST'?req.postDataJSON():null;
    if(url.pathname.endsWith('/cards/live'))return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||body.card_titles.map(title=>({id:title,title}))).map(row=>({...row,metric:{value:'N/A',label:'configured quality score'},description:'Evidence only',provenance:{project_id:mode==='foreign-card'?'foreign-project':body.project_id,workspace_id:body.workspace_id}}))}}).catch(()=>{});
    if(url.pathname.endsWith('/executive-actions'))return route.fulfill({json:{actions:[],assignees:[],can_assign:false,viewer_user_id:'fixture',truncated:false,assignees_truncated:false}}).catch(()=>{});
    if(!url.pathname.includes('/quality-score'))return route.fulfill({json:[]}).catch(()=>{});
    if(state.hold||state.holdWrite&&req.method()==='POST'){state.started?.();await new Promise(resolve=>state.release=resolve);}
    if(mode==='error')return route.fulfill({status:503,json:{detail:'Quality evidence unavailable'}}).catch(()=>{});
    if(url.pathname.endsWith('/policies')){
      state.policy={...scope,id:'quality-policy-1',version:body.expected_version+1,name:body.name,rationale:body.rationale,approved_by:'Test manager',created_at:stamp,definition:body.definition};
      return route.fulfill({json:{...scope,policy:state.policy}}).catch(()=>{});
    }
    if(url.pathname.endsWith('/evaluations')){
      const row={...scope,id:'quality-eval-1',policy:state.policy,source_fingerprint:fingerprint,snapshot:preview(),recorded_by:'Test manager',created_at:stamp,stale:false};state.evaluations.unshift(row);
      return route.fulfill({json:{...scope,evaluation:row,replayed:false}}).catch(()=>{});
    }
    if(url.pathname.endsWith('/history'))return route.fulfill({json:{...scope,evaluations:state.evaluations,next_cursor:null}}).catch(()=>{});
    return route.fulfill({json:{...scope,project_id:mode==='foreign'?'foreign-project':scope.project_id,can_manage:mode!=='read-only',limit:'Selected CI reports only',policy:state.policy,source_fingerprint:fingerprint,preview:preview(),reason:state.policy?null:'No quality-scoring policy has been approved for this project.',latest:state.evaluations[0]||null}}).catch(()=>{});
  });
  await page.goto(`${origin}/?view=quality-score&entry=${entry}`);
  if(mode!=='foreign-card')await page.getByRole('button',{name:'Quality score evidence',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:'Quality Score',exact:true});if(mode!=='foreign-card')await dialog.waitFor();
  return {context,page,state,dialog};
}
async function fillQualityPolicy(f){
  await f.dialog.getByRole('button',{name:'Policy',exact:true}).click();await f.dialog.getByLabel('Policy name',{exact:true}).fill('Disposable CI policy');
  for(const label of ['JUnit test pass rate','Measured line coverage']){
    await f.dialog.getByLabel(`${label} Weight %`,{exact:true}).fill('50');await f.dialog.getByLabel(`${label} Baseline %`,{exact:true}).fill('0');
    await f.dialog.getByLabel(`${label} Target %`,{exact:true}).fill('100');await f.dialog.getByLabel(`${label} Maximum age in hours`,{exact:true}).fill('24');
  }
  await f.dialog.getByLabel('Maximum low score').fill('40');await f.dialog.getByLabel('Minimum high score').fill('80');await f.dialog.getByLabel('Approval rationale').fill('Explicit disposable CI scoring policy.');
}
test('Quality score is reachable from the native Insights view',async()=>{
  const f=await qualityScoreFixture('ready','native');try{await f.dialog.getByText('No quality-scoring policy is approved. No sample score is substituted.').waitFor();}finally{await f.context.close();}
});
test('Quality score records an explicit policy and evidence-backed evaluation with history',async()=>{
  const f=await qualityScoreFixture();try{
    await f.dialog.getByText('No quality-scoring policy is approved. No sample score is substituted.').waitFor();await fillQualityPolicy(f);
    await f.dialog.getByRole('button',{name:'Approve quality policy'}).click();await f.dialog.getByText(/Approved policy: Disposable CI policy/).waitFor();
    await f.dialog.getByRole('button',{name:'Score',exact:true}).click();await f.dialog.getByText(/JUnit test pass rate/).first().waitFor();
    await f.dialog.getByRole('button',{name:'Record current evaluation'}).click();await f.dialog.getByText('Recorded score: 77.5/100 / medium').waitFor();
    await f.dialog.getByRole('button',{name:'History',exact:true}).click();await f.dialog.getByText(/77.5\/100 \/ medium \/ policy 1 \/ current/).waitFor();
  }finally{await f.context.close();}
});
for(const mode of ['foreign','error'])test(`Quality score rejects ${mode} project evidence`,async()=>{
  const f=await qualityScoreFixture(mode);try{await f.dialog.getByRole('alert').waitFor();assert.doesNotMatch(await f.dialog.innerText(),/77.5\/100/);}finally{await f.context.close();}
});
test('Quality score read-only roles cannot approve a policy',async()=>{
  const f=await qualityScoreFixture('read-only');try{await f.dialog.getByText(/Only an authorized workspace governance manager/).waitFor();await f.dialog.getByRole('button',{name:'Policy',exact:true}).click();assert.equal(await f.dialog.getByRole('button',{name:'Approve quality policy'}).isDisabled(),true);}finally{await f.context.close();}
});
test('Quality score card rejects another project before rendering data',async()=>{
  const f=await qualityScoreFixture('foreign-card');try{await f.page.getByText(/Quality score response does not match/).waitFor();}finally{await f.context.close();}
});
for(const operation of ['read','write'])for(const boundary of ['project B','persona','subject','environment','sign out'])test(`Quality score pending ${operation} does not enter a new ${boundary} context`,async()=>{
  const f=await qualityScoreFixture();try{
    await f.dialog.getByText('No quality-scoring policy is approved. No sample score is substituted.').waitFor();
    if(operation==='write')await fillQualityPolicy(f);
    const started=new Promise(resolve=>f.state.started=resolve);if(operation==='read')f.state.hold=true;else f.state.holdWrite=true;
    await f.dialog.getByRole('button',{name:operation==='read'?'Refresh quality evidence':'Approve quality policy'}).click();await started;
    const controls={'project B':'Select quality project B',persona:'Change quality persona',subject:'Change quality subject',environment:'Change quality environment','sign out':'Quality sign out'};
    await f.page.getByRole('button',{name:controls[boundary],exact:true}).evaluate(button=>button.click());await f.dialog.waitFor({state:'detached'});f.state.release();assert.equal(await f.dialog.count(),0);
  }finally{f.state.release?.();await f.context.close();}
});

async function riskAssessmentFixture(mode='ready',entry='generic',domain='general') {
  const context=await browser.newContext();context.setDefaultTimeout(5000);const page=await context.newPage();
  const state={mode,policy:null,risks:[],reviews:[],calls:[],hold:false,holdWrite:false,started:null,release:null};
  const project='browser-fixture',workspace='workspace-fixture',scope={project_id:project,workspace_id:workspace};
  const stamp='2026-10-25T13:00:00Z';
  const summary=()=>{const open=state.risks.filter(row=>row.status==='open');const current=open.filter(row=>row.review_current);return {recorded_open:open.length,current_reviews:current.length,needs_review:open.length-current.length,highest_band:open.length&&current.length===open.length?'high':null};};
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url()),body=['POST','PUT'].includes(req.method())?req.postDataJSON():null;
    if(url.pathname.endsWith('/cards/live'))return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||body.card_titles.map(title=>({id:title,title}))).map(row=>({...row,metric:{value:'N/A',label:'assessment'},description:'No risk level substituted',provenance:{project_id:mode==='foreign-card'?'foreign-project':body.project_id,workspace_id:body.workspace_id}}))}}).catch(()=>{});
    if(!url.pathname.includes('/risk-assessments'))return route.fulfill({json:{providers:[],connections:[],actions:[]}}).catch(()=>{});
    state.calls.push({method:req.method(),path:url.pathname,domain:url.searchParams.get('domain')});
    if(state.hold || state.holdWrite && req.method()==='POST'){state.started?.();await new Promise(resolve=>state.release=resolve);}
    if(mode==='error')return route.fulfill({status:503,json:{detail:'Risk evidence unavailable'}}).catch(()=>{});
    if(url.pathname.endsWith('/owners'))return route.fulfill({json:{...scope,owners:[{id:'owner-1',workspace_id:workspace,name:'Test owner'}]}}).catch(()=>{});
    if(url.pathname.endsWith('/source-options'))return route.fulfill({json:{...scope,sources:[{...scope,id:'source-1',external_id:'TEST-1',title:'Selected test item'}],next_cursor:null}}).catch(()=>{});
    if(url.pathname.endsWith('/policies')){
      state.policy={...scope,...(domain==='strategic'?{domain}:{}),id:'policy-1',version:body.expected_version+1,name:body.name,rationale:body.rationale,approved_by:'Test manager',created_at:stamp,definition:{...body.definition}};
      return route.fulfill({json:{...scope,policy:state.policy}}).catch(()=>{});
    }
    if(req.method()==='POST'&&url.pathname.endsWith('/risk-assessments')){
      state.risks.push({...scope,...(domain==='strategic'?{domain}:{}),id:'risk-1',version:1,title:body.title,description:body.description,status:'open',owner_id:body.owner_id,owner_name:'Test owner',source_record_id:body.source_record_id,source:body.source_record_id?{...scope,id:'source-1',external_id:'TEST-1',title:'Selected test item'}:null,review:null,review_current:false,review_reason:'The risk needs review.',can_review:true,created_at:stamp,updated_at:stamp});
      return route.fulfill({json:{...scope,risk_id:'risk-1',replayed:false}}).catch(()=>{});
    }
    if(req.method()==='POST'&&url.pathname.endsWith('/reviews')){
      const item=state.risks[0];item.version++;item.review={...scope,id:'review-1',risk_id:item.id,version:item.version,policy_id:state.policy.id,owner_id:item.owner_id,owner_name:item.owner_name,reviewed_by:'Test owner',impact:body.impact,likelihood:body.likelihood,score:body.impact*body.likelihood,band:'high',rationale:body.rationale,mitigation_plan:body.mitigation_plan,source_was_linked:!!item.source,source_record_id:item.source_record_id,created_at:stamp,due_at:body.due_at};item.review_current=true;item.review_reason=null;state.reviews.push(item.review);
      return route.fulfill({json:{...scope,review:item.review,replayed:false}}).catch(()=>{});
    }
    if(url.pathname.endsWith('/reviews'))return route.fulfill({json:{...scope,risk_id:'risk-1',reviews:state.reviews,next_cursor:null}}).catch(()=>{});
    return route.fulfill({json:{...scope,...(domain==='strategic'?{domain:mode==='wrong-domain'?'general':domain}:{}),project_id:mode==='foreign'?'foreign-project':project,policy:state.policy,can_manage:mode!=='read-only',risks:state.risks,summary:summary(),limit:'Recorded risks only.'}}).catch(()=>{});
  });
  await page.goto(`${origin}/?view=risk-assessment&entry=${entry}&domain=${domain}`);
  if(mode!=='foreign-card')await page.getByRole('button',{name:domain==='strategic'?'Strategic risk register':'Risk register',exact:true}).click();
  const dialog=page.getByRole('dialog',{name:domain==='strategic'?'Strategic Risk Assessment':'Risk Assessment',exact:true});
  if(mode!=='foreign-card')await dialog.waitFor();
  return {context,page,state,dialog};
}
test('Risk assessment is reachable from the BA intelligence view',async()=>{
  const f=await riskAssessmentFixture('ready','native');try{await f.dialog.getByText('No project risk policy is approved. No risk level is substituted.').waitFor();}finally{await f.context.close();}
});
test('Strategic risk has a separate policy, owned risk and dated review in the Insights view',async()=>{
  const f=await riskAssessmentFixture('ready','native','strategic');try{
    await f.dialog.getByText('No project risk policy is approved. No risk level is substituted.').waitFor();
    await f.dialog.getByRole('button',{name:'Policy',exact:true}).click();
    await f.dialog.getByLabel('Policy name',{exact:true}).fill('Strategic test policy');
    for(const kind of ['Impact','Likelihood'])for(let level=1;level<=5;level++)await f.dialog.getByLabel(`${kind} level ${level}`,{exact:true}).fill(`${kind} ${level}`);
    await f.dialog.getByLabel('Maximum low score').fill('3');await f.dialog.getByLabel('Minimum high score').fill('10');
    await f.dialog.getByLabel('Maximum review age in days').fill('30');await f.dialog.getByLabel('Approval rationale').fill('Strategic business thresholds.');
    await f.dialog.getByRole('button',{name:'Approve policy version'}).click();await f.dialog.getByText(/Approved policy: Strategic test policy/).waitFor();
    await f.dialog.getByRole('button',{name:'Risk register',exact:true}).click();
    await f.dialog.getByLabel('Risk title').fill('Strategic market dependency');await f.dialog.getByLabel('Risk description').fill('Disposable strategic business risk.');
    await f.dialog.getByLabel('Active owner').selectOption('owner-1');await f.dialog.getByRole('button',{name:'Record risk',exact:true}).click();
    await f.dialog.getByRole('button',{name:'Review Strategic market dependency'}).click();
    await f.dialog.getByLabel('Impact',{exact:true}).selectOption('4');await f.dialog.getByLabel('Likelihood',{exact:true}).selectOption('4');
    await f.dialog.getByLabel('Review rationale').fill('Documented strategic review.');await f.dialog.getByLabel('Mitigation plan').fill('Monitor dependency.');
    await f.dialog.getByLabel('Next review due').fill('2030-01-01T12:00');await f.dialog.getByRole('button',{name:'Record review',exact:true}).click();
    await f.dialog.getByText(/Current review: high \/ score 16/).waitFor();
    await f.dialog.getByRole('button',{name:'Load review history'}).click();await f.dialog.getByText('Mitigation: Monitor dependency.').waitFor();
    assert.ok(f.state.calls.filter(call=>call.method==='POST'||call.path.endsWith('/reviews')).every(call=>call.domain==='strategic'));
  }finally{await f.context.close();}
});
test('Strategic risk rejects an ordinary risk register returned for its scope',async()=>{
  const f=await riskAssessmentFixture('wrong-domain','generic','strategic');try{await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Record risk'}).count(),0);}finally{await f.context.close();}
});
test('Risk assessment records a policy, selected source, owned risk, review and history',async()=>{
  const f=await riskAssessmentFixture();try{
    await f.dialog.getByText('No project risk policy is approved. No risk level is substituted.').waitFor();
    await f.dialog.getByRole('button',{name:'Policy',exact:true}).click();
    await f.dialog.getByLabel('Policy name',{exact:true}).fill('Disposable test policy');
    for(const kind of ['Impact','Likelihood'])for(let level=1;level<=5;level++)await f.dialog.getByLabel(`${kind} level ${level}`,{exact:true}).fill(`${kind} ${level}`);
    await f.dialog.getByLabel('Maximum low score').fill('3');await f.dialog.getByLabel('Minimum high score').fill('10');
    await f.dialog.getByLabel('Maximum review age in days').fill('30');await f.dialog.getByLabel('Approval rationale').fill('Test policy for risk evidence.');
    await f.dialog.getByRole('button',{name:'Approve policy version'}).click();await f.dialog.getByText(/Approved policy: Disposable test policy/).waitFor();
    await f.dialog.getByRole('button',{name:'Risk register',exact:true}).click();
    await f.dialog.getByLabel('Risk title').fill('Disposable linked risk');await f.dialog.getByLabel('Risk description').fill('Test evidence from a selected work item.');
    await f.dialog.getByLabel('Active owner').selectOption('owner-1');await f.dialog.getByLabel('Selected source work item (optional)').selectOption('source-1');
    await f.dialog.getByRole('button',{name:'Record risk',exact:true}).click();await f.dialog.getByRole('button',{name:'Review Disposable linked risk'}).waitFor();
    await f.dialog.getByRole('button',{name:'Review Disposable linked risk'}).click();await f.dialog.getByLabel('Impact',{exact:true}).selectOption('4');await f.dialog.getByLabel('Likelihood',{exact:true}).selectOption('4');
    await f.dialog.getByLabel('Review rationale').fill('Observed test risk.');await f.dialog.getByLabel('Mitigation plan').fill('Monitor and resolve test item.');await f.dialog.getByLabel('Next review due').fill('2030-01-01T12:00');
    await f.dialog.getByRole('button',{name:'Record review',exact:true}).click();await f.dialog.getByText(/Current review: high \/ score 16/).waitFor();
    await f.dialog.getByRole('button',{name:'Load review history'}).click();await f.dialog.getByText('Mitigation: Monitor and resolve test item.').waitFor();
  }finally{await f.context.close();}
});
for(const mode of ['foreign','error'])test(`Risk assessment rejects ${mode} evidence`,async()=>{
  const f=await riskAssessmentFixture(mode);try{await f.dialog.getByRole('alert').waitFor();assert.doesNotMatch(await f.dialog.innerText(),/Recorded risks\s+0 open/);}finally{await f.context.close();}
});
test('Risk assessment read-only role cannot edit policies or assignments',async()=>{
  const f=await riskAssessmentFixture('read-only');try{await f.dialog.getByText(/only an authorized manager/).waitFor();assert.equal(await f.dialog.getByRole('button',{name:'Record risk',exact:true}).count(),0);await f.dialog.getByRole('button',{name:'Policy',exact:true}).click();assert.equal(await f.dialog.getByRole('button',{name:'Approve policy version'}).isDisabled(),true);}finally{await f.context.close();}
});
test('Risk assessment card rejects another project before rendering data',async()=>{
  const f=await riskAssessmentFixture('foreign-card');try{await f.page.getByText(/Risk assessment response does not match/).waitFor();assert.equal(await f.page.getByRole('dialog',{name:'Risk Assessment'}).count(),0);}finally{await f.context.close();}
});
for(const boundary of ['project B','persona','subject','authentication','environment','sign out'])test(`Risk assessment pending read does not enter a new ${boundary} context`,async()=>{
  const f=await riskAssessmentFixture();try{
    await f.dialog.getByText('No project risk policy is approved. No risk level is substituted.').waitFor();f.state.hold=true;
    const started=new Promise(resolve=>f.state.started=resolve);await f.dialog.getByRole('button',{name:'Refresh risk evidence'}).click();await started;
    const controls={'project B':'Select risk project B',persona:'Change risk persona',subject:'Change risk subject',authentication:'Change risk authentication',environment:'Change risk environment','sign out':'Risk sign out'};
    await f.page.getByRole('button',{name:controls[boundary],exact:true}).evaluate(button=>button.click());await f.dialog.waitFor({state:'detached'});f.state.release();
    assert.equal(await f.dialog.count(),0);
  }finally{f.state.release?.();await f.context.close();}
});
for(const boundary of ['project B','persona','subject','authentication','environment','sign out'])test(`Risk assessment pending save does not enter a new ${boundary} context`,async()=>{
  const f=await riskAssessmentFixture();try{
    await f.dialog.getByText('No project risk policy is approved. No risk level is substituted.').waitFor();
    await f.dialog.getByLabel('Risk title').fill('Pending disposable risk');await f.dialog.getByLabel('Risk description').fill('Saved in the original project only.');await f.dialog.getByLabel('Active owner').selectOption('owner-1');
    f.state.holdWrite=true;const started=new Promise(resolve=>f.state.started=resolve);await f.dialog.getByRole('button',{name:'Record risk',exact:true}).click();await started;
    const controls={'project B':'Select risk project B',persona:'Change risk persona',subject:'Change risk subject',authentication:'Change risk authentication',environment:'Change risk environment','sign out':'Risk sign out'};
    await f.page.getByRole('button',{name:controls[boundary],exact:true}).evaluate(button=>button.click());await f.dialog.waitFor({state:'detached'});f.state.release();
    assert.equal(await f.dialog.count(),0);
  }finally{f.state.release?.();await f.context.close();}
});

async function confidenceFixture(entry='direct',mode='ready') {
  const context=await browser.newContext();context.setDefaultTimeout(5000);const page=await context.newPage();
  const labels={traceability:'Requirements with structurally valid criterion links',criteria:'Requirements with non-empty acceptance criteria',bdd:'Non-empty criteria with current generated BDD scenarios',security:'Approved security-review coverage (not integrated)',compliance:'Compliance-classification coverage (not integrated)'};
  const state={mode,models:{},rows:[],calls:[],holdRead:false,holdWrite:false,releaseRead:null,releaseWrite:null,started:null};
  const stamp='2026-10-25T13:00:00Z',fingerprint='c'.repeat(64);
  const snapshot=model=>{
    const inputs=Object.entries(labels).map(([key,label],i)=>({key,label,numerator:i<2?1:null,denominator:i<2?2:0,percent:i<2?50:null,reason:i<2?null:'Source inventory is unavailable.'}));
    const missing=!model||inputs.some(row=>model.definition.weights[row.key]>0&&row.percent===null);
    return {inputs,score:missing?null:50,reason:missing?'A rubric or weighted input is unavailable.':null};
  };
  await context.route('**/api/**',async route=>{
    const req=route.request(),url=new URL(req.url()),body=req.method()==='POST'?req.postDataJSON():null;
    state.calls.push({method:req.method(),path:url.pathname,body});
    if(url.pathname.endsWith('/cards/live'))return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:(body.card_instances||body.card_titles.map(title=>({id:title,title}))).map(row=>({...row,metric:{value:'N/A',label:'evidence rubric'},details:[],description:'Saved evidence only',provenance:{project_id:body.project_id,workspace_id:body.workspace_id}}))}}).catch(()=>{});
    const match=url.pathname.match(/\/api\/(projects|workspaces)\/([^/]+)\/confidence(?:\/(rubrics|evaluations|history))?$/);
    if(!match)return route.fulfill({json:{providers:[],connections:[],actions:[]}}).catch(()=>{});
    const project=match[1]==='projects'?match[2]:null;
    const root={project_id:state.mode==='foreign'?'foreign-project':project,workspace_id:'workspace-fixture'};
    if(req.method()==='GET'&&state.holdRead){state.started?.();await new Promise(resolve=>state.releaseRead=resolve);}
    if(req.method()==='POST'&&state.holdWrite){state.started?.();await new Promise(resolve=>state.releaseWrite=resolve);}
    if(state.mode==='error')return route.fulfill({status:503,json:{detail:'Confidence evidence unavailable'}}).catch(()=>{});
    if(req.method()==='POST'&&state.mode==='conflict')return route.fulfill({status:409,json:{detail:'The rubric or source evidence changed. Refresh before saving.'}}).catch(()=>{});
    if(match[3]==='rubrics'){
      const model={...root,id:`model-${project}-${body.expected_version+1}`,version:body.expected_version+1,name:body.name,rationale:body.rationale,approved_by_name:'Recorded manager',created_at:stamp,definition:{engine:'evidence_coverage_v1',missing_policy:'require_all_weighted_inputs',weights:body.weights}};
      state.models[project]=model;return route.fulfill({json:{...root,rubric:model}}).catch(()=>{});
    }
    const model=state.models[project]||null;
    if(match[3]==='evaluations'){
      const row={...root,id:`evaluation-${state.rows.length+1}`,rubric:model,source_fingerprint:fingerprint,snapshot:snapshot(model),stale:false,recorded_by_name:'Recorded manager',created_at:stamp};
      state.rows.push(row);return route.fulfill({json:{...root,evaluation:state.mode==='wrong-save'?{...row,source_fingerprint:'d'.repeat(64)}:row}}).catch(()=>{});
    }
    const rows=state.rows.filter(row=>row.project_id===project).toReversed().map(row=>({...row,stale:state.mode==='stale'||row.rubric.id!==model?.id}));
    if(match[3]==='history'){
      const start=url.searchParams.has('before')?50:0;
      return route.fulfill({json:{...root,evaluations:state.mode==='foreign-history'?rows.slice(start,start+50).map(row=>({...row,project_id:'foreign-project'})):rows.slice(start,start+50),next_cursor:rows.length>50&&!start?rows[49].id:null}}).catch(()=>{});
    }
    if(!project)return route.fulfill({json:{...root,can_manage:false,read_only:true,limitation:'Evidence coverage is not a confidence probability.',reason:'Select a project. Different rubrics cannot be averaged.'}}).catch(()=>{});
    const preview=snapshot(model);if(state.mode==='invented')preview.score=87;
    return route.fulfill({json:{...root,can_manage:state.mode!=='read-only',read_only:state.mode==='read-only',limitation:'Evidence coverage is not a confidence probability.',calculated_at:stamp,rubric:state.mode==='wrong-rubric'&&model?{...model,project_id:'foreign-project'}:model,source_fingerprint:fingerprint,preview,latest:rows[0]||null}}).catch(()=>{});
  });
  await page.goto(`${origin}/?view=confidence&entry=${entry}`);
  const open=()=>page.getByRole('button',{name:entry==='generic'?'Evidence rubric':entry==='native'?'View Details':'Open confidence scoring',exact:true}).click();
  if(entry==='native')await page.getByText('Confidence Scoring',{exact:true}).waitFor();
  if(entry==='native'){
    await page.locator('article.card').filter({has:page.getByText('Confidence Scoring',{exact:true})}).getByRole('button',{name:'View Details',exact:true}).click();
  }else await open();
  const dialog=page.getByRole('dialog',{name:'Confidence Scoring',exact:true});await dialog.waitFor();
  return {context,page,state,dialog,open,snapshot};
}
async function approveConfidence(f,security=false){
  await f.dialog.getByRole('button',{name:'Configure rubric',exact:true}).click();
  await f.dialog.getByLabel('Rubric name',{exact:true}).fill('Disposable structural evidence rubric');
  await f.dialog.getByLabel('Requirements with non-empty acceptance criteria weight',{exact:true}).fill('50');
  await f.dialog.getByLabel(security?'Approved security-review coverage (not integrated) weight':'Requirements with structurally valid criterion links weight',{exact:true}).fill('50');
  await f.dialog.getByLabel('Rubric approval rationale',{exact:true}).fill('Explicit disposable policy: measure only the declared source coverage.');
  await f.dialog.getByRole('button',{name:'Approve rubric version',exact:true}).click();
  await f.dialog.getByText(/Approved rubric: Disposable structural evidence rubric \/ version 1/).waitFor();
  await f.dialog.getByRole('button',{name:'Scores',exact:true}).click();
}
for(const entry of ['direct','generic','native'])test(`Confidence rubric ${entry} entry has no sample score, trend or fake approvals`,async()=>{
  const f=await confidenceFixture(entry);try{
    await f.dialog.getByText('No project rubric has been approved. No sample score or sprint trend is substituted.',{exact:true}).waitFor();
    assert.doesNotMatch(await f.dialog.innerText(),/87%|Sprint 18|3 stories missing security|18\/20|GDPR classification|Dimensions Passing/);
    assert.equal(await f.dialog.getByRole('button',{name:'Record current evaluation',exact:true}).isEnabled(),false);
    await f.dialog.getByRole('button',{name:'Recorded evaluations',exact:true}).click();
    await f.dialog.getByText('No evaluations have been recorded in this project.',{exact:true}).waitFor();
    assert.equal(f.state.calls.filter(call=>call.method==='POST'&&!call.path.endsWith('/cards/live')).length,0);
  }finally{await f.context.close();}
});
test('Confidence rubric saves a version and real-count evaluation, survives refresh and retains recorded history',async()=>{
  const f=await confidenceFixture();try{
    await approveConfidence(f);await f.dialog.getByText(/50\/100 \/ preview only, not saved/).waitFor();
    await f.dialog.getByRole('button',{name:'Record current evaluation',exact:true}).click();
    await f.dialog.getByText(/50\/100 \/ Current source fingerprint/).waitFor();
    await f.dialog.getByRole('button',{name:'Refresh confidence evidence',exact:true}).click();
    await f.dialog.getByText(/50\/100 \/ Current source fingerprint/).waitFor();
    await f.dialog.getByRole('button',{name:'Recorded evaluations',exact:true}).click();
    await f.dialog.getByRole('heading',{name:/Rubric version 1/}).waitFor();assert.equal(f.state.rows.length,1);
    assert.match(await f.dialog.innerText(),/Requirements with non-empty acceptance criteria: 1\/2 \/ weight 50/);
  }finally{await f.context.close();}
});
test('Confidence rubric cannot renormalize missing security inputs or label a stale evaluation as current',async()=>{
  const f=await confidenceFixture();try{
    await approveConfidence(f,true);await f.dialog.getByText(/N\/A \/ preview only/).waitFor();
    await f.dialog.getByRole('button',{name:'Record current evaluation',exact:true}).click();
    await f.dialog.getByText(/N\/A \/ Current source fingerprint/).waitFor();
    f.state.mode='stale';await f.dialog.getByRole('button',{name:'Refresh confidence evidence',exact:true}).click();
    await f.dialog.getByText(/N\/A \/ Stale evidence or superseded rubric/).waitFor();
  }finally{await f.context.close();}
});
for(const mode of ['foreign','invented','error'])test(`Confidence rubric rejects ${mode} overview without displaying a score`,async()=>{
  const f=await confidenceFixture('direct',mode);try{
    await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Current input preview',exact:true}).count(),0);
    assert.doesNotMatch(await f.dialog.innerText(),/87\/100|50\/100|PASS/);
  }finally{await f.context.close();}
});
test('Confidence rubric read-only roles and workspace scope expose no mutation controls',async()=>{
  const f=await confidenceFixture('direct','read-only');try{
    await f.dialog.getByText(/Your actual workspace role can read evidence/).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Record current evaluation',exact:true}).count(),0);
    await f.page.getByRole('button',{name:'Select confidence workspace',exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});
    await f.open();await f.dialog.getByText('Select a project. Different rubrics cannot be averaged.',{exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Approve rubric version',exact:true}).count(),0);
  }finally{await f.context.close();}
});
test('Confidence rubric mismatched save is rejected and refresh verifies the saved outcome',async()=>{
  const f=await confidenceFixture();try{
    await approveConfidence(f);f.state.mode='wrong-save';await f.dialog.getByRole('button',{name:'Record current evaluation',exact:true}).click();
    await f.dialog.getByRole('alert').waitFor();assert.match(await f.dialog.getByRole('alert').innerText(),/did not match/);
    f.state.mode='ready';await f.dialog.getByRole('button',{name:'Refresh confidence evidence',exact:true}).click();await f.dialog.getByText(/50\/100 \/ Current source fingerprint/).waitFor();
  }finally{await f.context.close();}
});
for(const operation of ['read','write'])for(const boundary of ['project B','persona','subject','authentication','environment','sign out'])test(`Confidence rubric pending ${operation} does not enter a new ${boundary} context`,async()=>{
  const f=await confidenceFixture();try{
    await approveConfidence(f);let start;const started=new Promise(resolve=>start=resolve);f.state.started=start;
    if(operation==='read'){f.state.holdRead=true;await f.dialog.getByRole('button',{name:'Refresh confidence evidence',exact:true}).click();}
    else{f.state.holdWrite=true;await f.dialog.getByRole('button',{name:'Record current evaluation',exact:true}).click();}
    await started;
    const label=boundary==='project B'?'Select confidence project B':boundary==='sign out'?'Confidence sign out':`Change confidence ${boundary}`;
    await f.page.getByRole('button',{name:label,exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});
    f.state.holdRead=false;f.state.holdWrite=false;f.state.releaseRead?.();f.state.releaseWrite?.();
    assert.equal(await f.page.getByRole('dialog',{name:'Confidence Scoring',exact:true}).count(),0);
    assert.ok(f.state.calls.filter(call=>call.path.includes('/confidence/')&&call.method==='POST').every(call=>call.path.includes('/browser-fixture/')));
    if(boundary==='project B'){
      await f.open();await f.dialog.getByText('No project rubric has been approved. No sample score or sprint trend is substituted.',{exact:true}).waitFor();
      assert.doesNotMatch(await f.dialog.innerText(),/50\/100|Recorded manager/);
    }
  }finally{f.state.releaseRead?.();f.state.releaseWrite?.();await f.context.close();}
});

test('Confidence rubric rejects nested foreign rubrics and evaluation history',async()=>{
  const f=await confidenceFixture();try{
    await approveConfidence(f);await f.dialog.getByRole('button',{name:'Record current evaluation',exact:true}).click();await f.dialog.getByText(/50\/100 \/ Current source fingerprint/).waitFor();
    f.state.mode='foreign-history';await f.dialog.getByRole('button',{name:'Recorded evaluations',exact:true}).click();await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('article').count(),0);
    f.state.mode='wrong-rubric';await f.dialog.getByRole('button',{name:'Refresh confidence evidence',exact:true}).click();await f.dialog.getByRole('alert').waitFor();assert.equal(await f.dialog.getByRole('heading',{name:'Current input preview',exact:true}).count(),0);
  }finally{await f.context.close();}
});
test('Confidence rubric recorded history pages beyond fifty observations without dropping old versions',async()=>{
  const f=await confidenceFixture();try{
    await approveConfidence(f);await f.dialog.getByRole('button',{name:'Record current evaluation',exact:true}).click();await f.dialog.getByText(/50\/100 \/ Current source fingerprint/).waitFor();
    const base=f.state.rows[0];f.state.rows=Array.from({length:52},(_,i)=>({...base,id:`history-${i}`,created_at:`2026-10-25T13:${String(i).padStart(2,'0')}:00Z`}));
    await f.dialog.getByRole('button',{name:'Recorded evaluations',exact:true}).click();await f.dialog.getByRole('button',{name:'Older evaluations',exact:true}).waitFor();
    assert.equal(await f.dialog.getByRole('article').count(),50);await f.dialog.getByRole('button',{name:'Older evaluations',exact:true}).click();
    await f.dialog.getByRole('heading',{name:'Rubric version 1 / 2026-10-25T13:00:00Z',exact:true}).waitFor();assert.equal(await f.dialog.getByRole('article').count(),52);
  }finally{await f.context.close();}
});

test('QA handoff Release Manager has a visible queue entry in the permitted Release view',async()=>{
  const f=await handoffFixture('release');try{
    await f.dialog.getByRole('heading',{name:'Request QA handoff review',exact:true}).waitFor();
    assert.equal(await f.page.getByRole('button',{name:'QA handoff reviews',exact:true}).getAttribute('data-api-live-action'),'true');
    await f.dialog.getByRole('button',{name:'Close QA handoff reviews',exact:true}).click();
    await f.dialog.waitFor({state:'detached'});await f.open();await f.dialog.getByRole('heading',{name:'Request QA handoff review',exact:true}).waitFor();
  }finally{await f.context.close();}
});
test('QA handoff Release Manager can request and independently acknowledge current mapped evidence',async()=>{
  const f=await handoffFixture('release');try{
    await requestHandoff(f);await f.page.getByRole('button',{name:'Become handoff reviewer',exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});
    await f.open();await f.dialog.getByRole('button',{name:'accept review E2E-1',exact:true}).waitFor();
    await changeHandoff(f,'accept');await f.dialog.getByText(/accepted \/ version 2/).waitFor();
    assert.equal(f.state.rows[0].status,'accepted');assert.equal(f.state.events.length,2);
  }finally{await f.context.close();}
});
test('QA handoff Release entry keeps workspace history read-only',async()=>{
  const f=await handoffFixture('release');try{
    await f.dialog.getByRole('heading',{name:'Request QA handoff review',exact:true}).waitFor();
    await f.page.getByRole('button',{name:'Select handoff workspace',exact:true}).evaluate(el=>el.click());await f.dialog.waitFor({state:'detached'});
    await f.open();await f.dialog.getByText(/Workspace view is read-only/).waitFor();
    assert.equal(await f.dialog.getByRole('button',{name:'Request review',exact:true}).count(),0);
  }finally{await f.context.close();}
});

test('UAT sign-off card opens scoped sessions, handles failure, and closes on project change', async () => {
  const context = await browser.newContext(); context.setDefaultTimeout(5000);
  const page = await context.newPage();
  const state = { mode: 'ready', calls: [] };
  await context.route('**/api/**', async route => {
    const request = route.request(), url = new URL(request.url());
    state.calls.push({ method: request.method(), path: url.pathname });
    if (url.pathname.endsWith('/cards/live')) {
      const body = request.postDataJSON();
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:body.card_instances.map(instance => ({
        id:instance.id,card_instance_id:instance.id,title:instance.title,metric:{value:'N/A',label:'recorded sign-offs'},
        description:'Saved UAT sign-offs',provenance:{project_id:body.project_id,workspace_id:body.workspace_id},
      }))}});
    }
    if (url.pathname.endsWith('/uat/members')) return route.fulfill({json:{can_manage:false,members:[]}});
    if (url.pathname.endsWith('/uat/sessions')) {
      if (state.mode === 'failed') return route.fulfill({status:503,json:{detail:'UAT service unavailable'}});
      return route.fulfill({json:state.mode === 'empty' ? [] : [{id:'session-a',title:'Saved test session',status:'active',due_on:null,assignment_count:0,execution_complete_count:0,signoff_count:0,can_manage:false,assignments:[]}]});
    }
    return route.fulfill({json:{actions:[],assignees:[]}});
  });
  try {
    await page.goto(`${origin}/?view=quality&role=QA%20Engineer`);
    const article=page.getByRole('article').filter({has:page.locator('.card-title').getByText('UAT Sign-off Status',{exact:true})});
    await article.getByRole('button',{name:'Review UAT sessions',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'User Acceptance Testing'});
    await dialog.getByText('Saved test session',{exact:true}).waitFor();
    assert.equal(await article.getByRole('button',{name:'Send Reminder',exact:true}).count(),0);
    await page.getByRole('button',{name:'Select Project B',exact:true}).evaluate(el=>el.click());
    await dialog.waitFor({state:'detached'});
    state.mode='failed';
    await article.getByRole('button',{name:'Review UAT sessions',exact:true}).click();
    await dialog.getByRole('alert').getByText('UAT service unavailable',{exact:true}).waitFor();
    assert.equal(await dialog.getByText('No persisted UAT sessions exist for this project yet.').count(),0);
    assert.equal(await dialog.getByText('Active sessions',{exact:true}).count(),0);
    assert.ok(state.calls.some(call=>call.path==='/api/projects/browser-fixture/uat/sessions'));
    assert.ok(state.calls.some(call=>call.path==='/api/projects/project-b/uat/sessions'));
    assert.ok(state.calls.every(call=>call.method==='GET'||call.path==='/api/cards/live'));
  } finally {await context.close();}
});

for (const role of ['QA Engineer', 'QA Lead']) test(`${role} Sprint QA Gate opens scoped real evidence controls`, async () => {
  const context=await browser.newContext(); context.setDefaultTimeout(5000);
  const page=await context.newPage(), state={calls:[], mode:'current'};
  await context.route('**/api/**', async route => {
    const request=route.request(), url=new URL(request.url());
    state.calls.push({method:request.method(),path:url.pathname});
    if (url.pathname.endsWith('/cards/live')) {
      const body=request.postDataJSON();
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:body.card_instances.map(row=>({
        id:row.id,card_instance_id:row.id,title:row.title,metric:{value:'N/A',label:'sprint QA gate'},
        description:'Sprint-specific evidence is incomplete.',status_line:'Sprint context only',
        details:row.title==='Sprint QA Gate'?[{label:'Current sprint',value:'Azure DevOps · Iteration 2'}]:[],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id},
      }))}});
    }
    if (url.pathname.endsWith('/sprint-qa-policies')) {
      if (state.mode==='error') return route.fulfill({status:503,json:{detail:'Sprint evidence unavailable'}});
      const project=url.pathname.split('/')[3];
      return route.fulfill({json:{project_id:project,can_manage:false,sprints:state.mode==='current'?[{id:'sprint-2',name:'Iteration 2',provider:'azure_devops',observed_at:'2026-11-15T00:00:00Z',fingerprint:'a'.repeat(64)}]:[],policies:[],sprint_reason:state.mode==='empty'?'No current sprint is available.':null,sprints_truncated:false,policies_truncated:false}});
    }
    return route.fulfill({json:{actions:[],assignees:[]}});
  });
  try {
    await page.goto(`${origin}/?view=quality&role=${encodeURIComponent(role)}`);
    const card=page.getByRole('article').filter({has:page.locator('.card-title').getByText('Sprint QA Gate',{exact:true})});
    await card.getByText('Azure DevOps · Iteration 2',{exact:true}).waitFor();
    assert.equal(await card.getByRole('button',{name:'Fix Gaps',exact:true}).count(),0);
    await card.getByRole('button',{name:'Review sprint QA evidence',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'Sprint QA gate'});
    await dialog.getByRole('option',{name:'azure_devops · Iteration 2'}).waitFor({state:'attached'});
    await dialog.getByLabel('Current sprint').selectOption('sprint-2');
    await dialog.getByText('Only a QA Lead or workspace Admin can save these settings.').waitFor();
    assert.equal(await dialog.getByRole('button',{name:'Save criteria'}).count(),0);
    await page.getByRole('button',{name:'Select Project B',exact:true}).evaluate(el=>el.click());
    await dialog.waitFor({state:'detached'});
    state.mode='empty';
    await card.getByRole('button',{name:'Review sprint QA evidence',exact:true}).click();
    await dialog.getByText('No current sprint is available.',{exact:true}).waitFor();
    assert.equal(await dialog.getByRole('option',{name:'azure_devops · Iteration 2'}).count(),0);
    await dialog.getByRole('button',{name:'Close',exact:true}).click();
    state.mode='error';
    await card.getByRole('button',{name:'Review sprint QA evidence',exact:true}).click();
    await dialog.getByRole('alert').getByText('Sprint evidence unavailable',{exact:false}).waitFor();
    assert.ok(state.calls.some(c=>c.path==='/api/projects/browser-fixture/sprint-qa-policies'));
    assert.ok(state.calls.some(c=>c.path==='/api/projects/project-b/sprint-qa-policies'));
    assert.ok(state.calls.every(c=>c.method==='GET'||c.path==='/api/cards/live'));
  } finally {await context.close();}
});

test('BDD execution card uploads scoped Cucumber reports and shows saved outcomes', async () => {
  const context=await browser.newContext(); context.setDefaultTimeout(5000);
  const page=await context.newPage(), state={mode:'missing',calls:[],releaseUpload:null,uploadStarted:null};
  await context.route('**/api/**', async route => {
    const request=route.request(), url=new URL(request.url()); state.calls.push({method:request.method(),path:url.pathname});
    if (url.pathname.endsWith('/cards/live')) {
      const body=request.postDataJSON(),mode=state.mode;
      return route.fulfill({json:{project_id:body.project_id,workspace_id:body.workspace_id,cards:body.card_instances.map(row=>({
        id:row.id,card_instance_id:row.id,title:row.title,metric:{value:row.title==='BDD Execution Status' && mode==='saved'?'FAILED':'N/A',label:'Cucumber run status'},
        description:mode==='saved'?'Latest completed Cucumber execution.':'Upload a complete Cucumber report.',
        details:row.title==='BDD Execution Status'&&mode==='saved'?[{label:'Passed / total scenarios',value:'1 / 2'},{label:'Failed scenarios',value:'1'}]:[],
        provenance:{project_id:body.project_id,workspace_id:body.workspace_id,source:'latest_cucumber_messages_report'},
      }))}}).catch(()=>{});
    }
    if (request.method()==='POST' && url.pathname.endsWith('/evidence')) {
      const data=request.postDataBuffer().toString();
      assert.match(data,/cucumber_messages/); assert.match(data,/execution.ndjson/);
      if(state.mode==='reject') return route.fulfill({status:422,json:{detail:'Invalid Cucumber report.'}});
      if(state.mode==='hold'){state.uploadStarted?.(); await new Promise(resolve=>{state.releaseUpload=resolve;});}
      state.mode='saved';return route.fulfill({json:{id:'artifact-a',format:'cucumber_messages',duplicate:false}}).catch(()=>{});
    }
    return route.fulfill({json:{actions:[],assignees:[]}});
  });
  try {
    await page.goto(`${origin}/?view=quality&role=QA%20Engineer`);
    const card=page.getByRole('article').filter({has:page.locator('.card-title').getByText('BDD Execution Status',{exact:true})});
    await card.getByRole('button',{name:'Review BDD execution',exact:true}).click();
    const dialog=page.getByRole('dialog',{name:'BDD execution evidence'});
    await dialog.getByText('Upload a complete Cucumber report.',{exact:true}).waitFor();
    assert.equal(await card.getByRole('button',{name:'Generate',exact:true}).count(),0);
    await dialog.getByLabel('Cucumber Messages report').setInputFiles({name:'execution.ndjson',mimeType:'application/x-ndjson',buffer:Buffer.from('{}\n')});
    state.mode='reject'; await dialog.getByRole('button',{name:'Upload report'}).click();
    await dialog.getByRole('alert').getByText('Invalid Cucumber report.',{exact:true}).waitFor();
    state.mode='missing'; await dialog.getByRole('button',{name:'Upload report'}).click();
    await dialog.getByText('Report saved. Refreshing evidence.',{exact:true}).waitFor();
    await dialog.getByRole('heading',{name:'FAILED Cucumber run status',exact:true}).waitFor();
    await dialog.getByRole('cell',{name:'1 / 2',exact:true}).waitFor();
    assert.ok(state.calls.some(c=>c.method==='POST'&&c.path==='/api/projects/browser-fixture/evidence'));
    await dialog.getByLabel('Cucumber Messages report').setInputFiles({name:'execution.ndjson',mimeType:'application/x-ndjson',buffer:Buffer.from('{}\n')});
    state.mode='hold'; const started=new Promise(resolve=>{state.uploadStarted=resolve;});
    await dialog.getByRole('button',{name:'Upload report'}).click(); await started;
    await page.getByRole('button',{name:'Select Project B',exact:true}).evaluate(el=>el.click());
    await dialog.waitFor({state:'detached'}); state.releaseUpload();
    assert.equal(state.calls.filter(c=>c.method==='POST'&&c.path==='/api/projects/project-b/evidence').length,0);
  } finally {await context.close();}
});
