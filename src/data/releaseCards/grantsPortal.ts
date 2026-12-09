import type { ProjectCardSet } from '../../types';

export const grantsPortalReleaseCards: ProjectCardSet = {
  projectName: 'GovGrants Portal',
  sections: [
    {
      id: 'govgrants-deployment',
      title: '🚀 Deployment & Pipelines',
      cards: [
        {
          id: 'govgrants-deployment-success',
          title: 'Deployment Success',
          subtitle: 'GovGrants Portal release metrics',
          icon: 'Rocket',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '89%', label: 'success rate' },
          extraRows: [
            { label: 'Last 30 days', value: '24/27' },
            { label: 'Avg deploy time', value: '25 min' },
          ],
          statusLine: '↓ 4% from last month - needs attention',
          actions: [
            { label: 'Deployment Logs', icon: 'FileText' },
            { label: 'Pipeline Status', icon: 'Activity' },
          ],
        },
        {
          id: 'govgrants-pipeline-health',
          title: 'Pipeline Health',
          subtitle: 'GovGrants Portal CI/CD status',
          icon: 'GitBranch',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '87%', label: 'healthy' },
          description: 'Pipelines functional but with recurring integration issues.',
          statusLine: 'Integration tests frequently failing',
          actions: [
            { label: 'Pipeline Dashboard', icon: 'BarChart3' },
            { label: 'Fix Integration Issues', icon: 'Wrench' },
          ],
        },
        {
          id: 'govgrants-environment-status',
          title: 'Environment Status',
          subtitle: 'GovGrants Portal deployments',
          icon: 'Server',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '2 Green, 1 Yellow', label: 'environments' },
          extraRows: [
            { label: 'Dev', value: 'v1.3.8' },
            { label: 'Staging', value: 'v1.3.7 ⚠️' },
            { label: 'Prod', value: 'v1.3.6' },
          ],
          statusLine: 'Staging has configuration issues',
          actions: [
            { label: 'Environment Dashboard', icon: 'Monitor' },
            { label: 'Fix Staging Config', icon: 'Settings' },
          ],
        },
      ],
    },
    {
      id: 'govgrants-change-management',
      title: '📋 Change Management',
      cards: [
        {
          id: 'govgrants-change-approval',
          title: 'Change Approval',
          subtitle: 'GovGrants Portal change requests',
          icon: 'CheckCircle',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '88%', label: 'approved' },
          extraRows: [
            { label: 'Pending Review', value: '7' },
            { label: 'Avg Approval Time', value: '4.1 days' },
          ],
          statusLine: 'Approval process needs streamlining',
          actions: [
            { label: 'Approval Queue', icon: 'ListChecks' },
            { label: 'Review Changes', icon: 'Eye' },
          ],
        },
        {
          id: 'govgrants-release-frequency',
          title: 'Release Frequency',
          subtitle: 'GovGrants Portal provider release history',
          icon: 'Calendar',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '1.4', label: 'releases/week' },
          description: 'Below target frequency due to quality issues.',
          statusLine: 'Target: 2 per week',
          actions: [
            { label: 'Release Calendar', icon: 'Calendar' },
            { label: 'Schedule Release', icon: 'Plus' },
          ],
        },
        {
          id: 'govgrants-rollback-readiness',
          title: 'Rollback Readiness',
          subtitle: 'GovGrants Portal recovery capability',
          icon: 'RotateCcw',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '78%', label: 'rollback ready' },
          description: 'Rollback procedures exist but need better testing and automation.',
          statusLine: 'Last rollback required manual intervention',
          actions: [
            { label: 'Rollback Plans', icon: 'FileText' },
            { label: 'Improve Automation', icon: 'Settings' },
          ],
        },
      ],
    },
    {
      id: 'govgrants-release-metrics',
      title: '📊 Release Metrics',
      cards: [
        {
          id: 'govgrants-downtime-impact',
          title: 'Downtime Impact',
          subtitle: 'GovGrants Portal release disruptions',
          icon: 'Clock',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '0.45%', label: 'downtime' },
          extraRows: [
            { label: 'Total downtime', value: '27.2 min' },
            { label: 'Incidents', value: '3' },
          ],
          statusLine: 'Target: <0.1% - significant issues',
          actions: [
            { label: 'Downtime Report', icon: 'BarChart3' },
            { label: 'Incident Log', icon: 'FileText' },
          ],
        },
        {
          id: 'govgrants-release-quality',
          title: 'Release Quality',
          subtitle: 'GovGrants Portal post-release metrics',
          icon: 'TrendingUp',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '3.8', label: 'quality score' },
          description: 'Quality issues affecting release confidence.',
          statusLine: '↓ 0.4 from last quarter',
          actions: [
            { label: 'Quality Metrics', icon: 'BarChart3' },
            { label: 'Post-Release Review', icon: 'Eye' },
          ],
        },
        {
          id: 'govgrants-deployment-velocity',
          title: 'Deployment Velocity',
          subtitle: 'GovGrants Portal release speed',
          icon: 'Zap',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '68 min', label: 'avg deploy time' },
          extraRows: [
            { label: 'Fastest', value: '35 min' },
            { label: 'Slowest', value: '112 min' },
          ],
          statusLine: '↑ 15 min from last month',
          actions: [
            { label: 'Velocity Report', icon: 'BarChart3' },
            { label: 'Optimize Pipeline', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export default grantsPortalReleaseCards;
