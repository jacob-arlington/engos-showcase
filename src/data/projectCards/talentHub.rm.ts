import type { ProjectCardSet } from '../../types';

const talentHubRMCards: ProjectCardSet = {
  projectName: 'SQ Talent Portal',
  sections: [
    {
      id: 'sqtp-rm-pipeline',
      title: 'SQ Talent Portal — Release Pipeline',
      cards: [
        {
          id: 'sqtp-rm-env-status',
          title: 'Environment Status',
          subtitle: 'SQ Talent Portal · all environments',
          icon: 'Layers',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '3/4', label: 'envs healthy' },
          extraRows: [
            { label: 'Production v1.3.2', value: '99.91% SLO ✓' },
            { label: 'Pre-Prod v1.4.0', value: 'Blocked — QA gate' },
            { label: 'Staging v1.4.0', value: 'Awaiting worknest API' },
            { label: 'Development v1.4.1', value: 'Healthy' },
          ],
          statusLine: 'Pre-Prod blocked — worknest API v2 contract not resolved',
          highlightBox: { text: '⚠ Pre-Prod blocked: worknest API v2 migration dependency unresolved — 2 stories failing integration tests', color: 'amber' },
          actions: [
            { label: 'View Topology', icon: 'Network' },
            { label: 'Configure Paths', icon: 'Settings' },
          ],
        },
        {
          id: 'sqtp-rm-gates',
          title: 'Promotion Gate Status',
          subtitle: 'SQ Talent Portal v1.4.0 · policy engine',
          icon: 'ShieldCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '2/4', label: 'gates passing', color: 'var(--amber)' },
          extraRows: [
            { label: 'Readiness Gate', value: '76% ✗ below 80%' },
            { label: 'Security Gate', value: '100% ✓' },
            { label: 'Integration Tests', value: 'FAILED — worknest API' },
            { label: 'Manual Approval', value: 'Not started' },
          ],
          statusLine: 'Integration test and readiness gates blocking promotion',
          actions: [
            { label: 'Review Gate', icon: 'Eye' },
            { label: 'Escalate', icon: 'ArrowUpRight' },
          ],
        },
        {
          id: 'sqtp-rm-release-timeline',
          title: 'Release Timeline',
          subtitle: 'SQ Talent Portal · upcoming windows',
          icon: 'GitBranch',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: 'v1.4', label: 'at risk', color: 'var(--amber)' },
          extraRows: [
            { label: 'v1.4.0 Pre-Prod', value: 'Blocked — dependency' },
            { label: 'v1.4.0 Production', value: 'Planned May 15' },
            { label: 'v1.3.2 Production', value: 'Live · 12d ago' },
          ],
          statusLine: 'May 15 target at risk — worknest API dependency',
          actions: [
            { label: 'Review Plan', icon: 'FileText' },
            { label: 'Set Auto-Rollback', icon: 'RotateCcw' },
          ],
        },
        {
          id: 'sqtp-rm-slo',
          title: 'SLO Burn Rate',
          subtitle: 'SQ Talent Portal · error budget',
          icon: 'Activity',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '88%', label: 'budget remaining', color: 'var(--green)' },
          extraRows: [
            { label: 'Burn rate', value: '0.3%/day ✓' },
            { label: 'Synthetic probes', value: '18/18 passing' },
            { label: 'Last probe', value: '10:14:22 UTC' },
          ],
          statusLine: 'Error budget healthy — well within tolerance',
          actions: [
            { label: 'Probe Results', icon: 'Eye' },
            { label: 'SLO Dashboard', icon: 'BarChart3' },
          ],
        },
        {
          id: 'sqtp-rm-flags',
          title: 'Feature Flags',
          subtitle: 'SQ Talent Portal · active & stale',
          icon: 'ToggleRight',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '1', label: 'stale flag', color: 'var(--amber)' },
          extraRows: [
            { label: 'new-candidate-ranking', value: 'Active 8d · SQTP-214' },
            { label: 'bulk-invite-beta', value: 'Active 3d · SQTP-218' },
            { label: 'legacy-csv-import', value: 'Stale 45d — cleanup' },
          ],
          statusLine: 'legacy-csv-import stale 45d — schedule cleanup',
          actions: [
            { label: 'Review Flags', icon: 'Eye' },
            { label: 'Cleanup Stale', icon: 'Trash2' },
          ],
        },
        {
          id: 'sqtp-rm-sbom',
          title: 'SBOM & Artifact Signing',
          subtitle: 'SQ Talent Portal v1.4.0 · supply chain',
          icon: 'Package',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '97.2%', label: 'SBOM coverage', color: 'var(--green)' },
          extraRows: [
            { label: 'Components tracked', value: '89' },
            { label: 'Artifact signing', value: '100% ✓' },
            { label: 'Transparency log', value: 'Rekor #912048' },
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
      id: 'sqtp-rm-observability',
      title: 'Observability & Drift',
      cards: [
        {
          id: 'sqtp-rm-drift',
          title: 'Drift Detection',
          subtitle: 'SQ Talent Portal IaC reconciliation',
          icon: 'GitCompare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '0', label: 'resources drifted', color: 'var(--green)' },
          description: 'All environments reconciled — no drift detected.',
          statusLine: 'IaC in sync across all environments',
          actions: [
            { label: 'View Diff', icon: 'GitCompare' },
            { label: 'Reconcile Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'sqtp-rm-pipeline-def',
          title: 'Pipeline Definition',
          subtitle: 'SQ Talent Portal · pipeline.yaml',
          icon: 'FileCode',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'v1.4.0', label: 'active pipeline' },
          description: 'sha:c4d1a · 94% policy compliant.',
          statusLine: 'Awaiting worknest API gate resolution',
          actions: [
            { label: 'View Diff', icon: 'GitCompare' },
            { label: 'Rollback to v1.3.2', icon: 'RotateCcw' },
          ],
        },
        {
          id: 'sqtp-rm-quality-cert',
          title: 'Quality Certificate',
          subtitle: 'Cryptographic attestation · v1.4.0',
          icon: 'FileCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: 'Blocked', label: 'gate not cleared', color: 'var(--amber)' },
          description: 'Cannot generate until integration gate passes.',
          statusLine: 'Resolve worknest API dependency first',
          actions: [
            { label: 'Generate & Sign', icon: 'FileCheck' },
            { label: 'View Template', icon: 'Eye' },
          ],
        },
      ],
    },
  ],
};

export { talentHubRMCards };
export default talentHubRMCards;
