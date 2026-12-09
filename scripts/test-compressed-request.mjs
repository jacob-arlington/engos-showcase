import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import test from 'node:test';

// Separate processes expose uncaught decoder errors without crashing the test runner.
const probe = `
import express from 'express';
import { request } from 'node:http';
import { gzipSync, deflateSync } from 'node:zlib';
import { setTimeout } from 'node:timers/promises';
const mode = process.argv[1];
const app = express();
app.use(express.json());
app.post('/', (req, res) => res.json(req.body));
app.get('/health', (req, res) => res.send('alive'));
const server = app.listen(0, '127.0.0.1');
await new Promise(resolve => server.once('listening', resolve));
const port = server.address().port;
try {
  const json = Buffer.from(JSON.stringify({ probe: 'disposable local regression' }));
  const compressed = mode === 'deflate' ? deflateSync(json) : gzipSync(json);
  const body = mode === 'trailing' ? Buffer.concat([compressed, Buffer.from([0]), Buffer.alloc(128 * 1024, 88)]) : compressed;
  const response = await new Promise((resolve, reject) => {
    const req = request({host:'127.0.0.1', port, method:'POST', path:'/', agent:false,
      headers:{'Content-Type':'application/json', 'Content-Encoding':mode === 'deflate' ? 'deflate' : 'gzip', 'Content-Length':body.length}}, res => {
      let text=''; res.setEncoding('utf8'); res.on('data', chunk => text += chunk);
      res.on('error', reject); res.on('end', () => resolve({status:res.statusCode, text}));
    });
    req.on('error', reject); req.setTimeout(3000, () => req.destroy(new Error('request timed out'))); req.end(body);
  });
  if(response.status !== 200 || response.text !== json.toString()) throw new Error('Compressed payload was not preserved');
  // Trailing bytes can reach the finished decoder after the first response has ended.
  await setTimeout(250);
  const health = await fetch('http://127.0.0.1:' + port + '/health');
  if(await health.text() !== 'alive') throw new Error('Server did not survive the request');
} finally { server.closeAllConnections(); await new Promise(resolve => server.close(resolve)); }
`;

for (const mode of ['gzip', 'deflate', 'trailing']) {
  test(`Express survives ${mode} compressed JSON and preserves the payload`, { timeout: 10000 }, () => {
    const result = spawnSync(process.execPath, ['--input-type=module', '-e', probe, mode], { encoding: 'utf8', timeout: 8000 });
    assert.ifError(result.error);
    assert.equal(result.status, 0, result.stderr || `child terminated by ${result.signal}`);
  });
}

test('Production build does not install or update dependencies after the locked install', () => {
  const { scripts } = JSON.parse(readFileSync('package.json', 'utf8'));
  assert.doesNotMatch(scripts.build, /\bnpm\s+(?:install|update|ci)\b/);
});
