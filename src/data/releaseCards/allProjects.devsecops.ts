import type { ProjectCardSet } from '../../types';

/** Release-stage security evidence, separate from scan detail owned by Quality. */
export const allProjectsDevSecOpsReleaseCards: ProjectCardSet = {
  projectName: 'All Projects',
  sections: [
    {
      id: 'devsecops-release-evidence',
      title: 'Security Release Evidence',
      cards: [
        {
          id: 'devsecops-security-release-gate',
          title: 'Security Release Gate',
          subtitle: 'Promotion policy evidence · requires configured gates',
          icon: 'ShieldCheck',
          span: 4,
          metric: { value: 'N/A', label: 'gate evidence' },
          description: 'Security findings and approved exceptions are not connected to release promotion yet.',
        },
        {
          id: 'devsecops-sbom-attestation',
          title: 'SBOM Attestation',
          subtitle: 'Release artifact provenance · requires connected artifact evidence',
          icon: 'PackageCheck',
          span: 4,
          metric: { value: 'N/A', label: 'attestation status' },
            description: 'Connect GitHub and sync declared JSON SBOM release assets to review current immutable-release verification evidence. Build provenance and component completeness are separate checks.',
        },
        {
          id: 'devsecops-signature-verification',
          title: 'Artifact Signature Verification',
          subtitle: 'Artifact signature trust · requires verifiable attestations',
          icon: 'BadgeCheck',
          span: 4,
          metric: { value: 'N/A', label: 'verified artifacts' },
          description: 'Signature verification results are not connected; no artifact is asserted as verified.',
        },
        {
          id: 'devsecops-secrets-clearance',
          title: 'Secrets Release Clearance',
          subtitle: 'Secrets clearance · requires current scan evidence',
          icon: 'KeyRound',
          span: 4,
          metric: { value: 'N/A', label: 'clearance status' },
          description: 'A release-scoped secrets scan result is not available yet.',
        },
        {
          id: 'devsecops-policy-exceptions',
          title: 'Policy Exceptions',
          subtitle: 'Release-bound exceptions · read-only example',
          icon: 'FileWarning',
          span: 4,
          metric: { value: 'N/A', label: 'open exceptions' },
          description: 'Policy exceptions and their approvals are not connected to this release view yet.',
        },
      ],
    },
  ],
};

export default allProjectsDevSecOpsReleaseCards;
