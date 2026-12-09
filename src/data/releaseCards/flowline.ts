import type { ProjectCardSet } from '../../types';

export const flowlineReleaseCards: ProjectCardSet = {
  projectName: 'FlowLine',
  sections: [
    {
      id: 'flowline-deployment',
      title: '🚀 Deployment & Pipelines',
      cards: [
        {
          id: 'fp-deployment-success',
          title: 'Deployment Success',
          subtitle: 'FlowLine release metrics',
          icon: 'Rocket',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '96%', label: 'success rate' },
          extraRows: [
            { label: 'Last 30 days', value: '28/29' },
            { label: 'Avg deploy time', value: '12 min' },
          ],
          statusLine: '↑ 2% from last month',
          actions: [
            { label: 'Deployment Logs', icon: 'FileText' },
            { label: 'Pipeline Status', icon: 'Activity' },
          ],
        },
        {
          id: 'fp-pipeline-health',
          title: 'Pipeline Health',
          subtitle: 'FlowLine CI/CD status',
          icon: 'GitBranch',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '98%', label: 'healthy' },
          description: 'All pipelines passing. 2 minor warnings.',
          statusLine: 'Last failure: 15 days ago',
          actions: [
            { label: 'Pipeline Dashboard', icon: 'BarChart3' },
            { label: 'Fix Warnings', icon: 'Wrench' },
          ],
        },
        {
          id: 'fp-environment-status',
          title: 'Environment Status',
          subtitle: 'FlowLine deployments',
          icon: 'Server',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'All Green', label: 'environments' },
          extraRows: [
            { label: 'Dev', value: 'v2.1.4' },
            { label: 'Staging', value: 'v2.1.3' },
            { label: 'Prod', value: 'v2.1.2' },
          ],
          statusLine: 'Ready for next release',
          actions: [
            { label: 'Environment Dashboard', icon: 'Monitor' },
            { label: 'Deploy to Staging', icon: 'Upload' },
          ],
        },
      ],
    },
    {
      id: 'flowline-change-management',
      title: '📋 Change Management',
      cards: [
        {
          id: 'fp-change-approval',
          title: 'Change Approval',
          subtitle: 'FlowLine change requests',
          icon: 'CheckCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'approved' },
          extraRows: [
            { label: 'Pending Review', value: '3' },
            { label: 'Avg Approval Time', value: '2.5 days' },
          ],
          statusLine: '1 rejected this week',
          actions: [
            { label: 'Approval Queue', icon: 'ListChecks' },
            { label: 'Review Changes', icon: 'Eye' },
          ],
        },
        {
          id: 'fp-release-frequency',
          title: 'Release Frequency',
          subtitle: 'FlowLine provider release history',
          icon: 'Calendar',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '2.3', label: 'releases/week' },
          description: 'Maintaining bi-weekly major releases.',
          statusLine: 'Target: 2-3 per week',
          actions: [
            { label: 'Release Calendar', icon: 'Calendar' },
            { label: 'Schedule Release', icon: 'Plus' },
          ],
        },
        {
          id: 'fp-rollback-readiness',
          title: 'Rollback Readiness',
          subtitle: 'FlowLine recovery capability',
          icon: 'RotateCcw',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '100%', label: 'rollback ready' },
          description: 'All releases have rollback plans. Last rollback successful.',
          statusLine: 'Tested last week',
          actions: [
            { label: 'Rollback Plans', icon: 'FileText' },
            { label: 'Test Rollback', icon: 'Play' },
          ],
        },
      ],
    },
    {
      id: 'flowline-release-metrics',
      title: '📊 Release Metrics',
      cards: [
        {
          id: 'fp-downtime-impact',
          title: 'Downtime Impact',
          subtitle: 'FlowLine release disruptions',
          icon: 'Clock',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '0.02%', label: 'downtime' },
          extraRows: [
            { label: 'Total downtime', value: '1.2 min' },
            { label: 'Incidents', value: '0' },
          ],
          statusLine: 'Target: <0.1%',
          actions: [
            { label: 'Downtime Report', icon: 'BarChart3' },
            { label: 'Incident Log', icon: 'FileText' },
          ],
        },
        {
          id: 'fp-release-quality',
          title: 'Release Quality',
          subtitle: 'FlowLine post-release metrics',
          icon: 'TrendingUp',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.8', label: 'quality score' },
          description: 'High quality releases with minimal post-deploy issues.',
          statusLine: '↑ 0.2 from last quarter',
          actions: [
            { label: 'Quality Metrics', icon: 'BarChart3' },
            { label: 'Post-Release Review', icon: 'Eye' },
          ],
        },
        {
          id: 'fp-deployment-velocity',
          title: 'Deployment Velocity',
          subtitle: 'FlowLine release speed',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '45 min', label: 'avg deploy time' },
          extraRows: [
            { label: 'Fastest', value: '28 min' },
            { label: 'Slowest', value: '67 min' },
          ],
          statusLine: '↓ 8 min from last month',
          actions: [
            { label: 'Velocity Report', icon: 'BarChart3' },
            { label: 'Optimize Pipeline', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export default flowlineReleaseCards;
