import type { ProjectCardSet } from '../../types';

const worknestDevSecOpsCards: ProjectCardSet = {
  projectName: 'WorkNest',
  sections: [
    {
      id: 'ur-dso-security',
      title: 'WorkNest — Security Posture',
      cards: [
        {
          id: 'ur-dso-cve',
          title: 'Vulnerability Dashboard',
          subtitle: 'WorkNest · SAST / SCA',
          icon: 'ShieldAlert',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Clean', label: 'no CVEs open', color: 'var(--green)' },
          extraRows: [
            { label: 'Critical', value: '0 ✓' },
            { label: 'High', value: '0 ✓' },
            { label: 'Medium', value: '0 ✓' },
            { label: 'Last scan', value: '6m ago' },
          ],
          statusLine: '✓ Fully clean — no open vulnerabilities',
          actions: [
            { label: 'CVE Board', icon: 'Eye' },
            { label: 'Re-scan', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'ur-dso-secrets',
          title: 'Secrets Scan',
          subtitle: 'WorkNest · all branches',
          icon: 'KeyRound',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Clean', label: 'no secrets found', color: 'var(--green)' },
          extraRows: [
            { label: 'Commits checked', value: '341' },
            { label: 'Branches scanned', value: '6' },
            { label: 'Last scan', value: '6m ago' },
          ],
          statusLine: '✓ No secrets or credentials detected',
          actions: [
            { label: 'Scan Report', icon: 'FileText' },
            { label: 'Re-scan Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'ur-dso-container',
          title: 'Container Security',
          subtitle: 'WorkNest · image scan',
          icon: 'Package',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Healthy', label: 'all images clean', color: 'var(--green)' },
          extraRows: [
            { label: 'Images scanned', value: '3' },
            { label: 'Base image', value: 'node:20-slim ✓' },
            { label: 'Root-user', value: '0 ✓' },
          ],
          statusLine: '✓ All container images healthy and up-to-date',
          actions: [
            { label: 'Image Report', icon: 'Eye' },
            { label: 'View Config', icon: 'Settings' },
          ],
        },
        {
          id: 'ur-dso-sast',
          title: 'SAST Results',
          subtitle: 'WorkNest · static analysis',
          icon: 'Code2',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Clean', label: '0 findings', color: 'var(--green)' },
          extraRows: [
            { label: 'High findings', value: '0 ✓' },
            { label: 'Medium', value: '0 ✓' },
            { label: 'Low', value: '2 — informational' },
          ],
          statusLine: '✓ SAST clean — 2 informational-only findings',
          actions: [
            { label: 'SAST Report', icon: 'FileText' },
            { label: 'View Details', icon: 'Eye' },
          ],
        },
        {
          id: 'ur-dso-sbom',
          title: 'SBOM Integrity',
          subtitle: 'WorkNest v2.4.0 · CycloneDX',
          icon: 'FileCheck',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '100%', label: 'SBOM coverage', color: 'var(--green)' },
          extraRows: [
            { label: 'Components', value: '98' },
            { label: 'Signing', value: '100% ✓' },
            { label: 'Transparency log', value: 'Rekor #912444' },
          ],
          statusLine: '✓ Full SBOM coverage — all artifacts signed and logged',
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Download', icon: 'Download' },
          ],
        },
        {
          id: 'ur-dso-compliance',
          title: 'Compliance Posture',
          subtitle: 'WorkNest · ISO 27001 / GDPR',
          icon: 'ClipboardCheck',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '99%', label: 'compliance score', color: 'var(--green)' },
          extraRows: [
            { label: 'ISO 27001', value: '100% ✓' },
            { label: 'GDPR', value: '98% ✓' },
            { label: 'Security gate', value: 'PASS ✓' },
          ],
          statusLine: '✓ WorkNest fully compliant — best posture across all projects',
          actions: [
            { label: 'Compliance Report', icon: 'FileText' },
            { label: 'View Gate', icon: 'Eye' },
          ],
        },
      ],
    },
  ],
};

export { worknestDevSecOpsCards };
export default worknestDevSecOpsCards;
