import type { ProjectCardSet } from '../../types';

const flowlineRMCards: ProjectCardSet = {
  projectName: 'FlowLine',
  sections: [
    {
      id: 'fp-rm-pipeline',
      title: 'FlowLine — Release Pipeline',
      cards: [
        {
          id: 'fp-rm-env-status',
          title: 'Environment Status',
          subtitle: 'FlowLine-api · all environments',
          icon: 'Layers',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '3/4', label: 'envs healthy' },
          extraRows: [
            { label: 'Production v2.4.0', value: '99.98% SLO ✓' },
            { label: 'Pre-Prod v2.4.1', value: 'Blocked — gate' },
            { label: 'Staging v2.4.1', value: 'Auto-promote eligible' },
            { label: 'Development v2.4.2', value: 'Healthy' },
          ],
          statusLine: 'Pre-Prod blocked at manual approval gate',
          highlightBox: { text: '⚠ Sample only: Pre-Prod is held at the manual gate; 2 of 8 approvals are received and the canary is queued, not scheduled.', color: 'amber' },
          actions: [
            { label: 'View Topology', icon: 'Network' },
            { label: 'Configure Paths', icon: 'Settings' },
          ],
        },
        {
          id: 'fp-rm-gates',
          title: 'Promotion Gate Status',
          subtitle: 'FlowLine-api@v2.4.1 · policy engine',
          icon: 'ShieldCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '2/4', label: 'sample gates clear' },
          extraRows: [
            { label: 'Readiness Gate', value: '94% · sample' },
            { label: 'Security Gate', value: '3 critical · hold' },
            { label: 'Test Gate', value: '94% · sample' },
            { label: 'Manual Approval', value: '2/8 — blocked' },
          ],
          statusLine: 'Sample status · six approvers outstanding; PCI-DSS/security review remains on hold.',
          actions: [
            { label: 'Review Gate', icon: 'Eye' },
            { label: 'Escalate', icon: 'ArrowUpRight' },
          ],
        },
        {
          id: 'fp-rm-release-timeline',
          title: 'Release Timeline',
          subtitle: 'FlowLine · upcoming windows',
          icon: 'GitBranch',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: 'v2.5', label: 'queued · approval pending' },
          extraRows: [
            { label: 'v2.5 Canary · 14 services', value: 'MEDIUM blast' },
            { label: 'v2.4 Pre-Prod', value: 'Blocked' },
            { label: 'v2.4 Production', value: 'Live · 3d ago' },
          ],
          statusLine: 'Canary vs blocked Pre-Prod creates rollback conflict',
          actions: [
            { label: 'Review Plan', icon: 'FileText' },
            { label: 'View Auto-Rollback Plan', icon: 'RotateCcw' },
          ],
        },
        {
          id: 'fp-rm-slo',
          title: 'SLO Burn Rate',
          subtitle: 'FlowLine · error budget',
          icon: 'Activity',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '72%', label: 'budget remaining', color: 'var(--green)' },
          extraRows: [
            { label: 'Burn rate', value: '0.8%/day ✓' },
            { label: 'Synthetic probes', value: '24/24 passing' },
            { label: 'Last probe', value: '11:42:05 UTC' },
          ],
          statusLine: 'Error budget healthy — well within tolerance',
          actions: [
            { label: 'Probe Results', icon: 'Eye' },
            { label: 'SLO Dashboard', icon: 'BarChart3' },
          ],
        },
        {
          id: 'fp-rm-flags',
          title: 'Feature Flags',
          subtitle: 'FlowLine · active & stale',
          icon: 'ToggleRight',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '4', label: 'stale flags', color: 'var(--amber)' },
          extraRows: [
            { label: 'new-checkout-flow', value: 'Active 14d · REQ-4421' },
            { label: 'legacy-auth-bypass', value: 'Stale 30d — cleanup' },
            { label: 'payment-v2-rollout', value: 'Active 7d' },
          ],
          statusLine: 'legacy-auth-bypass stale 30d — auto-cleanup eligible',
          actions: [
            { label: 'Review Flags', icon: 'Eye' },
            { label: 'Cleanup Stale', icon: 'Trash2' },
          ],
        },
        {
          id: 'fp-rm-sbom',
          title: 'SBOM & Artifact Signing',
          subtitle: 'FlowLine v2.4.1 · supply chain',
          icon: 'Package',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '99.5%', label: 'SBOM coverage', color: 'var(--green)' },
          extraRows: [
            { label: 'Components tracked', value: '142' },
            { label: 'Artifact signing', value: '100% ✓' },
            { label: 'Transparency log', value: 'Rekor #884291' },
          ],
          statusLine: 'SBOM and signing complete — ready for compliance',
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Download', icon: 'Download' },
          ],
        },
      ],
    },
    {
      id: 'fp-rm-observability',
      title: 'Observability & Drift',
      cards: [
        {
          id: 'fp-rm-drift',
          title: 'Drift Detection',
          subtitle: 'FlowLine IaC reconciliation',
          icon: 'GitCompare',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '1', label: 'resource drifted', color: 'var(--amber)' },
          description: 'Pre-Prod: 1 config drift detected — auto-reconcile enabled.',
          statusLine: 'Within tolerance — auto-reconcile will resolve',
          actions: [
            { label: 'View Diff', icon: 'GitCompare' },
            { label: 'Reconcile Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'fp-rm-pipeline-def',
          title: 'Pipeline Definition',
          subtitle: 'FlowLine-api · pipeline.yaml',
          icon: 'FileCode',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'v2.4.2', label: 'active pipeline' },
          description: 'sha:a8f2d · 96% policy compliant.',
          statusLine: 'Canary deploy: traffic=25% configured',
          actions: [
            { label: 'View Diff', icon: 'GitCompare' },
            { label: 'Rollback to v2.4.1', icon: 'RotateCcw' },
          ],
        },
        {
          id: 'fp-rm-quality-cert',
          title: 'Quality Certificate',
          subtitle: 'Cryptographic attestation · v2.4.1',
          icon: 'FileCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: 'Pending', label: 'not generated', color: 'var(--amber)' },
          description: 'Required before compliance audit submission.',
          statusLine: 'Generate after gate clears — includes SBOM ref and logs',
          actions: [
            { label: 'Generate & Sign', icon: 'FileCheck' },
            { label: 'View Template', icon: 'Eye' },
          ],
        },
      ],
    },
  ],
};

export { flowlineRMCards };
export default flowlineRMCards;
