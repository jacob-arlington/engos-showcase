import type { ProjectCardSet } from '../../types';

export const insightedgeReleaseCards: ProjectCardSet = {
  projectName: 'InsightEdge Engine',
  sections: [
    {
      id: 'insightedge-deployment',
      title: '🚀 Deployment & Pipelines',
      cards: [
        {
          id: 'se-deployment-success',
          title: 'Deployment Success',
          subtitle: 'InsightEdge release metrics',
          icon: 'Rocket',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'success rate' },
          extraRows: [
            { label: 'Last 30 days', value: '26/28' },
            { label: 'Avg deploy time', value: '18 min' },
          ],
          statusLine: '↑ 1% from last month',
          actions: [
            { label: 'Deployment Logs', icon: 'FileText' },
            { label: 'Pipeline Status', icon: 'Activity' },
          ],
        },
        {
          id: 'se-pipeline-health',
          title: 'Pipeline Health',
          subtitle: 'InsightEdge CI/CD status',
          icon: 'GitBranch',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '92%', label: 'healthy' },
          description: 'Most pipelines passing. 3 integration test failures.',
          statusLine: 'Integration tests need attention',
          actions: [
            { label: 'Pipeline Dashboard', icon: 'BarChart3' },
            { label: 'Fix Integration Tests', icon: 'Wrench' },
          ],
        },
        {
          id: 'se-environment-status',
          title: 'Environment Status',
          subtitle: 'InsightEdge deployments',
          icon: 'Server',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'All Green', label: 'environments' },
          extraRows: [
            { label: 'Dev', value: 'v3.2.1' },
            { label: 'Staging', value: 'v3.2.0' },
            { label: 'Prod', value: 'v3.1.8' },
          ],
          statusLine: 'Staging behind dev by 1 version',
          actions: [
            { label: 'Environment Dashboard', icon: 'Monitor' },
            { label: 'Promote to Staging', icon: 'Upload' },
          ],
        },
      ],
    },
    {
      id: 'insightedge-change-management',
      title: '📋 Change Management',
      cards: [
        {
          id: 'se-change-approval',
          title: 'Change Approval',
          subtitle: 'InsightEdge change requests',
          icon: 'CheckCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '91%', label: 'approved' },
          extraRows: [
            { label: 'Pending Review', value: '5' },
            { label: 'Avg Approval Time', value: '3.2 days' },
          ],
          statusLine: '2 high-priority changes pending',
          actions: [
            { label: 'Approval Queue', icon: 'ListChecks' },
            { label: 'Review Changes', icon: 'Eye' },
          ],
        },
        {
          id: 'se-release-frequency',
          title: 'Release Frequency',
          subtitle: 'InsightEdge provider release history',
          icon: 'Calendar',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '1.8', label: 'releases/week' },
          description: 'Maintaining weekly releases with feature flags.',
          statusLine: 'Target: 2 per week',
          actions: [
            { label: 'Release Calendar', icon: 'Calendar' },
            { label: 'Schedule Release', icon: 'Plus' },
          ],
        },
        {
          id: 'se-rollback-readiness',
          title: 'Rollback Readiness',
          subtitle: 'InsightEdge recovery capability',
          icon: 'RotateCcw',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '85%', label: 'rollback ready' },
          description: 'Most releases have rollback plans. Need improvement for complex deployments.',
          statusLine: 'Last rollback: partial success',
          actions: [
            { label: 'Rollback Plans', icon: 'FileText' },
            { label: 'Improve Rollback', icon: 'Settings' },
          ],
        },
      ],
    },
    {
      id: 'insightedge-release-metrics',
      title: '📊 Release Metrics',
      cards: [
        {
          id: 'se-downtime-impact',
          title: 'Downtime Impact',
          subtitle: 'InsightEdge release disruptions',
          icon: 'Clock',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '0.15%', label: 'downtime' },
          extraRows: [
            { label: 'Total downtime', value: '8.7 min' },
            { label: 'Incidents', value: '1' },
          ],
          statusLine: 'Target: <0.1%',
          actions: [
            { label: 'Downtime Report', icon: 'BarChart3' },
            { label: 'Incident Log', icon: 'FileText' },
          ],
        },
        {
          id: 'se-release-quality',
          title: 'Release Quality',
          subtitle: 'InsightEdge post-release metrics',
          icon: 'TrendingUp',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '4.2', label: 'quality score' },
          description: 'Good quality but room for improvement in testing.',
          statusLine: '↓ 0.1 from last quarter',
          actions: [
            { label: 'Quality Metrics', icon: 'BarChart3' },
            { label: 'Post-Release Review', icon: 'Eye' },
          ],
        },
        {
          id: 'se-deployment-velocity',
          title: 'Deployment Velocity',
          subtitle: 'InsightEdge release speed',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '62 min', label: 'avg deploy time' },
          extraRows: [
            { label: 'Fastest', value: '45 min' },
            { label: 'Slowest', value: '89 min' },
          ],
          statusLine: '↑ 5 min from last month',
          actions: [
            { label: 'Velocity Report', icon: 'BarChart3' },
            { label: 'Optimize Pipeline', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export default insightedgeReleaseCards;
