import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';

const report=JSON.parse(await readFile(process.argv[2]||'test-results/rendered-catalog-audit/rendered-catalog.json','utf8'));
const titles=row=>row.cards.map(card=>card.title).filter(title=>title!==row.role);
const admins=report.rows.filter(row=>row.role==='Admin');
assert.equal(admins.length,63,'All seven templates and nine Admin routes must be rendered');
for(const admin of admins){
  const peer=report.rows.find(row=>row.role==='Super Admin'&&row.project===admin.project&&row.view===admin.view);
  assert.ok(peer,`Missing Super Admin ${admin.project}/${admin.view}`);
  assert.deepEqual(titles(peer),titles(admin),`Super Admin oversight catalog differs: ${admin.project}/${admin.view}`);
  assert.deepEqual(peer.cards.filter(card=>card.title!==peer.role).map(card=>card.buttons),admin.cards.filter(card=>card.title!==admin.role).map(card=>card.buttons),`Super Admin visible actions differ: ${admin.project}/${admin.view}`);
}
console.log('Admin and Super Admin rendered catalog parity passed across 63 route/template pairs.');
