import type { ProjectCardSet } from '../../types';

const erpUpgradeQ2DevSecOpsCards: ProjectCardSet = {
  projectName: 'ERP Upgrade Q2',
  sections: [
    {
      id: 'erp-dso-security',
      title: 'ERP Upgrade Q2 — Security Posture',
      cards: [
        {
          id: 'erp-dso-cve',
          title: 'Vulnerability Dashboard',
          subtitle: 'ERP Upgrade Q2 · SAST / SCA',
          icon: 'ShieldAlert',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '1', label: 'high CVE blocking', color: 'var(--red)' },
          extraRows: [
            { label: 'Critical', value: '0 ✓' },
            { label: 'High', value: '1 — sap-connector v4.7.0' },
            { label: 'Medium', value: '3' },
            { label: 'Last scan', value: '1h ago' },
          ],
          statusLine: '🔴 High CVE in SAP connector library — blocking all promotion gates',
          highlightBox: { text: '🔴 CVE-2024-6142 (CVSS 8.8) in sap-connector v4.7.0 — deserialization vulnerability; vendor patch pending', color: 'red' },
          actions: [
            { label: 'CVE Board', icon: 'Eye' },
            { label: 'Contact Vendor', icon: 'Mail' },
          ],
        },
        {
          id: 'erp-dso-secrets',
          title: 'Secrets Scan',
          subtitle: 'ERP Upgrade Q2 · all branches',
          icon: 'KeyRound',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '1', label: 'rotation overdue', color: 'var(--amber)' },
          extraRows: [
            { label: 'Commits checked', value: '412' },
            { label: 'Active secrets', value: 'Clean ✓' },
            { label: 'SAP_SERVICE_KEY', value: 'Rotation 12d overdue' },
          ],
          statusLine: '⚠ SAP_SERVICE_KEY rotation 12 days overdue — schedule immediately',
          highlightBox: { text: '⚠ SAP_SERVICE_KEY rotation overdue — rotate before any pre-prod deployment attempt', color: 'amber' },
          actions: [
            { label: 'Rotation Schedule', icon: 'Calendar' },
            { label: 'Rotate Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'erp-dso-container',
          title: 'Container Security',
          subtitle: 'ERP Upgrade Q2 · image scan',
          icon: 'Package',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '2', label: 'images at risk', color: 'var(--red)' },
          extraRows: [
            { label: 'Images scanned', value: '5' },
            { label: 'sap-adapter base', value: 'CVE-affected — rebuild' },
            { label: 'erp-migrator', value: 'Outdated base image' },
          ],
          statusLine: '2 images carry SAP CVE — rebuild blocked until patch released',
          actions: [
            { label: 'Image Report', icon: 'Eye' },
            { label: 'Track Patch', icon: 'Bell' },
          ],
        },
        {
          id: 'erp-dso-sast',
          title: 'SAST Results',
          subtitle: 'ERP Upgrade Q2 · static analysis',
          icon: 'Code2',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '1', label: 'high finding', color: 'var(--red)' },
          extraRows: [
            { label: 'High findings', value: '1 — SAP adapter input' },
            { label: 'Medium', value: '3' },
            { label: 'Low', value: '7' },
          ],
          statusLine: 'High SAST: unsanitised input in SAP adapter — injection risk',
          highlightBox: { text: '🔴 SAST high: SAP adapter accepts raw GL account codes without sanitisation — SQL injection risk in v4.7.0', color: 'red' },
          actions: [
            { label: 'SAST Report', icon: 'FileText' },
            { label: 'Fix Findings', icon: 'Wrench' },
          ],
        },
        {
          id: 'erp-dso-sbom',
          title: 'SBOM Integrity',
          subtitle: 'ERP Upgrade Q2 v4.7.0 · CycloneDX',
          icon: 'FileCheck',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '91.4%', label: 'SBOM coverage', color: 'var(--red)' },
          extraRows: [
            { label: 'Components tracked', value: '204' },
            { label: 'SAP vendor artifacts', value: '18 untracked' },
            { label: 'Signing', value: '97% — 6 unsigned' },
          ],
          statusLine: 'SAP vendor artifacts untracked — SBOM below 98% threshold',
          highlightBox: { text: '🔴 18 SAP vendor components untracked in SBOM — SAP AG supply chain transparency not met for v4.7', color: 'red' },
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Request Manifest', icon: 'Mail' },
          ],
        },
        {
          id: 'erp-dso-compliance',
          title: 'Compliance Posture',
          subtitle: 'ERP Upgrade Q2 · SOX / ISO 27001',
          icon: 'ClipboardCheck',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '72%', label: 'compliance score', color: 'var(--red)' },
          extraRows: [
            { label: 'SOX (financial)', value: '68% — data integrity' },
            { label: 'ISO 27001', value: '79%' },
            { label: 'GDPR', value: '76% — retention gap' },
          ],
          statusLine: '🔴 SOX compliance critical — data migration integrity failure',
          highlightBox: { text: '🔴 SOX: journal entry integrity failure during SAP migration violates financial data accuracy controls — must resolve before Q2 release', color: 'red' },
          actions: [
            { label: 'Compliance Report', icon: 'FileText' },
            { label: 'Escalate', icon: 'ArrowUpRight' },
          ],
        },
      ],
    },
  ],
};

export { erpUpgradeQ2DevSecOpsCards };
export default erpUpgradeQ2DevSecOpsCards;
