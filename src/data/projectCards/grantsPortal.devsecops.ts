import type { ProjectCardSet } from '../../types';

const grantsPortalDevSecOpsCards: ProjectCardSet = {
  projectName: 'GovGrants Portal',
  sections: [
    {
      id: 'govgrants-dso-security',
      title: 'GovGrants Portal — Security Posture',
      cards: [
        {
          id: 'govgrants-dso-cve',
          title: 'Vulnerability Dashboard',
          subtitle: 'GovGrants Portal · SAST / SCA',
          icon: 'ShieldAlert',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '1', label: 'high CVE blocking', color: 'var(--red)' },
          extraRows: [
            { label: 'Critical', value: '0 ✓' },
            { label: 'High', value: '1 — auth-lib v3.2.1' },
            { label: 'Medium', value: '2' },
            { label: 'Last scan', value: '3h ago' },
          ],
          statusLine: '🔴 High CVE in authentication library — government portal policy blocks release',
          highlightBox: { text: '🔴 CVE-2024-3819 (CVSS 9.1) in auth-lib v3.2.1 — government portal security policy: must resolve before any release', color: 'red' },
          actions: [
            { label: 'CVE Board', icon: 'Eye' },
            { label: 'Apply Patch', icon: 'Wrench' },
          ],
        },
        {
          id: 'govgrants-dso-secrets',
          title: 'Secrets Scan',
          subtitle: 'GovGrants Portal · all branches',
          icon: 'KeyRound',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Clean', label: 'no secrets found', color: 'var(--green)' },
          extraRows: [
            { label: 'Commits checked', value: '198' },
            { label: 'Branches scanned', value: '4' },
            { label: 'Last scan', value: '3h ago' },
          ],
          statusLine: '✓ No secrets detected — all repos clean',
          actions: [
            { label: 'Scan Report', icon: 'FileText' },
            { label: 'Re-scan Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'govgrants-dso-container',
          title: 'Container Security',
          subtitle: 'GovGrants Portal · image scan',
          icon: 'Package',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '1', label: 'image at risk', color: 'var(--amber)' },
          extraRows: [
            { label: 'Images scanned', value: '3' },
            { label: 'auth-svc base', value: 'node:18 — CVE affected' },
            { label: 'Root-user', value: '0 ✓' },
          ],
          statusLine: 'auth-svc base image carries CVE — rebuild after patch applied',
          actions: [
            { label: 'Image Report', icon: 'Eye' },
            { label: 'Trigger Rebuild', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'govgrants-dso-sast',
          title: 'SAST Results',
          subtitle: 'GovGrants Portal · static analysis',
          icon: 'Code2',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '2', label: 'medium findings', color: 'var(--amber)' },
          extraRows: [
            { label: 'High findings', value: '0 ✓' },
            { label: 'Medium', value: '2 — session handling' },
            { label: 'Low', value: '4' },
          ],
          statusLine: '2 medium SAST findings — session token handling review needed',
          actions: [
            { label: 'SAST Report', icon: 'FileText' },
            { label: 'Fix Findings', icon: 'Wrench' },
          ],
        },
        {
          id: 'govgrants-dso-sbom',
          title: 'SBOM Integrity',
          subtitle: 'GovGrants Portal v1.2.0 · CycloneDX',
          icon: 'FileCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '95.1%', label: 'SBOM coverage', color: 'var(--amber)' },
          extraRows: [
            { label: 'Components', value: '76' },
            { label: 'Signing', value: '100% ✓' },
            { label: 'Transparency log', value: 'Rekor #918822' },
          ],
          statusLine: '4 components untracked — below 98% government threshold',
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Track Missing', icon: 'Plus' },
          ],
        },
        {
          id: 'govgrants-dso-compliance',
          title: 'Compliance Posture',
          subtitle: 'GovGrants Portal · RMIT / ISO 27001',
          icon: 'ClipboardCheck',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '81%', label: 'compliance score', color: 'var(--red)' },
          extraRows: [
            { label: 'RMIT (MY Gov)', value: '78% — auth CVE gap' },
            { label: 'ISO 27001', value: '88%' },
            { label: 'Security gate', value: 'FAIL — CVE open' },
          ],
          statusLine: '🔴 Government RMIT compliance blocked by unresolved auth CVE',
          highlightBox: { text: '🔴 Malaysian RMIT compliance requires zero high CVEs — release is hard-blocked until auth-lib patched', color: 'red' },
          actions: [
            { label: 'Compliance Report', icon: 'FileText' },
            { label: 'Fix Gaps', icon: 'Wrench' },
          ],
        },
      ],
    },
  ],
};

export { grantsPortalDevSecOpsCards };
export default grantsPortalDevSecOpsCards;
