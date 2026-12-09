export function trustedPipelineRunUrl(item: { id: string; provider: string; source_resource: string | null; url: string | null }): string | null {
  if (!item.url || !item.source_resource || !/^\d+$/.test(item.id) || /^0+$/.test(item.id)) return null;
  try {
    const url = new URL(item.url), identity = item.source_resource;
    const path = decodeURIComponent(url.pathname).replace(/\/+$/, '').toLowerCase();
    if (url.protocol !== 'https:' || url.username || url.password || (url.port && url.port !== '443') || url.hash) return null;
    if (identity.split('/').some(part => !part || part === '.' || part === '..' || part.includes('\\') || /[\x00-\x1f\x7f]/.test(part))) return null;
    if (item.provider === 'github_actions' && url.hostname === 'github.com' && !url.search
      && /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(identity) && path === `/${identity}/actions/runs/${item.id}`.toLowerCase()) return url.href;
    if (item.provider === 'gitlab_ci' && url.hostname === 'gitlab.com' && !url.search
      && path === `/${identity}/-/pipelines/${item.id}`.toLowerCase()) return url.href;
    const query = [...url.searchParams.entries()];
    if (item.provider === 'azure_pipelines' && url.hostname === 'dev.azure.com' && identity.split('/').length === 2
      && path === `/${identity}/_build/results`.toLowerCase() && (query.length === 1 || query.length === 2)
      && query[0][0] === 'buildId' && query[0][1] === item.id && (query.length === 1 || (query[1][0] === 'view' && query[1][1] === 'results'))) return url.href;
  } catch { /* Invalid URLs are not links. */ }
  return null;
}
