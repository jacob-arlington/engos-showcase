import type { ProjectCardSet } from '../../types';

export const worknestReleaseCards: ProjectCardSet = {
  projectName: 'WorkNest',
  sections: [
    {
      id: 'worknest-deployment',
      title: '🚀 Deployment & Pipelines',
      cards: [
        {
          id: 'ur-deployment-success',
          title: 'Deployment Success',
          subtitle: 'worknest release metrics',
          icon: 'Rocket',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '95%', label: 'success rate' },
          extraRows: [
            { label: 'Last 30 days', value: '27/29' },
            { label: 'Avg deploy time', value: '15 min' },
          ],
          statusLine: 'Stable deployment performance',
          actions: [
            { label: 'Deployment Logs', icon: 'FileText' },
            { label: 'Pipeline Status', icon: 'Activity' },
          ],
        },
        {
          id: 'ur-pipeline-health',
          title: 'Pipeline Health',
          subtitle: 'worknest CI/CD status',
          icon: 'GitBranch',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '96%', label: 'healthy' },
          description: 'Pipelines stable with good test coverage.',
          statusLine: 'Minor optimization opportunities',
          actions: [
            { label: 'Pipeline Dashboard', icon: 'BarChart3' },
            { label: 'Optimize Builds', icon: 'Settings' },
          ],
        },
        {
          id: 'ur-environment-status',
          title: 'Environment Status',
          subtitle: 'worknest deployments',
          icon: 'Server',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'All Green', label: 'environments' },
          extraRows: [
            { label: 'Dev', value: 'v2.5.7' },
            { label: 'Staging', value: 'v2.5.6' },
            { label: 'Prod', value: 'v2.5.5' },
          ],
          statusLine: 'Environments properly versioned',
          actions: [
            { label: 'Environment Dashboard', icon: 'Monitor' },
            { label: 'Deploy Updates', icon: 'Upload' },
          ],
        },
      ],
    },
    {
      id: 'worknest-change-management',
      title: '📋 Change Management',
      cards: [
        {
          id: 'ur-change-approval',
          title: 'Change Approval',
          subtitle: 'worknest change requests',
          icon: 'CheckCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '93%', label: 'approved' },
          extraRows: [
            { label: 'Pending Review', value: '4' },
            { label: 'Avg Approval Time', value: '2.8 days' },
          ],
          statusLine: 'Good approval turnaround',
          actions: [
            { label: 'Approval Queue', icon: 'ListChecks' },
            { label: 'Review Changes', icon: 'Eye' },
          ],
        },
        {
          id: 'ur-release-frequency',
          title: 'Release Frequency',
          subtitle: 'worknest provider release history',
          icon: 'Calendar',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '2.1', label: 'releases/week' },
          description: 'Balanced release frequency with quality focus.',
          statusLine: 'Target: 2 per week',
          actions: [
            { label: 'Release Calendar', icon: 'Calendar' },
            { label: 'Schedule Release', icon: 'Plus' },
          ],
        },
        {
          id: 'ur-rollback-readiness',
          title: 'Rollback Readiness',
          subtitle: 'worknest recovery capability',
          icon: 'RotateCcw',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '95%', label: 'rollback ready' },
          description: 'Strong rollback capabilities with automated testing.',
          statusLine: 'Regular rollback testing performed',
          actions: [
            { label: 'Rollback Plans', icon: 'FileText' },
            { label: 'Test Rollback', icon: 'Play' },
          ],
        },
      ],
    },
    {
      id: 'worknest-release-metrics',
      title: '📊 Release Metrics',
      cards: [
        {
          id: 'ur-downtime-impact',
          title: 'Downtime Impact',
          subtitle: 'worknest release disruptions',
          icon: 'Clock',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '0.08%', label: 'downtime' },
          extraRows: [
            { label: 'Total downtime', value: '4.6 min' },
            { label: 'Incidents', value: '1' },
          ],
          statusLine: 'Target: <0.1%',
          actions: [
            { label: 'Downtime Report', icon: 'BarChart3' },
            { label: 'Incident Log', icon: 'FileText' },
          ],
        },
        {
          id: 'ur-release-quality',
          title: 'Release Quality',
          subtitle: 'worknest post-release metrics',
          icon: 'TrendingUp',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.5', label: 'quality score' },
          description: 'Good release quality with effective monitoring.',
          statusLine: '↑ 0.3 from last quarter',
          actions: [
            { label: 'Quality Metrics', icon: 'BarChart3' },
            { label: 'Post-Release Review', icon: 'Eye' },
          ],
        },
        {
          id: 'ur-deployment-velocity',
          title: 'Deployment Velocity',
          subtitle: 'worknest release speed',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '38 min', label: 'avg deploy time' },
          extraRows: [
            { label: 'Fastest', value: '22 min' },
            { label: 'Slowest', value: '58 min' },
          ],
          statusLine: '↓ 3 min from last month',
          actions: [
            { label: 'Velocity Report', icon: 'BarChart3' },
            { label: 'Optimize Pipeline', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export default worknestReleaseCards;
