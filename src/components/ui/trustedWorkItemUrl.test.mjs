import { test } from 'node:test';
import assert from 'node:assert/strict';
import { trustedWorkItemUrl } from './trustedWorkItemUrl.ts';

test('only links to the exact work item on the expected provider', () => {
  const jira={key:'EGVT-2',provider:'jira',url:'https://example.atlassian.net/browse/EGVT-2'};
  const azure={key:'7',provider:'azure_devops',url:'https://dev.azure.com/org/project/_workitems/edit/7'};
  assert.equal(trustedWorkItemUrl(jira),jira.url);
  assert.equal(trustedWorkItemUrl(azure),azure.url);
  for (const url of ['http://example.atlassian.net/browse/EGVT-2','https://evil.example/browse/EGVT-2','https://example.atlassian.net/browse/EGVT-3','https://example.atlassian.net/browse/EGVT-2?token=x','https://user@example.atlassian.net/browse/EGVT-2','javascript:alert(1)']) {
    assert.equal(trustedWorkItemUrl({...jira,url}),null);
  }
  assert.equal(trustedWorkItemUrl({...azure,key:'8'}),null);
  assert.equal(trustedWorkItemUrl({...azure,provider:'testrail'}),null);
});

test('GitLab links require the selected project and project-local issue number', () => {
  const item = {provider:'gitlab', key:'#640283', issue_iid:'640283', project_url:'https://gitlab.com/gitlab-org/gitlab', url:'https://gitlab.com/gitlab-org/gitlab/-/work_items/640283'};
  assert.equal(trustedWorkItemUrl(item), item.url);
  assert.equal(trustedWorkItemUrl({...item,url:'https://gitlab.com/gitlab-org/gitlab/-/issues/640283'}), 'https://gitlab.com/gitlab-org/gitlab/-/issues/640283');
  for (const url of ['https://gitlab.com/other/gitlab/-/work_items/640283', 'https://gitlab.com/gitlab-org/gitlab/-/work_items/1', 'https://evil.example/gitlab-org/gitlab/-/work_items/640283', 'https://gitlab.com/gitlab-org/gitlab/-/work_items/640283?token=x']) assert.equal(trustedWorkItemUrl({...item,url}), null);
  assert.equal(trustedWorkItemUrl({...item, issue_iid:'1'}), null);
  assert.equal(trustedWorkItemUrl({...item, project_url:'https://evil.example/gitlab-org/gitlab'}), null);
  assert.equal(trustedWorkItemUrl({...item, project_url:null}), null);
});
