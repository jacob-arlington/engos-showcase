import type { ProjectCardSet } from '../../types';

const insightedgeRMCards: ProjectCardSet = {
  projectName: 'InsightEdge Engine',
  sections: [
    {
      id: 'sm-rm-pipeline',
      title: 'InsightEdge Engine — Release Pipeline',
      cards: [
        {
          id: 'sm-rm-env-status',
          title: 'Environment Status',
          subtitle: 'InsightEdge-engine · all environments',
          icon: 'Layers',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '2/4', label: 'envs healthy', color: 'var(--amber)' },
          extraRows: [
            { label: 'Production v1.8.2', value: '99.1% SLO ✓' },
            { label: 'Pre-Prod v1.8.3', value: 'Blocked — QA gate' },
            { label: 'Staging v1.8.3', value: 'QA bottleneck — 72%' },
            { label: 'Development v1.8.4', value: 'Healthy' },
          ],
          statusLine: 'InsightEdge Pre-Prod blocked — QA coverage at 72%',
          highlightBox: { text: '⚠ InsightEdge QA bottleneck: coverage at 72% blocks Pre-Prod promotion. 3 stale tests + 1 UAT overdue.', color: 'red' },
          actions: [
            { label: 'View Topology', icon: 'Network' },
            { label: 'Auto-allocate QA', icon: 'Wand2' },
          ],
        },
        {
          id: 'sm-rm-qa-gate',
          title: 'QA Gate Blocker',
          subtitle: 'InsightEdge · promotion blocked',
          icon: 'ShieldCheck',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: 'BLOCKED', label: 'QA gate', color: 'var(--red)' },
          extraRows: [
            { label: 'Test coverage', value: '72% — need 80% ✗' },
            { label: 'Stale tests', value: '3 unresolved ✗' },
            { label: 'UAT sign-off', value: 'Finance overdue ✗' },
            { label: 'PCI-DSS gap', value: '1 encryption gap ✗' },
          ],
          statusLine: '4 QA gate items blocking InsightEdge release',
          actions: [
            { label: 'Escalate', icon: 'ArrowUpRight' },
            { label: 'Gate Report', icon: 'FileText' },
          ],
        },
        {
          id: 'sm-rm-release-plan',
          title: 'Release Plan',
          subtitle: 'InsightEdge · next release window',
          icon: 'Calendar',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: 'At Risk', label: 'release window', color: 'var(--amber)' },
          extraRows: [
            { label: 'Current prod', value: 'v1.8.2' },
            { label: 'Planned release', value: 'v1.8.3 — blocked' },
            { label: 'ETA unblocked', value: 'Pending QA resolution' },
          ],
          statusLine: 'Release ETA depends on QA gate clearance',
          actions: [
            { label: 'Release Plan', icon: 'FileText' },
            { label: 'Reschedule', icon: 'Calendar' },
          ],
        },
        {
          id: 'sm-rm-slo',
          title: 'SLO & Error Budget',
          subtitle: 'InsightEdge · observability',
          icon: 'Activity',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '99.1%', label: 'production SLO' },
          extraRows: [
            { label: 'Error budget remaining', value: '60%' },
            { label: 'Burn rate', value: '1.2%/day' },
            { label: 'Synthetic probes', value: '22/24 passing' },
          ],
          statusLine: 'Burn rate slightly elevated — monitor before release',
          actions: [
            { label: 'SLO Dashboard', icon: 'BarChart3' },
            { label: 'Probe Results', icon: 'Eye' },
          ],
        },
        {
          id: 'sm-rm-pci-blocker',
          title: 'PCI-DSS Blocker',
          subtitle: 'Payment processing compliance gap',
          icon: 'Shield',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '1', label: 'compliance gap', color: 'var(--red)' },
          description: 'Encryption gap in payment processing module must close before production.',
          statusLine: 'Release blocked until PCI-DSS gap resolved',
          highlightBox: { text: '⚠ PCI-DSS encryption gap open — cannot promote InsightEdge to production', color: 'red' },
          actions: [
            { label: 'View Gap Detail', icon: 'Eye' },
            { label: 'Assign Fix', icon: 'UserPlus' },
          ],
        },
        {
          id: 'sm-rm-drift',
          title: 'IaC Drift Detection',
          subtitle: 'InsightEdge infrastructure',
          icon: 'GitCompare',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '1', label: 'resource drifted', color: 'var(--amber)' },
          description: 'Staging config drift detected — auto-reconcile scheduled.',
          statusLine: 'Auto-reconcile will fire — no manual action required',
          actions: [
            { label: 'View Diff', icon: 'GitCompare' },
            { label: 'Reconcile Now', icon: 'RefreshCw' },
          ],
        },
      ],
    },
    {
      id: 'sm-rm-supply-chain',
      title: 'Supply Chain & Observability',
      cards: [
        {
          id: 'sm-rm-sbom',
          title: 'SBOM Management',
          subtitle: 'InsightEdge v1.8.3 · CycloneDX',
          icon: 'Package',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '98.2%', label: 'SBOM coverage' },
          extraRows: [
            { label: 'Components tracked', value: '98' },
            { label: 'Generated', value: '6h ago' },
            { label: 'Compared with', value: 'v1.8.2' },
          ],
          statusLine: 'SBOM generated — compare with v1.8.2 for release delta',
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Download', icon: 'Download' },
          ],
        },
        {
          id: 'sm-rm-artifacts',
          title: 'Artifact Signing',
          subtitle: 'InsightEdge · supply chain security',
          icon: 'ShieldCheck',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '100%', label: 'artifacts signed', color: 'var(--green)' },
          extraRows: [
            { label: 'Signing key', value: 'cosign key-42b' },
            { label: 'Coverage', value: '98.2%' },
          ],
          statusLine: 'All release artifacts signed and logged',
          actions: [
            { label: 'Verify Sig', icon: 'ShieldCheck' },
            { label: 'View Log', icon: 'ScrollText' },
          ],
        },
        {
          id: 'sm-rm-rollback',
          title: 'Rollback Readiness',
          subtitle: 'InsightEdge · rollback plan',
          icon: 'RotateCcw',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Ready', label: 'rollback armed', color: 'var(--green)' },
          extraRows: [
            { label: 'Rollback to', value: 'v1.8.2' },
            { label: 'SLO trigger', value: '>0.5%/hr burn' },
            { label: 'Last rollback test', value: '5d ago' },
          ],
          statusLine: 'Rollback to v1.8.2 tested and ready',
          actions: [
            { label: 'Test Rollback', icon: 'Play' },
            { label: 'View Plan', icon: 'FileText' },
          ],
        },
      ],
    },
  ],
};

export { insightedgeRMCards };
export default insightedgeRMCards;
