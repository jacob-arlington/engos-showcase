import type { ProjectCardSet } from '../../types';

export const erpUpgradeQ2ReleaseCards: ProjectCardSet = {
  projectName: 'ERP Upgrade Q2',
  sections: [
    {
      id: 'erp-deployment',
      title: '🚀 Deployment & Pipelines',
      cards: [
        {
          id: 'erp-deployment-success',
          title: 'Deployment Success',
          subtitle: 'ERP Upgrade Q2 release metrics',
          icon: 'Rocket',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '92%', label: 'success rate' },
          extraRows: [
            { label: 'Last 30 days', value: '25/27' },
            { label: 'Avg deploy time', value: '42 min' },
          ],
          statusLine: '↑ 1% from last month',
          actions: [
            { label: 'Deployment Logs', icon: 'FileText' },
            { label: 'Pipeline Status', icon: 'Activity' },
          ],
        },
        {
          id: 'erp-pipeline-health',
          title: 'Pipeline Health',
          subtitle: 'ERP Upgrade Q2 CI/CD status',
          icon: 'GitBranch',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'healthy' },
          description: 'Stable pipelines with comprehensive enterprise testing.',
          statusLine: 'Performance testing optimized',
          actions: [
            { label: 'Pipeline Dashboard', icon: 'BarChart3' },
            { label: 'View Test Results', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'erp-environment-status',
          title: 'Environment Status',
          subtitle: 'ERP Upgrade Q2 deployments',
          icon: 'Server',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'All Green', label: 'environments' },
          extraRows: [
            { label: 'Dev', value: 'v4.1.2' },
            { label: 'Staging', value: 'v4.1.1' },
            { label: 'Prod', value: 'v4.0.9' },
          ],
          statusLine: 'Production ready for upgrade window',
          actions: [
            { label: 'Environment Dashboard', icon: 'Monitor' },
            { label: 'Schedule Prod Deploy', icon: 'Calendar' },
          ],
        },
      ],
    },
    {
      id: 'erp-change-management',
      title: '📋 Change Management',
      cards: [
        {
          id: 'erp-change-approval',
          title: 'Change Approval',
          subtitle: 'ERP Upgrade Q2 change requests',
          icon: 'CheckCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '95%', label: 'approved' },
          extraRows: [
            { label: 'Pending Review', value: '3' },
            { label: 'Avg Approval Time', value: '3.5 days' },
          ],
          statusLine: 'CAB meetings running smoothly',
          actions: [
            { label: 'Approval Queue', icon: 'ListChecks' },
            { label: 'Review Changes', icon: 'Eye' },
          ],
        },
        {
          id: 'erp-release-frequency',
          title: 'Release Frequency',
          subtitle: 'ERP Upgrade Q2 provider release history',
          icon: 'Calendar',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '1.6', label: 'releases/week' },
          description: 'Controlled releases with extensive testing and validation.',
          statusLine: 'Target: 1-2 per week',
          actions: [
            { label: 'Release Calendar', icon: 'Calendar' },
            { label: 'Schedule Release', icon: 'Plus' },
          ],
        },
        {
          id: 'erp-rollback-readiness',
          title: 'Rollback Readiness',
          subtitle: 'ERP Upgrade Q2 recovery capability',
          icon: 'RotateCcw',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '98%', label: 'rollback ready' },
          description: 'Comprehensive rollback plans with data migration reversibility.',
          statusLine: 'Quarterly rollback drills completed',
          actions: [
            { label: 'Rollback Plans', icon: 'FileText' },
            { label: 'Test Rollback', icon: 'Play' },
          ],
        },
      ],
    },
    {
      id: 'erp-release-metrics',
      title: '📊 Release Metrics',
      cards: [
        {
          id: 'erp-downtime-impact',
          title: 'Downtime Impact',
          subtitle: 'ERP Upgrade Q2 release disruptions',
          icon: 'Clock',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '0.05%', label: 'downtime' },
          extraRows: [
            { label: 'Total downtime', value: '2.9 min' },
            { label: 'Incidents', value: '0' },
          ],
          statusLine: 'Target: <0.1%',
          actions: [
            { label: 'Downtime Report', icon: 'BarChart3' },
            { label: 'Incident Log', icon: 'FileText' },
          ],
        },
        {
          id: 'erp-release-quality',
          title: 'Release Quality',
          subtitle: 'ERP Upgrade Q2 post-release metrics',
          icon: 'TrendingUp',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.7', label: 'quality score' },
          description: 'High quality releases with thorough enterprise validation.',
          statusLine: '↑ 0.2 from last quarter',
          actions: [
            { label: 'Quality Metrics', icon: 'BarChart3' },
            { label: 'Post-Release Review', icon: 'Eye' },
          ],
        },
        {
          id: 'erp-deployment-velocity',
          title: 'Deployment Velocity',
          subtitle: 'ERP Upgrade Q2 release speed',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '55 min', label: 'avg deploy time' },
          extraRows: [
            { label: 'Fastest', value: '38 min' },
            { label: 'Slowest', value: '78 min' },
          ],
          statusLine: '↓ 7 min from last month',
          actions: [
            { label: 'Velocity Report', icon: 'BarChart3' },
            { label: 'Optimize Pipeline', icon: 'Settings' },
          ],
        },
      ],
    },
  ],
};

export default erpUpgradeQ2ReleaseCards;
