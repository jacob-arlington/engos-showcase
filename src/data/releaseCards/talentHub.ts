import type { ProjectCardSet } from '../../types';

export const talentHubReleaseCards: ProjectCardSet = {
  projectName: 'SQ Talent Portal',
  sections: [
    {
      id: 'sqtp-deployment',
      title: '🚀 Deployment & Pipelines',
      cards: [
        {
          id: 'sqtp-deployment-success',
          title: 'Deployment Success',
          subtitle: 'SQ Talent Portal release metrics',
          icon: 'Rocket',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '97%', label: 'success rate' },
          extraRows: [
            { label: 'Last 30 days', value: '29/30' },
            { label: 'Avg deploy time', value: '8 min' },
          ],
          statusLine: '↑ 3% from last month',
          actions: [
            { label: 'Deployment Logs', icon: 'FileText' },
            { label: 'Pipeline Status', icon: 'Activity' },
          ],
        },
        {
          id: 'sqtp-pipeline-health',
          title: 'Pipeline Health',
          subtitle: 'SQ Talent Portal CI/CD status',
          icon: 'GitBranch',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '99%', label: 'healthy' },
          description: 'All pipelines passing. Automated testing comprehensive.',
          statusLine: 'Last failure: 28 days ago',
          actions: [
            { label: 'Pipeline Dashboard', icon: 'BarChart3' },
            { label: 'View Test Results', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'sqtp-environment-status',
          title: 'Environment Status',
          subtitle: 'SQ Talent Portal deployments',
          icon: 'Server',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'All Green', label: 'environments' },
          extraRows: [
            { label: 'Dev', value: 'v1.8.3' },
            { label: 'Staging', value: 'v1.8.2' },
            { label: 'Prod', value: 'v1.8.1' },
          ],
          statusLine: 'All environments in sync',
          actions: [
            { label: 'Environment Dashboard', icon: 'Monitor' },
            { label: 'Deploy to Prod', icon: 'Upload' },
          ],
        },
      ],
    },
    {
      id: 'sqtp-change-management',
      title: '📋 Change Management',
      cards: [
        {
          id: 'sqtp-change-approval',
          title: 'Change Approval',
          subtitle: 'SQ Talent Portal change requests',
          icon: 'CheckCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '96%', label: 'approved' },
          extraRows: [
            { label: 'Pending Review', value: '2' },
            { label: 'Avg Approval Time', value: '1.8 days' },
          ],
          statusLine: 'Streamlined approval process',
          actions: [
            { label: 'Approval Queue', icon: 'ListChecks' },
            { label: 'Review Changes', icon: 'Eye' },
          ],
        },
        {
          id: 'sqtp-release-frequency',
          title: 'Release Frequency',
          subtitle: 'SQ Talent Portal provider release history',
          icon: 'Calendar',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '3.1', label: 'releases/week' },
          description: 'Frequent small releases with feature toggles.',
          statusLine: 'Target: 3-4 per week',
          actions: [
            { label: 'Release Calendar', icon: 'Calendar' },
            { label: 'Schedule Release', icon: 'Plus' },
          ],
        },
        {
          id: 'sqtp-rollback-readiness',
          title: 'Rollback Readiness',
          subtitle: 'SQ Talent Portal recovery capability',
          icon: 'RotateCcw',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '100%', label: 'rollback ready' },
          description: 'All releases have automated rollback capabilities.',
          statusLine: 'Last test rollback successful',
          actions: [
            { label: 'Rollback Plans', icon: 'FileText' },
            { label: 'Test Rollback', icon: 'Play' },
          ],
        },
      ],
    },
    {
      id: 'sqtp-release-metrics',
      title: '📊 Release Metrics',
      cards: [
        {
          id: 'sqtp-downtime-impact',
          title: 'Downtime Impact',
          subtitle: 'SQ Talent Portal release disruptions',
          icon: 'Clock',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '0.01%', label: 'downtime' },
          extraRows: [
            { label: 'Total downtime', value: '0.6 min' },
            { label: 'Incidents', value: '0' },
          ],
          statusLine: 'Target: <0.05%',
          actions: [
            { label: 'Downtime Report', icon: 'BarChart3' },
            { label: 'Incident Log', icon: 'FileText' },
          ],
        },
        {
          id: 'sqtp-release-quality',
          title: 'Release Quality',
          subtitle: 'SQ Talent Portal post-release metrics',
          icon: 'TrendingUp',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.9', label: 'quality score' },
          description: 'Excellent release quality with minimal issues.',
          statusLine: '↑ 0.1 from last quarter',
          actions: [
            { label: 'Quality Metrics', icon: 'BarChart3' },
            { label: 'Post-Release Review', icon: 'Eye' },
          ],
        },
        {
          id: 'sqtp-deployment-velocity',
          title: 'Deployment Velocity',
          subtitle: 'SQ Talent Portal release speed',
          icon: 'Zap',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '32 min', label: 'avg deploy time' },
          extraRows: [
            { label: 'Fastest', value: '18 min' },
            { label: 'Slowest', value: '52 min' },
          ],
          statusLine: '↓ 12 min from last month',
          actions: [
            { label: 'Velocity Report', icon: 'BarChart3' },
            { label: 'Optimize Pipeline', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export default talentHubReleaseCards;
