export function trustedWorkItemUrl(item: { key: string; provider: string; url: string | null; issue_iid?: string | null; project_url?: string | null }): string | null {
  if (!item.url) return null;
  try {
    const url = new URL(item.url);
    const host = url.hostname.toLowerCase();
    const path = decodeURIComponent(url.pathname).replace(/\/+$/, '').toLowerCase();
    let gitlabMatch = false;
    if (item.provider === 'gitlab' && item.project_url && item.issue_iid && /^[1-9]\d{0,19}$/.test(item.issue_iid) && item.key === `#${item.issue_iid}`) {
      const project = new URL(item.project_url);
      const projectPath = decodeURIComponent(project.pathname).replace(/\/+$/, '').toLowerCase();
      const segments = projectPath.slice(1).split('/');
      gitlabMatch = project.protocol === 'https:' && project.hostname.toLowerCase() === 'gitlab.com'
        && !project.username && !project.password && (!project.port || project.port === '443') && !project.search && !project.hash
        && segments.length >= 2 && segments.every(part => /^[a-z0-9_.-]+$/.test(part) && part !== '.' && part !== '..')
        && host === 'gitlab.com' && [ `${projectPath}/-/issues/${item.issue_iid}`, `${projectPath}/-/work_items/${item.issue_iid}` ].includes(path);
    }
    const matchesItem = item.provider === 'jira' ? host.endsWith('.atlassian.net') && /^[a-z][a-z0-9_]*-\d+$/i.test(item.key) && path === `/browse/${item.key}`.toLowerCase()
      : item.provider === 'azure_devops' ? (host === 'dev.azure.com' || host.endsWith('.visualstudio.com')) && /^\d+$/.test(item.key) && path.endsWith(`/_workitems/edit/${item.key}`) : gitlabMatch;
    return matchesItem && url.protocol === 'https:' && !url.username && !url.password && (!url.port || url.port === '443') && !url.search && !url.hash ? url.href : null;
  } catch { return null; }
}
