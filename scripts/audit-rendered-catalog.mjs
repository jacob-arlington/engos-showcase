import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile,mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
import {pathToFileURL} from 'node:url';
import ts from 'typescript';
import {apiCardContract,parseCardContracts,renderedCardContract} from './rendered-card-contracts.mjs';
const {chromium}=await import(process.env.ENGOS_PLAYWRIGHT_MODULE?pathToFileURL(process.env.ENGOS_PLAYWRIGHT_MODULE).href:'playwright');
const output=resolve(process.env.ENGOS_CATALOG_AUDIT_OUTPUT||'test-results/rendered-catalog-audit');await mkdir(output,{recursive:true});
async function objectExport(file,name){
  const source=ts.createSourceFile(file,await readFile(file,'utf8'),ts.ScriptTarget.Latest,true);let result;
  const visit=node=>{if(ts.isVariableDeclaration(node)&&node.name.getText(source)===name){let value=node.initializer;while(ts.isAsExpression(value)||ts.isSatisfiesExpression(value))value=value.expression;assert.ok(ts.isObjectLiteralExpression(value));result=value;}ts.forEachChild(node,visit);};visit(source);assert.ok(result);return result;
}
const roles=await objectExport('src/data/views.ts','ROLE_ALLOWED_VIEWS');
const allowed=Object.fromEntries(roles.properties.map(p=>[p.name.text,p.initializer.elements.map(e=>e.text)]));assert.equal(Object.keys(allowed).length,11);
const metadata=await objectExport('src/data/projectMeta.ts','PROJECT_META');
const projects=['All Projects',...metadata.properties.map(p=>p.initializer.properties.find(item=>item.name.getText()==='name').initializer.text)];assert.equal(projects.length,7);
const catalogSource=await readFile('src/data/cardTitleCatalog.ts','utf8');
const catalog=JSON.parse(catalogSource.split('= ',2)[1].split(' as const;')[0]);assert.equal(catalog.length,318);
const contracts=parseCardContracts(await readFile('backend/app/project_card_metrics.py','utf8'));
const server=createServer(async(req,res)=>{
  const path=new URL(req.url,'http://fixture').pathname,file=path==='/'?'index.html':path.slice(1);
  if(!/^(index\.html|assets\/[\w.-]+)$/.test(file)){res.writeHead(404).end();return;}
  try{const data=await readFile(resolve('test-results/integration-browser-app',file));res.setHeader('Content-Type',file.endsWith('.js')?'text/javascript':file.endsWith('.css')?'text/css':'text/html');res.end(data);}catch{res.writeHead(404).end();}
});await new Promise(done=>server.listen(0,'127.0.0.1',done));const origin=`http://127.0.0.1:${server.address().port}`;
const browser=await chromium.launch({headless:true,executablePath:process.env.ENGOS_BROWSER_EXECUTABLE});
const rows=[],failures=[],unseededMetrics=[],missingRequests=[],contractFailures=[],renderedTitles=new Set(),blockedExternal=new Map();let outwardRequests=0,writes=0;
const matrix=projects.flatMap(project=>Object.entries(allowed).flatMap(([role,views])=>views.map(view=>({project,role,view}))));
const cases=process.env.ENGOS_CATALOG_AUDIT_LIMIT?matrix.slice(0,Number(process.env.ENGOS_CATALOG_AUDIT_LIMIT)):matrix;
try{
  for(const item of cases){
    const context=await browser.newContext(),page=await context.newPage();page.setDefaultTimeout(6000);
    const requests=[],errors=[],unknownReads=new Set();page.on('pageerror',error=>errors.push(error.message));
    await context.route('**/*',async route=>{
      const req=route.request(),url=new URL(req.url());
      if(url.origin!==origin){outwardRequests++;const resource={origin:url.origin,path:url.pathname,type:req.resourceType()};blockedExternal.set(JSON.stringify(resource),resource);return route.abort();}
      if(!url.pathname.startsWith('/api/'))return route.continue();
      const path=url.pathname;
      if(path==='/api/onboarding/workspaces')return route.fulfill({json:{workspaces:[{id:'catalog-workspace',name:'Catalog workspace',role:item.role,projects:[{id:'catalog-project',slug:'catalog-project',name:item.project,workspace_id:'catalog-workspace'}]}]}});
      if(path==='/api/cards/live'){
        const body=req.postDataJSON();requests.push(body);
        return route.fulfill({json:{project_id:body.project_id??null,workspace_id:body.workspace_id??null,cards:(body.card_instances||[]).map(row=>({...row,card_instance_id:row.id,
          metric:{value:'N/A',label:'No measurement supplied by inventory fixture'},details:[],description:'Inventory-only empty response; no measurement injected.',status_line:'No source measurement supplied',
          provenance:{project_id:body.project_id??null,workspace_id:body.workspace_id??null,reason:'Inventory-only empty response; not live-data verification.'}}))}});
      }
      if(req.method()!=='GET'){writes++;return route.fulfill({status:503,json:{detail:'Inventory fixture forbids writes'}});}
      if(path==='/api/ri/sessions')return route.fulfill({json:[]});
      if(path==='/api/integration-catalog')return route.fulfill({json:{providers:[]}});
      if(path.endsWith('/integrations'))return route.fulfill({json:{connections:[]}});
      unknownReads.add(path);return route.fulfill({status:503,json:{detail:'No response contract supplied by inventory fixture'}});
    });
    try{
      const query=new URLSearchParams({view:'catalog-audit',role:item.role,section:item.view,'project-name':item.project});
      const hash=item.project==='All Projects'?`#/${item.view}`:item.view==='projectsettings'? '#/dashboard/catalog-project/settings':item.view==='projectlibrary'?'#/dashboard/catalog-project/library':`#/${item.view}/catalog-project`;
      await page.goto(`${origin}/?${query}${hash}`);
      await page.getByLabel('Rendered catalog scope').filter({hasText:'"ready":true'}).waitFor();
      await page.waitForFunction(({project,role,view})=>{const value=JSON.parse(document.querySelector('[aria-label="Rendered catalog scope"]').textContent);return value.project===project&&value.role===role&&value.view===view;},item);
      if(!['projectsettings','projectlibrary'].includes(item.view))await page.locator('.api-seed-status').filter({hasText:/mapped API data|mapped source-health data/}).waitFor();
      // Lazy card modules resolve before this fixture mounts the actual app shell.
      // Two matching frames avoid recording the intermediate target scan.
      await page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(done))));
      const cards=await page.locator('.view-content').evaluate(root=>Array.from(root.querySelectorAll('article.card')).filter(card=>card.getBoundingClientRect().width>0&&card.getBoundingClientRect().height>0).map(card=>({
        title:card.querySelector('.card-title')?.textContent.trim()||'',id:card.dataset.cardId||null,seeded:!!card.closest('.api-seed-surface'),
        metrics:Array.from(card.querySelectorAll('.metric-main')).map(el=>el.textContent.trim()),
        buttons:Array.from(card.querySelectorAll('button')).filter(el=>el.getBoundingClientRect().width>0).map(el=>({label:el.getAttribute('aria-label')||el.getAttribute('title')||el.textContent.trim(),disabled:el.disabled}))
      })));
      const requested=new Set(requests.flatMap(r=>[...(r.card_titles||[]),...(r.card_instances||[]).map(card=>card.title)]));
      for(const title of requested)try{apiCardContract(title,contracts);}catch(error){contractFailures.push({...item,title,stage:'requested',error:String(error)});}
      for(const card of cards){if(card.title)renderedTitles.add(card.title);
        try{card.contract=renderedCardContract(card,item,contracts);}catch(error){contractFailures.push({...item,title:card.title,seeded:card.seeded,stage:'rendered',error:String(error)});}
        if(card.seeded&&card.title&&!requested.has(card.title))missingRequests.push({...item,title:card.title});
        for(const value of card.metrics)if(card.seeded&&value&&!value.startsWith('N/A'))unseededMetrics.push({...item,title:card.title,value});
      }
      rows.push({...item,cards,request_count:requests.length,requested_titles:[...requested],unknown_reads:[...unknownReads],errors});
      if(item.project==='All Projects'&&item.role==='Super Admin'&&['dashboard','intelligence','insights'].includes(item.view))await page.screenshot({path:resolve(output,`super-admin-${item.view}.png`),fullPage:true});
      if(errors.length)failures.push({...item,errors});
    }catch(error){failures.push({...item,error:String(error)});await page.screenshot({path:resolve(output,`failure-${rows.length}-${failures.length}.png`)});}
    finally{await context.close();}
    if((rows.length+failures.length)%25===0)console.log(`Observed ${rows.length} rendered cases; ${failures.length} failures`);
  }
}finally{await browser.close();await new Promise(done=>server.close(done));}
const report={generated_at:new Date().toISOString(),role_count:Object.keys(allowed).length,project_template_count:projects.length,expected_cases:cases.length,observed_cases:rows.length,
  unique_rendered_titles:[...renderedTitles].sort(),catalog_titles_not_rendered:catalog.filter(title=>!renderedTitles.has(title)),rendered_titles_outside_generated_catalog:[...renderedTitles].filter(title=>!catalog.includes(title)).sort(),
  failures,missing_requests:missingRequests,contract_failures:contractFailures,non_unavailable_metrics_in_empty_fixture:unseededMetrics,full_matrix_cases:matrix.length,blocked_external_resources:[...blockedExternal.values()],outward_requests_attempted:outwardRequests,writes_attempted:writes,rows,
  limits:['Actual app shell, allowed persona routes and source template layouts; all data responses are isolated empty fixtures.','Contract registration, title/request parity and visible action inventory are not live metric/import verification.','Unknown read endpoints return explicit 503, not invented records. No actions are submitted or external services contacted.']};
await writeFile(resolve(output,'rendered-catalog.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify({cases:cases.length,observed:rows.length,failures:failures.length,titles:renderedTitles.size,missing_requests:missingRequests.length,contract_failures:contractFailures.length,non_unavailable_metrics:unseededMetrics.length,outwardRequests,writes}));
assert.equal(rows.length,cases.length);assert.deepEqual(failures,[]);assert.deepEqual(missingRequests,[]);assert.deepEqual(contractFailures,[]);assert.deepEqual(unseededMetrics,[]);assert.equal(writes,0);
// The global font import is deliberately aborted in this offline fixture.
assert.deepEqual([...blockedExternal.values()].filter(resource=>resource.origin!=='https://fonts.cdnfonts.com'||resource.path!=='/css/general-sans'||resource.type!=='stylesheet'),[]);
