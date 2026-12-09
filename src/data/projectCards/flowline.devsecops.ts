import type { ProjectCardSet } from '../../types';

const flowlineDevSecOpsCards: ProjectCardSet = {
  projectName: 'FlowLine',
  sections: [
    {
      id: 'fp-dso-security',
      title: 'FlowLine — Security Posture',
      cards: [
        {
          id: 'fp-dso-cve',
          title: 'Vulnerability Dashboard',
          subtitle: 'FlowLine · SAST / SCA',
          icon: 'ShieldAlert',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Clean', label: 'no high CVEs', color: 'var(--green)' },
          extraRows: [
            { label: 'Critical', value: '0 ✓' },
            { label: 'High', value: '0 ✓' },
            { label: 'Medium', value: '1 — logging lib' },
            { label: 'Last scan', value: '12m ago' },
          ],
          statusLine: '✓ No high or critical CVEs — 1 medium scheduled for next sprint',
          actions: [
            { label: 'CVE Board', icon: 'Eye' },
            { label: 'Re-scan', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'fp-dso-secrets',
          title: 'Secrets Scan',
          subtitle: 'FlowLine · all branches',
          icon: 'KeyRound',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Clean', label: 'no secrets found', color: 'var(--green)' },
          extraRows: [
            { label: 'Commits checked', value: '482' },
            { label: 'Branches scanned', value: '7' },
            { label: 'Last scan', value: '8m ago' },
          ],
          statusLine: '✓ No secrets or credentials detected',
          actions: [
            { label: 'Scan Report', icon: 'FileText' },
            { label: 'Re-scan Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'fp-dso-container',
          title: 'Container Security',
          subtitle: 'FlowLine · image scan',
          icon: 'Package',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Healthy', label: 'all images clean', color: 'var(--green)' },
          extraRows: [
            { label: 'Images scanned', value: '4' },
            { label: 'Base image', value: 'node:20-slim ✓' },
            { label: 'Root-user', value: '0 ✓' },
          ],
          statusLine: '✓ All container images clean and up-to-date',
          actions: [
            { label: 'Image Report', icon: 'Eye' },
            { label: 'View Config', icon: 'Settings' },
          ],
        },
        {
          id: 'fp-dso-sast',
          title: 'SAST Results',
          subtitle: 'FlowLine · static analysis',
          icon: 'Code2',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Clean', label: '0 high findings', color: 'var(--green)' },
          extraRows: [
            { label: 'High findings', value: '0 ✓' },
            { label: 'Medium', value: '1 — input validation' },
            { label: 'Last scan', value: '22m ago' },
          ],
          statusLine: '✓ SAST clean — 1 medium input validation advisory',
          actions: [
            { label: 'SAST Report', icon: 'FileText' },
            { label: 'Fix Findings', icon: 'Wrench' },
          ],
        },
        {
          id: 'fp-dso-sbom',
          title: 'SBOM Integrity',
          subtitle: 'FlowLine v2.4.1 · CycloneDX',
          icon: 'FileCheck',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '99.8%', label: 'SBOM coverage', color: 'var(--green)' },
          extraRows: [
            { label: 'Components', value: '142' },
            { label: 'Signing', value: '100% ✓' },
            { label: 'Transparency log', value: 'Rekor #884291' },
          ],
          statusLine: '✓ SBOM complete and all artifacts signed',
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Download', icon: 'Download' },
          ],
        },
        {
          id: 'fp-dso-compliance',
          title: 'Compliance Posture',
          subtitle: 'FlowLine · PCI-DSS / ISO 27001',
          icon: 'ClipboardCheck',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '99%', label: 'compliance score', color: 'var(--green)' },
          extraRows: [
            { label: 'PCI-DSS', value: '99% ✓' },
            { label: 'ISO 27001', value: '98% ✓' },
            { label: 'Security gate', value: 'PASS ✓' },
          ],
          statusLine: '✓ FlowLine fully compliant — release gate clear',
          actions: [
            { label: 'Compliance Report', icon: 'FileText' },
            { label: 'View Gate', icon: 'Eye' },
          ],
        },
      ],
    },
  ],
};

export { flowlineDevSecOpsCards };
export default flowlineDevSecOpsCards;
