import React, { useEffect, useRef, useState } from 'react';
import { Network } from 'lucide-react';
import { ModalShell } from '../ui/ModalShell';
import type { SeedCard } from '../ui/ApiSeedSurface';
import './DependencyMapModal.css';

type PackageNode = NonNullable<SeedCard['dependency_analysis']>['projects'][number]['nodes'][number];
const packageLabel = (node: PackageNode) => `${node.group && !node.name.startsWith(`${node.group}/`) ? `${node.group}/` : ''}${node.name}${node.version ? `@${node.version}` : ''}`;

export const DependencyMapModal: React.FC<{
  card?: SeedCard; scopeName: string; loading: boolean; error?: string;
  initialMode: 'map' | 'impact'; onRefresh: () => void; onClose: () => void;
}> = ({ card, scopeName, loading, error, initialMode, onRefresh, onClose }) => {
  const dialog = useRef<HTMLDivElement>(null);
  const [mode, setMode] = useState(initialMode);
  const [projectId, setProjectId] = useState('');
  const [nodeId, setNodeId] = useState('');
  const [search, setSearch] = useState('');
  useEffect(() => {
    const previous = document.activeElement as HTMLElement | null;
    dialog.current?.focus();
    const keydown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.preventDefault(); onClose(); }
      if (event.key !== 'Tab') return;
      const controls = Array.from(dialog.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input, select, summary') ?? []);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.current)) {
        event.preventDefault(); last?.focus();
      } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialog.current)) {
        event.preventDefault(); first?.focus();
      }
    };
    document.addEventListener('keydown', keydown);
    return () => { document.removeEventListener('keydown', keydown); if (previous?.isConnected) previous.focus(); };
  }, [onClose]);
  const projects = card?.dependency_analysis?.projects ?? [];
  const graph = projects.find(item => item.id === projectId) ?? projects[0];
  const selected = graph?.nodes.find(node => node.id === nodeId) ?? graph?.nodes[0];
  const nodes = graph?.nodes ?? [];
  const byId = new Map(nodes.map(node => [node.id, node]));
  const edges = graph?.relationships_declared ? graph.edges.filter(edge => byId.has(edge.from) && byId.has(edge.to)) : [];
  const direct = selected ? edges.filter(edge => edge.from === selected.id).map(edge => byId.get(edge.to)!) : [];
  const usedBy = selected ? edges.filter(edge => edge.to === selected.id).map(edge => byId.get(edge.from)!) : [];
  const reverse = new Map<string, string[]>();
  for (const edge of edges) {
    const parents = reverse.get(edge.to) ?? [];
    parents.push(edge.from);
    reverse.set(edge.to, parents);
  }
  const visited = new Set(selected ? [selected.id] : []);
  const queue = selected ? [selected.id] : [];
  for (let index = 0; index < queue.length; index++) {
    for (const id of reverse.get(queue[index]) ?? []) if (!visited.has(id)) { visited.add(id); queue.push(id); }
  }
  const dependents = queue.slice(1).map(id => byId.get(id)!);
  const filtered = nodes.filter(node => `${packageLabel(node)} ${node.ecosystem}`.toLowerCase().includes(search.toLowerCase()));
  const nodeButtons = (items: PackageNode[]) => items.length ? <><ul className="dependency-packages">{items.slice(0, 100).map(node => <li key={node.id}>
    <button className="low-btn" onClick={() => setNodeId(node.id)}>{packageLabel(node)}</button>
  </li>)}</ul>{items.length > 100 && <p>Showing 100 of {items.length} packages; use package search to navigate others.</p>}</> : <p>No links found in this returned graph.</p>;
  const available = card && !card.metric.value.startsWith('N/A') && graph;
  return <div className="dependency-map" ref={dialog} role="dialog" aria-modal="true" aria-label="Dependency Map" tabIndex={-1} data-api-live-action="true">
    <ModalShell title="Dependency Map" icon={<Network size={18} />} tabs={[{ id: 'map', label: 'Explore Map' }, { id: 'impact', label: 'Impact Analysis' }]}
      activeTab={mode} onTabChange={tab => setMode(tab as 'map' | 'impact')} onClose={onClose}>
      <p>{scopeName} - imported package graph, not runtime topology</p>
      <button className="low-btn" onClick={onRefresh} disabled={loading}>Refresh evidence</button>
      {loading ? <p role="status">Loading current dependency evidence...</p> : error ? <p role="alert">{error}</p>
        : !available ? <p role="status">{card?.provenance?.reason || card?.description || 'No current dependency graph for this scope.'}</p>
        : <>
          <h3>{card.metric.value} {card.metric.label}</h3>
          <p>{card.description}</p>
          {card.status_line && <p>{card.status_line}</p>}
          {card.provenance?.workspace_id && <table className="dm-table"><caption>Workspace comparison and coverage</caption>
            <tbody>{card.details?.map((detail, index) => <tr key={index}><th scope="row">{detail.label}</th><td>{detail.value}</td></tr>)}</tbody>
          </table>}
          <label>Project graph <select aria-label="Project graph" value={graph.id} onChange={event => { setProjectId(event.target.value); setNodeId(''); setSearch(''); }}>
            {projects.map(project => <option key={project.id} value={project.id}>{project.name}</option>)}
          </select></label>
          <p>Source: {graph.source}</p>
          <p>{nodes.length} returned packages; {graph.relationships_declared ? `${edges.length} declared links` : 'relationship data not declared by the source'}</p>
          {(graph.nodes_truncated || graph.edges_truncated || card.dependency_analysis?.projects_truncated) && <p role="status">Bounded graph: some projects, packages or links are omitted. Counts and reachability below describe only this returned sample; no absence or completeness claim is made.</p>}
          <label>Find package <input aria-label="Find package" value={search} onChange={event => setSearch(event.target.value)} /></label>
          <p>Showing {Math.min(50, filtered.length)} of {filtered.length} matching returned packages.</p>
          <div style={{ maxHeight: 180, overflow: 'auto' }}><ul className="dependency-packages">{filtered.slice(0, 50).map(node => <li key={node.id}>
            <button className="low-btn" aria-pressed={selected?.id === node.id} onClick={() => setNodeId(node.id)}>{packageLabel(node)}</button>
          </li>)}</ul></div>
          {selected ? <section aria-label="Selected package relationships">
            <h4>Selected: {packageLabel(selected)}</h4>
            <p>Ecosystem: {selected.ecosystem || 'Not reported'}; type: {selected.type}</p>
            {!graph.relationships_declared ? <p>Package identities are available, but dependencies and impact cannot be determined from this source.</p>
              : mode === 'map' ? <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: 16 }}>
                <section aria-label="Direct dependents"><h4>Used by ({usedBy.length})</h4>{nodeButtons(usedBy)}</section>
                <section aria-label="Direct dependencies"><h4>Depends on ({direct.length})</h4>{nodeButtons(direct)}</section>
              </div> : <section aria-label="Transitive dependents"><h4>{dependents.length} reachable dependent packages in this graph</h4>{nodeButtons(dependents)}
                <p>Reverse reachability follows declared package edges, including transitive links. It does not prove affected applications, deployed versions, exploitability, incompatibility or a safe upgrade. No source changes are made.</p>
              </section>}
          </section> : <p>No packages were included for this graph within the response limits.</p>}
          {card.dependency_change_history && <section aria-label="Dependency change history">
            <h4>Change history</h4>
            {card.dependency_change_history.repositories.length === 0
              ? <p>N/A · change history starts after the next completed GitHub sync of each selected repository.</p>
              : card.dependency_change_history.repositories.map(repo => <div key={repo.repository}>
                <p>{repo.repository}: tracked since {repo.tracked_since.slice(0, 10)}, {repo.comparisons} sync comparisons</p>
                {repo.entries.length === 0 ? <p>No package changes were observed between completed syncs.</p>
                  : <ul>{repo.entries.map(entry => <li key={entry.observed_at}>
                    {entry.observed_at.slice(0, 10)}: {entry.comparable === false ? `not compared · ${entry.reason}`
                      : `${entry.added_count} added, ${entry.removed_count} removed, ${entry.version_changed_count} version changes`}
                    {entry.comparable !== false && <ul>
                      {entry.added?.map(name => <li key={`a:${name}`}>Added {name}</li>)}
                      {entry.removed?.map(name => <li key={`r:${name}`}>Removed {name}</li>)}
                      {entry.version_changed?.map(item => <li key={`v:${item.package}`}>{item.package}: {item.from} → {item.to}</li>)}
                    </ul>}
                  </li>)}</ul>}
              </div>)}
            {card.dependency_change_history.untracked_repositories.length > 0 && <p>No change history yet: {card.dependency_change_history.untracked_repositories.join(', ')}</p>}
            <p>Changes are compared between completed EngOS syncs of the GitHub dependency graph. They show what differed between two observations, not when or why the repository changed. Up to 10 changes and 5 packages per change are kept.</p>
          </section>}
          <details><summary>Source and measurement limits</summary><p>Source: {card.provenance?.source}</p><p>{card.provenance?.formula}</p>
            <p>Calculated at: {card.provenance?.calculated_at}</p><p>The response is bounded to 20 projects, 2,500 packages and 10,000 links. A single selected project shows its package inventory, not cross-project sharing.</p>
          </details>
        </>}
    </ModalShell>
  </div>;
};
