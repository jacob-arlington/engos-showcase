import type { ProjectCardSet } from '../../types';

const grantsPortalSDETCards: ProjectCardSet = {
  projectName: 'GovGrants Portal',
  sections: [
    {
      id: 'govgrants-sdet-automation',
      title: 'GovGrants Portal — Automation Suite',
      cards: [
        {
          id: 'govgrants-sdet-coverage',
          title: 'Automation Coverage',
          subtitle: 'GovGrants Portal · current sprint',
          icon: 'Bot',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '74%', label: 'automated', color: 'var(--amber)' },
          extraRows: [
            { label: 'Total test cases', value: '142' },
            { label: 'Automated', value: '105' },
            { label: 'Manual-only', value: '37' },
          ],
          statusLine: '⚠ Below 80% target — grant submission flow not automated',
          actions: [
            { label: 'Coverage Map', icon: 'BarChart3' },
            { label: 'Generate Scripts', icon: 'Bot' },
          ],
        },
        {
          id: 'govgrants-sdet-ci',
          title: 'CI Pipeline Status',
          subtitle: 'GovGrants Portal · GitHub Actions',
          icon: 'Activity',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: 'Partial', label: '45 tests failing', color: 'var(--amber)' },
          extraRows: [
            { label: 'Regression suite', value: '97/142 — 45 failed' },
            { label: 'Smoke test', value: 'Passed ✓' },
            { label: 'Build time', value: '4m 44s' },
          ],
          statusLine: '45 tests failing — ERP Upgrade API v2 contract change',
          highlightBox: { text: '⚠ ERP Upgrade API v2 migration broke 45 GovGrants Portal automation scripts — assertion updates required', color: 'amber' },
          actions: [
            { label: 'View Runs', icon: 'ScrollText' },
            { label: 'Investigate Failures', icon: 'Search' },
          ],
        },
        {
          id: 'govgrants-sdet-scripts',
          title: 'Script Generation Queue',
          subtitle: 'AI-generated · GovGrants Portal stories',
          icon: 'Wand2',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '4', label: 'scripts pending' },
          description: 'Playwright scripts for GovGrants-088, GovGrants-091 and 2 others — grant flows.',
          statusLine: 'LLM-as-Judge 4.5/5.0 — government compliance review needed',
          actions: [
            { label: 'Review Batch', icon: 'Eye' },
            { label: 'Approve All', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'govgrants-sdet-flaky',
          title: 'Flaky Test Register',
          subtitle: 'GovGrants Portal · non-deterministic',
          icon: 'Shuffle',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '3', label: 'flaky tests', color: 'var(--amber)' },
          extraRows: [
            { label: 'TC-7221', value: 'ERP API timeout · grant' },
            { label: 'TC-7234', value: 'Race · form validation' },
            { label: 'TC-7248', value: 'Mock drift · dashboard' },
          ],
          statusLine: 'Flake rate 2.1% — above 1% threshold; ERP API dependency',
          actions: [
            { label: 'Browse Flaky', icon: 'FolderOpen' },
            { label: 'Auto-stabilise', icon: 'Wand2' },
          ],
        },
        {
          id: 'govgrants-sdet-self-heal',
          title: 'Self-Healing Activity',
          subtitle: 'GovGrants Portal · auto-updates',
          icon: 'RefreshCw',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '3', label: 'healed; 3 failed', color: 'var(--amber)' },
          description: '3 healing failures — ERP API v2 response schema too divergent for auto-repair.',
          statusLine: '3 scripts need manual update — ERP API contract review required',
          actions: [
            { label: 'Healing Log', icon: 'ScrollText' },
            { label: 'Fix Failed', icon: 'Wrench' },
          ],
        },
        {
          id: 'govgrants-sdet-performance',
          title: 'Execution Performance',
          subtitle: 'GovGrants Portal · suite runtime',
          icon: 'Zap',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '4m 44s', label: 'suite runtime', color: 'var(--amber)' },
          extraRows: [
            { label: 'Parallelism', value: '6 workers' },
            { label: 'P95 execution', value: '6m 18s' },
            { label: 'Trend', value: '+52s (ERP timeouts)' },
          ],
          statusLine: '⚠ Runtime degraded — ERP API timeouts adding overhead',
          actions: [
            { label: 'Performance Report', icon: 'FileText' },
            { label: 'Tune Workers', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export { grantsPortalSDETCards };
export default grantsPortalSDETCards;
