import type { ProjectCardSet } from '../../types';

const erpUpgradeQ2SDETCards: ProjectCardSet = {
  projectName: 'ERP Upgrade Q2',
  sections: [
    {
      id: 'erp-sdet-automation',
      title: 'ERP Upgrade Q2 — Automation Suite',
      cards: [
        {
          id: 'erp-sdet-coverage',
          title: 'Automation Coverage',
          subtitle: 'ERP Upgrade Q2 · current sprint',
          icon: 'Bot',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '52%', label: 'automated', color: 'var(--red)' },
          extraRows: [
            { label: 'Total test cases', value: '118' },
            { label: 'Automated', value: '61' },
            { label: 'Manual-only', value: '57' },
          ],
          statusLine: '✗ Critical — SAP module flows have zero automation',
          highlightBox: { text: '🔴 SAP financial module (journal entry, GL reconciliation, multi-currency) has 0% automation — all manual', color: 'red' },
          actions: [
            { label: 'Coverage Map', icon: 'BarChart3' },
            { label: 'Generate Scripts', icon: 'Bot' },
          ],
        },
        {
          id: 'erp-sdet-ci',
          title: 'CI Pipeline Status',
          subtitle: 'ERP Upgrade Q2 · Jenkins',
          icon: 'Activity',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: 'Failed', label: '49 tests failing', color: 'var(--red)' },
          extraRows: [
            { label: 'Regression suite', value: '61/118 — 49 failed' },
            { label: 'SAP integration', value: 'FAILED — timeout' },
            { label: 'Build time', value: '18m 02s' },
          ],
          statusLine: '49 SAP integration scripts timing out — all gate-blocking',
          highlightBox: { text: '🔴 SAP v4.7 integration tests all timing out — CI completely red for ERP module automation', color: 'red' },
          actions: [
            { label: 'View Runs', icon: 'ScrollText' },
            { label: 'Investigate Failures', icon: 'Search' },
          ],
        },
        {
          id: 'erp-sdet-scripts',
          title: 'Script Generation Queue',
          subtitle: 'AI-generated · ERP Upgrade stories',
          icon: 'Wand2',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '9', label: 'scripts pending' },
          description: 'JUnit scripts for ERP-0421, ERP-0428 and 7 others — SAP flows.',
          statusLine: 'LLM-as-Judge 4.3/5.0 — SAP domain context required for review',
          actions: [
            { label: 'Review Batch', icon: 'Eye' },
            { label: 'Approve All', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'erp-sdet-flaky',
          title: 'Flaky Test Register',
          subtitle: 'ERP Upgrade Q2 · non-deterministic',
          icon: 'Shuffle',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '2', label: 'flaky + 49 broken', color: 'var(--red)' },
          extraRows: [
            { label: 'TC-6621', value: 'SAP timeout · journal' },
            { label: 'TC-6638', value: 'Race · GL reconcile' },
            { label: 'Note', value: '49 others hard-failing' },
          ],
          statusLine: 'Flake rate masked by 49 hard failures — SAP integration broken',
          actions: [
            { label: 'Browse Flaky', icon: 'FolderOpen' },
            { label: 'Triage All', icon: 'ListFilter' },
          ],
        },
        {
          id: 'erp-sdet-self-heal',
          title: 'Self-Healing Activity',
          subtitle: 'ERP Upgrade Q2 · auto-updates',
          icon: 'RefreshCw',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '1', label: 'healed; 8 failed', color: 'var(--red)' },
          description: '8 healing failures — SAP v4.7 API schema changes are too large for auto-repair.',
          statusLine: '8 scripts need full manual rewrite — SAP v4.7 breaking changes',
          highlightBox: { text: '🔴 SAP v4.7 API schema changes exceed auto-heal capability — full manual script rewrite required for 8 test cases', color: 'red' },
          actions: [
            { label: 'Healing Log', icon: 'ScrollText' },
            { label: 'Assign Rewrites', icon: 'Users' },
          ],
        },
        {
          id: 'erp-sdet-performance',
          title: 'Execution Performance',
          subtitle: 'ERP Upgrade Q2 · suite runtime',
          icon: 'Zap',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '18m 02s', label: 'suite runtime', color: 'var(--red)' },
          extraRows: [
            { label: 'Parallelism', value: '6 workers' },
            { label: 'P95 execution', value: '22m 30s' },
            { label: 'SAP timeout', value: 'Adds 14m overhead' },
          ],
          statusLine: '✗ Slowest suite — SAP timeout overhead driving 4× regression',
          actions: [
            { label: 'Performance Report', icon: 'FileText' },
            { label: 'Fix Timeouts', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export { erpUpgradeQ2SDETCards };
export default erpUpgradeQ2SDETCards;
