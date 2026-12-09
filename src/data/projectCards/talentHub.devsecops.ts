import type { ProjectCardSet } from '../../types';

const talentHubDevSecOpsCards: ProjectCardSet = {
  projectName: 'SQ Talent Portal',
  sections: [
    {
      id: 'sq-dso-security',
      title: 'SQ Talent Portal — Security Posture',
      cards: [
        {
          id: 'sq-dso-cve',
          title: 'Vulnerability Dashboard',
          subtitle: 'SQ Talent Portal · SAST / SCA',
          icon: 'ShieldAlert',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '2', label: 'medium CVEs', color: 'var(--amber)' },
          extraRows: [
            { label: 'Critical', value: '0 ✓' },
            { label: 'High', value: '0 ✓' },
            { label: 'Medium', value: '2 — file-upload lib' },
            { label: 'Last scan', value: '31m ago' },
          ],
          statusLine: '2 medium CVEs in file-upload library — patch available',
          actions: [
            { label: 'CVE Board', icon: 'Eye' },
            { label: 'Apply Patch', icon: 'Wrench' },
          ],
        },
        {
          id: 'sq-dso-secrets',
          title: 'Secrets Scan',
          subtitle: 'SQ Talent Portal · all branches',
          icon: 'KeyRound',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Clean', label: 'no secrets found', color: 'var(--green)' },
          extraRows: [
            { label: 'Commits checked', value: '276' },
            { label: 'Branches scanned', value: '5' },
            { label: 'Last scan', value: '31m ago' },
          ],
          statusLine: '✓ No secrets detected — all clean',
          actions: [
            { label: 'Scan Report', icon: 'FileText' },
            { label: 'Re-scan Now', icon: 'RefreshCw' },
          ],
        },
        {
          id: 'sq-dso-pii',
          title: 'PII Data Classification',
          subtitle: 'SQ Talent Portal · GDPR / PDPA',
          icon: 'UserCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '3', label: 'gaps found', color: 'var(--amber)' },
          extraRows: [
            { label: 'Resume storage', value: '⚠ Unclassified' },
            { label: 'Candidate profiles', value: '⚠ Retention gap' },
            { label: 'Assessment data', value: '✓ Compliant' },
          ],
          statusLine: '⚠ Resume storage and candidate profiles need GDPR classification',
          highlightBox: { text: '⚠ Candidate PII: resume and profile data lacks retention policy — PDPA / GDPR gap before launch', color: 'amber' },
          actions: [
            { label: 'Data Map', icon: 'Network' },
            { label: 'Set Policies', icon: 'Settings' },
          ],
        },
        {
          id: 'sq-dso-sast',
          title: 'SAST Results',
          subtitle: 'SQ Talent Portal · static analysis',
          icon: 'Code2',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Clean', label: '0 high findings', color: 'var(--green)' },
          extraRows: [
            { label: 'High findings', value: '0 ✓' },
            { label: 'Medium', value: '2 — file-upload handler' },
            { label: 'Low', value: '5' },
          ],
          statusLine: '✓ No high SAST findings — 2 medium in file-upload handler',
          actions: [
            { label: 'SAST Report', icon: 'FileText' },
            { label: 'Fix Findings', icon: 'Wrench' },
          ],
        },
        {
          id: 'sq-dso-sbom',
          title: 'SBOM Integrity',
          subtitle: 'SQ Talent Portal · CycloneDX',
          icon: 'FileCheck',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '97.5%', label: 'SBOM coverage', color: 'var(--green)' },
          extraRows: [
            { label: 'Components', value: '124' },
            { label: 'Signing', value: '100% ✓' },
            { label: 'Transparency log', value: 'Rekor #907318' },
          ],
          statusLine: '✓ SBOM complete — all artifacts signed',
          actions: [
            { label: 'View SBOM', icon: 'Eye' },
            { label: 'Download', icon: 'Download' },
          ],
        },
        {
          id: 'sq-dso-compliance',
          title: 'Compliance Posture',
          subtitle: 'SQ Talent Portal · GDPR / PDPA',
          icon: 'ClipboardCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '88%', label: 'compliance score', color: 'var(--amber)' },
          extraRows: [
            { label: 'GDPR', value: '88% — PII gaps' },
            { label: 'PDPA (MY)', value: '86% — retention gap' },
            { label: 'Security gate', value: 'WARN' },
          ],
          statusLine: 'GDPR/PDPA gaps require data classification update before release',
          actions: [
            { label: 'Compliance Report', icon: 'FileText' },
            { label: 'Fix Gaps', icon: 'Wrench' },
          ],
        },
      ],
    },
  ],
};

export { talentHubDevSecOpsCards };
export default talentHubDevSecOpsCards;
