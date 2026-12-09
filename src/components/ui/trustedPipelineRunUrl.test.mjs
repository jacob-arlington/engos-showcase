import test from 'node:test';
import assert from 'node:assert/strict';
import {trustedPipelineRunUrl} from './trustedPipelineRunUrl.ts';

test('pipeline links require the exact provider, selected resource, and run',()=>{
  const cases=[
    {id:'42',provider:'github_actions',source_resource:'example/repo',url:'https://github.com/example/repo/actions/runs/42'},
    {id:'42',provider:'gitlab_ci',source_resource:'group/sub/repo',url:'https://gitlab.com/group/sub/repo/-/pipelines/42'},
    {id:'42',provider:'azure_pipelines',source_resource:'org/My Project',url:'https://dev.azure.com/org/My%20Project/_build/results?buildId=42&view=results'},
  ];
  for(const row of cases){assert.ok(trustedPipelineRunUrl(row));assert.equal(trustedPipelineRunUrl({...row,id:'43'}),null);assert.equal(trustedPipelineRunUrl({...row,source_resource:'other/repo'}),null);assert.equal(trustedPipelineRunUrl({...row,url:row.url.replace('https://','https://attacker.example@')}),null);assert.equal(trustedPipelineRunUrl({...row,url:`${row.url}#fragment`}),null);}
  assert.equal(trustedPipelineRunUrl({...cases[0],url:'https://github.com.evil.example/example/repo/actions/runs/42'}),null);
  assert.equal(trustedPipelineRunUrl({...cases[2],url:'https://dev.azure.com/org/My%20Project/_build/results?buildId=42&token=secret'}),null);
});
