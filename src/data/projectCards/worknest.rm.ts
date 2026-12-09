import type { ProjectCardSet } from '../../types';

const worknestRMCards: ProjectCardSet = {
  projectName: 'WorkNest',
  sections: [
    {
      id: 'ur-rm-pipeline',
      title: 'WorkNest — Release Pipeline',
      cards: [
        {
          id: 'ur-rm-env-status',
          title: 'Environment Status',
          subtitle: 'WorkNest · all environments',
          icon: 'Layers',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4/4', label: 'envs healthy', color: 'var(--green)' },
          extraRows: [
            { label: 'Production v2.1.0', value: '99.97% SLO ✓' },
            { label: 'Pre-Prod v2.2.0', value: 'Auto-promote eligible' },
            { label: 'Staging v2.2.0', value: 'All gates passing' },
            { label: 'Development v2.2.1', value: 'Healthy' },
          ],
          statusLine: 'All environments healthy — pre-prod eligible for promotion',
          actions: [
            { label: 'View Topology', icon: 'Network' },
            { label: 'Configure Paths', icon: 'Settings' },
          ],
        },
        {
          id: 'ur-rm-gates',
          title: 'Promotion Gate Status',
          subtitle: 'WorkNest v2.2.0 · policy engine',
          icon: 'ShieldCheck',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4/4', label: 'gates passing', color: 'var(--green)' },
          extraRows: [
            { label: 'Readiness Gate', value: '91% ✓' },
            { label: 'Security Gate', value: '100% ✓' },
            { label: 'Test Gate', value: '97% ✓' },
            { label: 'Manual Approval', value: '4/4 received ✓' },
          ],
          statusLine: 'All gates clear — ready to promote to production',
          actions: [
            { label: 'Promote Now', icon: 'Rocket' },
            { label: 'Review Gate', icon: 'Eye' },
          ],
        },
        {
          id: 'ur-rm-release-timeline',
          title: 'Release Timeline',
          subtitle: 'WorkNest · upcoming windows',
          icon: 'GitBranch',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'v2.2', label: 'ready', color: 'var(--green)' },
          extraRows: [
            { label: 'v2.2.0 Pre-Prod', value: 'All gates clear ✓' },
            { label: 'v2.2.0 Production', value: 'Planned May 10' },
            { label: 'v2.1.0 Production', value: 'Live · 21d ago' },
          ],
          statusLine: 'On track — May 10 production window confirmed',
          actions: [
            { label: 'Review Plan', icon: 'FileText' },
            { label: 'Set Auto-Rollback', icon: 'RotateCcw' },
          ],
        },
        {
          id: 'ur-rm-slo',
          title: 'SLO Burn Rate',
          subtitle: 'WorkNest · error budget',
          icon: 'Activity',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'budget remaining', color: 'var(--green)' },
          extraRows: [
            { label: 'Burn rate', value: '0.2%/day ✓' },
            { label: 'Synthetic probes', value: '20/20 passing' },
            { label: 'Last probe', value: '09:58:11 UTC' },
          ],
          statusLine: 'Error budget excellent — no action required',
          actions: [
            { label: 'Probe Results', icon: 'Eye' },
            { label: 'SLO Dashboard', icon: 'BarChart3' },
          ],
        },
        {
          id: 'ur-rm-flags',
          title: 'Feature Flags',
          subtitle: 'WorkNest · active & stale',
          icon: 'ToggleRight',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '0', label: 'stale flags', color: 'var(--green)' },
          extraRows: [
            { label: 'workspace-v2-layout', value: 'Active 5d · UR-3812' },
            { label: 'collab-beta', value: 'Active 2d · UR-3819' },
            { label: 'All flags', value: 'Up to date ✓' },
          ],
          statusLine: 'No stale flags — all within active window',
          actions: [
            { label: 'Review Flags', icon: 'Eye' },
            { label: 'Add Flag', icon: 'Plus' },
          ],
        },
        {
          id: 'ur-rm-sbom',
          title: 'SBOM & Artifact Signing',
          subtitle: 'WorkNest v2.2.0 · supply chain',
          icon: 'Package',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '100%', label: 'SBOM coverage', color: 'var(--green)' },
          extraRows: [
            { label: 'Components tracked', value: '112' },
            { label: 'Artifact signing', value: '100% ✓' },
            { label: 'Transparency log', value: 'Rekor #931004' },
          ],
          statusLine: 'Full coverage — all artifacts signed and logged',
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Download', icon: 'Download' },
          ],
        },
      ],
    },
    {
      id: 'ur-rm-observability',
      title: 'Observability & Drift',
      cards: [
        {
          id: 'ur-rm-drift',
          title: 'Drift Detection',
          subtitle: 'WorkNest IaC reconciliation',
          icon: 'GitCompare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '0', label: 'resources drifted', color: 'var(--green)' },
          description: 'All environments fully reconciled.',
          statusLine: 'No drift detected — IaC in sync',
          actions: [
            { label: 'View Diff', icon: 'GitCompare' },
            { label: 'Reconcile Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'ur-rm-pipeline-def',
          title: 'Pipeline Definition',
          subtitle: 'WorkNest · pipeline.yaml',
          icon: 'FileCode',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'v2.2.0', label: 'active pipeline' },
          description: 'sha:b9e3c · 100% policy compliant.',
          statusLine: 'Pipeline fully compliant — promote when ready',
          actions: [
            { label: 'View Diff', icon: 'GitCompare' },
            { label: 'Rollback to v2.1.0', icon: 'RotateCcw' },
          ],
        },
        {
          id: 'ur-rm-quality-cert',
          title: 'Quality Certificate',
          subtitle: 'Cryptographic attestation · v2.2.0',
          icon: 'FileCheck',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Ready', label: 'all gates clear', color: 'var(--green)' },
          description: 'All gates passed — ready to generate and sign.',
          statusLine: 'Generate before production promotion',
          actions: [
            { label: 'Generate & Sign', icon: 'FileCheck' },
            { label: 'View Template', icon: 'Eye' },
          ],
        },
      ],
    },
  ],
};

export { worknestRMCards };
export default worknestRMCards;
