import type { ProjectCardSet } from '../../types';

const insightEdgeDevSecOpsCards: ProjectCardSet = {
  projectName: 'InsightEdge Engine',
  sections: [
    {
      id: 'sm-dso-security',
      title: 'InsightEdge — Security Posture',
      cards: [
        {
          id: 'sm-dso-cve',
          title: 'Vulnerability Dashboard',
          subtitle: 'InsightEdge · SAST / SCA',
          icon: 'ShieldAlert',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '1', label: 'high CVE open', color: 'var(--amber)' },
          extraRows: [
            { label: 'Critical', value: '0 ✓' },
            { label: 'High', value: '1 — payment-lib v2.1.4' },
            { label: 'Medium', value: '3' },
            { label: 'Last scan', value: '18m ago' },
          ],
          statusLine: '⚠ High CVE in payment processing library — patch available',
          highlightBox: { text: '⚠ payment-lib v2.1.4: CVE-2024-4421 (CVSS 8.1) — patch to v2.2.0 required before PCI-DSS compliance', color: 'amber' },
          actions: [
            { label: 'CVE Board', icon: 'Eye' },
            { label: 'Apply Patch', icon: 'Wrench' },
          ],
        },
        {
          id: 'sm-dso-secrets',
          title: 'Secrets Scan',
          subtitle: 'InsightEdge · all branches',
          icon: 'KeyRound',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '1', label: 'rotation needed', color: 'var(--amber)' },
          extraRows: [
            { label: 'Commits checked', value: '318' },
            { label: 'Active secrets', value: 'Clean ✓' },
            { label: 'Rotation due', value: 'PAYMENT_API_KEY — 8d' },
          ],
          statusLine: '⚠ PAYMENT_API_KEY rotation due in 8 days — schedule now',
          actions: [
            { label: 'Rotation Schedule', icon: 'Calendar' },
            { label: 'Rotate Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'sm-dso-container',
          title: 'Container Security',
          subtitle: 'InsightEdge · image scan',
          icon: 'Package',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '1', label: 'base image outdated', color: 'var(--amber)' },
          extraRows: [
            { label: 'Images scanned', value: '3' },
            { label: 'payment-svc base', value: 'node:18 — outdated' },
            { label: 'Root-user', value: '0 ✓' },
          ],
          statusLine: 'payment-svc base image on node:18 — upgrade to node:20',
          actions: [
            { label: 'Image Report', icon: 'Eye' },
            { label: 'Trigger Rebuild', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'sm-dso-sast',
          title: 'SAST Results',
          subtitle: 'InsightEdge · static analysis',
          icon: 'Code2',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '1', label: 'medium finding', color: 'var(--amber)' },
          extraRows: [
            { label: 'High findings', value: '0 ✓' },
            { label: 'Medium', value: '1 — SQL query builder' },
            { label: 'Low', value: '3' },
          ],
          statusLine: 'Medium SAST: parameterised query gap in report builder',
          actions: [
            { label: 'SAST Report', icon: 'FileText' },
            { label: 'Fix Findings', icon: 'Wrench' },
          ],
        },
        {
          id: 'sm-dso-sbom',
          title: 'SBOM Integrity',
          subtitle: 'InsightEdge v3.1.2 · CycloneDX',
          icon: 'FileCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '97.2%', label: 'SBOM coverage', color: 'var(--amber)' },
          extraRows: [
            { label: 'Components', value: '168' },
            { label: 'Signing', value: '98% — 3 unsigned' },
            { label: 'Transparency log', value: 'Rekor #891042' },
          ],
          statusLine: '3 vendor components unsigned — request signing from supplier',
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Download', icon: 'Download' },
          ],
        },
        {
          id: 'sm-dso-compliance',
          title: 'Compliance Posture',
          subtitle: 'InsightEdge · PCI-DSS / ISO 27001',
          icon: 'ClipboardCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '94%', label: 'compliance score', color: 'var(--amber)' },
          extraRows: [
            { label: 'PCI-DSS', value: '94% — CVE gap' },
            { label: 'ISO 27001', value: '97% ✓' },
            { label: 'Security gate', value: 'WARN — CVE open' },
          ],
          statusLine: 'PCI-DSS 6% gap — payment-lib CVE must be resolved',
          actions: [
            { label: 'Compliance Report', icon: 'FileText' },
            { label: 'Fix Gaps', icon: 'Wrench' },
          ],
        },
      ],
    },
  ],
};

export { insightEdgeDevSecOpsCards };
export default insightEdgeDevSecOpsCards;
