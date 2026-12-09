import type { ProjectCardSet } from '../../types';

const grantsPortalRMCards: ProjectCardSet = {
  projectName: 'GovGrants Portal',
  sections: [
    {
      id: 'govgrants-rm-pipeline',
      title: 'GovGrants Portal — Release Pipeline',
      cards: [
        {
          id: 'govgrants-rm-env-status',
          title: 'Environment Status',
          subtitle: 'GovGrants Portal · all environments',
          icon: 'Layers',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '2/4', label: 'envs healthy', color: 'var(--amber)' },
          extraRows: [
            { label: 'Production v1.1.4', value: '99.82% SLO ✓' },
            { label: 'Pre-Prod v1.2.0', value: 'BLOCKED — QA + CVE' },
            { label: 'Staging v1.2.0', value: 'ERP API failure' },
            { label: 'Development v1.2.1', value: 'Healthy' },
          ],
          statusLine: 'Pre-Prod and Staging blocked — security and ERP dependency',
          highlightBox: { text: '⚠ Pre-Prod: auth CVE + ERP Upgrade API conflict blocking promotion — government release policy requires clean gates', color: 'red' },
          actions: [
            { label: 'View Topology', icon: 'Network' },
            { label: 'Configure Paths', icon: 'Settings' },
          ],
        },
        {
          id: 'govgrants-rm-gates',
          title: 'Promotion Gate Status',
          subtitle: 'GovGrants Portal v1.2.0 · policy engine',
          icon: 'ShieldCheck',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '1/4', label: 'gates passing', color: 'var(--red)' },
          extraRows: [
            { label: 'Readiness Gate', value: '68% ✗ below 80%' },
            { label: 'Security Gate', value: 'FAILED — high CVE' },
            { label: 'Test Gate', value: '74% ✗ below 90%' },
            { label: 'Manual Approval', value: '1/4 — blocked' },
          ],
          statusLine: 'Security gate hard-blocked — government portal policy',
          actions: [
            { label: 'Review Gate', icon: 'Eye' },
            { label: 'Escalate', icon: 'ArrowUpRight' },
          ],
        },
        {
          id: 'govgrants-rm-release-timeline',
          title: 'Release Timeline',
          subtitle: 'GovGrants Portal · upcoming windows',
          icon: 'GitBranch',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: 'v1.2', label: 'delayed', color: 'var(--red)' },
          extraRows: [
            { label: 'v1.2.0 Pre-Prod', value: 'Blocked — 3 gates' },
            { label: 'v1.2.0 Production', value: 'Was May 8 — slipping' },
            { label: 'v1.1.4 Production', value: 'Live · 30d ago' },
          ],
          statusLine: 'Release delayed — earliest May 20 if CVE resolved by May 12',
          actions: [
            { label: 'Review Plan', icon: 'FileText' },
            { label: 'Set Auto-Rollback', icon: 'RotateCcw' },
          ],
        },
        {
          id: 'govgrants-rm-slo',
          title: 'SLO Burn Rate',
          subtitle: 'GovGrants Portal · error budget',
          icon: 'Activity',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '61%', label: 'budget remaining', color: 'var(--amber)' },
          extraRows: [
            { label: 'Burn rate', value: '1.2%/day ⚠' },
            { label: 'Synthetic probes', value: '14/16 passing' },
            { label: 'Last probe', value: '10:30:44 UTC' },
          ],
          statusLine: '⚠ Elevated burn rate — ERP API instability impacting probes',
          actions: [
            { label: 'Probe Results', icon: 'Eye' },
            { label: 'SLO Dashboard', icon: 'BarChart3' },
          ],
        },
        {
          id: 'govgrants-rm-flags',
          title: 'Feature Flags',
          subtitle: 'GovGrants Portal · active & stale',
          icon: 'ToggleRight',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '2', label: 'stale flags', color: 'var(--amber)' },
          extraRows: [
            { label: 'grant-submission-v2', value: 'Active 12d · GovGrants-088' },
            { label: 'legacy-login-flow', value: 'Stale 60d — cleanup' },
            { label: 'old-dashboard-beta', value: 'Stale 40d — cleanup' },
          ],
          statusLine: '2 stale flags — schedule cleanup after release',
          actions: [
            { label: 'Review Flags', icon: 'Eye' },
            { label: 'Cleanup Stale', icon: 'Trash2' },
          ],
        },
        {
          id: 'govgrants-rm-sbom',
          title: 'SBOM & Artifact Signing',
          subtitle: 'GovGrants Portal v1.2.0 · supply chain',
          icon: 'Package',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '95.1%', label: 'SBOM coverage', color: 'var(--amber)' },
          extraRows: [
            { label: 'Components tracked', value: '76' },
            { label: 'Artifact signing', value: '100% ✓' },
            { label: 'Transparency log', value: 'Rekor #918822' },
          ],
          statusLine: 'SBOM below 98% threshold — 4 components untracked',
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Download', icon: 'Download' },
          ],
        },
      ],
    },
    {
      id: 'govgrants-rm-observability',
      title: 'Observability & Drift',
      cards: [
        {
          id: 'govgrants-rm-drift',
          title: 'Drift Detection',
          subtitle: 'GovGrants Portal IaC reconciliation',
          icon: 'GitCompare',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '2', label: 'resources drifted', color: 'var(--amber)' },
          description: 'Staging: ERP API config drift, Pre-Prod: auth service config.',
          statusLine: 'Auto-reconcile pending — awaiting CVE fix first',
          actions: [
            { label: 'View Diff', icon: 'GitCompare' },
            { label: 'Reconcile Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'govgrants-rm-pipeline-def',
          title: 'Pipeline Definition',
          subtitle: 'GovGrants Portal · pipeline.yaml',
          icon: 'FileCode',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: 'v1.2.0', label: 'active pipeline' },
          description: 'sha:f7a2b · 88% policy compliant.',
          statusLine: '12% policy gaps — government portal compliance required',
          actions: [
            { label: 'View Diff', icon: 'GitCompare' },
            { label: 'Rollback to v1.1.4', icon: 'RotateCcw' },
          ],
        },
        {
          id: 'govgrants-rm-quality-cert',
          title: 'Quality Certificate',
          subtitle: 'Cryptographic attestation · v1.2.0',
          icon: 'FileCheck',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: 'Blocked', label: 'security gate open', color: 'var(--red)' },
          description: 'Cannot generate until CVE and QA gate resolved.',
          statusLine: 'Government policy: security gate must be clean before cert',
          actions: [
            { label: 'Generate & Sign', icon: 'FileCheck' },
            { label: 'View Template', icon: 'Eye' },
          ],
        },
      ],
    },
  ],
};

export { grantsPortalRMCards };
export default grantsPortalRMCards;
