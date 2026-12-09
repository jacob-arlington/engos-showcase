import type { ProjectCardSet } from '../../types';

/** Read-only cross-project oversight cards for the Admin Intelligence view. */
export const allProjectsAdminCards: ProjectCardSet = {
  projectName: 'All Projects',
  sections: [
    {
      id: 'admin-evidence-oversight',
      title: 'Requirements & Evidence Oversight',
      cards: [
        {
          id: 'admin-requirements-inventory',
          title: 'Requirements Inventory',
          subtitle: 'Workspace scope · calculated from persisted project records',
          icon: 'ClipboardList',
          span: 4,
          metric: { value: 'N/A', label: 'requirements in scope' },
          description: 'Project-scoped requirement inventory is not connected to this view yet.',
        },
        {
          id: 'admin-evidence-coverage',
          title: 'Evidence Coverage',
          subtitle: 'Requirement-to-evidence links · measured when traceability is persisted',
          icon: 'Workflow',
          span: 4,
          metric: { value: 'N/A', label: 'evidence coverage' },
          description: 'Live acceptance-criteria, test, and artifact links are not available yet.',
        },
        {
          id: 'admin-review-audit-coverage',
          title: 'Review & Audit Coverage',
          subtitle: 'Recorded decisions · read-only oversight',
          icon: 'ScanEye',
          span: 4,
          metric: { value: 'N/A', label: 'review records' },
          description: 'A persisted approval and audit feed is not connected to this view yet.',
        },
        {
          id: 'admin-stakeholder-alignment',
          title: 'Stakeholder Alignment',
          subtitle: 'Requirement sign-offs',
          icon: 'Users',
          span: 4,
          metric: { value: 'N/A', label: 'requested sign-offs approved' },
          description: 'Share of requested requirement sign-offs approved by the named stakeholder.',
        },
      ],
    },
    {
      id: 'admin-data-readiness',
      title: 'Data Readiness',
      cards: [
        {
          id: 'admin-source-health',
          title: 'Source Data Health',
          subtitle: 'Configured integrations · no connection claim',
          icon: 'Database',
          span: 4,
          metric: { value: 'N/A', label: 'source status' },
          description: 'Integration connectivity and last-sync telemetry are not available yet.',
        },
        {
          id: 'admin-unlinked-evidence',
          title: 'Unlinked Evidence',
          subtitle: 'Traceability exceptions · read-only oversight',
          icon: 'Unlink',
          span: 4,
          metric: { value: 'N/A', label: 'unlinked records' },
          description: 'A cross-project traceability exception feed is not connected yet.',
        },
      ],
    },
  ],
};

export default allProjectsAdminCards;
