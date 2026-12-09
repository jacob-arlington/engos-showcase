import type { ProjectCardSet } from '../../types';

export const erpUpgradeQ2InsightsCards: ProjectCardSet = {
  projectName: 'ERP Upgrade Q2',
  sections: [
    {
      id: 'erp-system-performance',
      title: '📊 System Performance',
      cards: [
        {
          id: 'erp-system-reliability',
          title: 'System Reliability',
          subtitle: 'Uptime and stability metrics',
          icon: 'Shield',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '99.7%', label: 'system uptime' },
          extraRows: [
            { label: 'Mean Time Between Failures', value: '45 days' },
            { label: 'Recovery Time', value: '4.2 min' },
          ],
          statusLine: 'Enterprise-grade reliability achieved',
          actions: [
            { label: 'Reliability Dashboard', icon: 'BarChart3' },
            { label: 'Maintenance Schedule', icon: 'Calendar' },
          ],
        },
        {
          id: 'erp-performance-metrics',
          title: 'Performance Metrics',
          subtitle: 'System response and throughput',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '1.8s', label: 'avg response time' },
          extraRows: [
            { label: 'Transaction Volume', value: '2.1M/day' },
            { label: 'Concurrent Users', value: '8,942' },
          ],
          statusLine: 'Performance targets exceeded',
          actions: [
            { label: 'Performance Monitoring', icon: 'Activity' },
            { label: 'Optimization Plan', icon: 'Target' },
          ],
        },
        {
          id: 'erp-data-integrity',
          title: 'Data Integrity',
          subtitle: 'Information accuracy and consistency',
          icon: 'Database',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '99.9%', label: 'data accuracy' },
          extraRows: [
            { label: 'Validation Rules', value: '1,247 active' },
            { label: 'Error Rate', value: '0.01%' },
          ],
          statusLine: 'Exceptional data quality maintained',
          actions: [
            { label: 'Data Quality Report', icon: 'FileText' },
            { label: 'Integrity Monitoring', icon: 'Shield' },
          ],
        },
      ],
    },
    {
      id: 'erp-business-impact',
      title: '🔮 Business Impact Analysis',
      cards: [
        {
          id: 'erp-process-efficiency',
          title: 'Process Efficiency Gains',
          subtitle: 'Operational improvement metrics',
          icon: 'TrendingUp',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '42%', label: 'efficiency improvement' },
          extraRows: [
            { label: 'Order Processing', value: '-35%' },
            { label: 'Inventory Management', value: '-28%' },
          ],
          statusLine: 'Significant operational gains',
          actions: [
            { label: 'Efficiency Analytics', icon: 'BarChart3' },
            { label: 'Process Optimization', icon: 'Target' },
          ],
        },
        {
          id: 'erp-user-adoption',
          title: 'User Adoption Rates',
          subtitle: 'System utilization analytics',
          icon: 'Users',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '87%', label: 'user adoption' },
          extraRows: [
            { label: 'Training Completion', value: '94%' },
            { label: 'Feature Utilization', value: '76%' },
          ],
          statusLine: 'Strong user engagement achieved',
          actions: [
            { label: 'Adoption Dashboard', icon: 'BarChart3' },
            { label: 'Change Management', icon: 'Users' },
          ],
        },
        {
          id: 'erp-cost-savings',
          title: 'Cost Savings Analysis',
          subtitle: 'Financial impact assessment',
          icon: 'DollarSign',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '$3.2M', label: 'annual savings' },
          extraRows: [
            { label: 'Operational Costs', value: '-31%' },
            { label: 'Error Reduction', value: '-45%' },
          ],
          statusLine: 'Strong ROI demonstrated',
          actions: [
            { label: 'Cost Analysis', icon: 'Calculator' },
            { label: 'ROI Report', icon: 'FileText' },
          ],
        },
      ],
    },
    {
      id: 'erp-upgrade-recommendations',
      title: '💡 Upgrade Recommendations',
      cards: [
        {
          id: 'erp-feature-enhancements',
          title: 'Feature Enhancements',
          subtitle: 'System capability improvements',
          icon: 'Settings',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '18', label: 'enhancement opportunities' },
          description: 'Mobile access, advanced analytics, and AI-powered automation features.',
          statusLine: 'Expected adoption boost: 25%',
          actions: [
            { label: 'Feature Roadmap', icon: 'Map' },
            { label: 'Enhancement Planning', icon: 'Target' },
          ],
        },
        {
          id: 'erp-integration-opportunities',
          title: 'Integration Opportunities',
          subtitle: 'System connectivity expansion',
          icon: 'Link',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '12', label: 'integration candidates' },
          description: 'CRM, SCM, and BI systems integration for end-to-end business visibility.',
          statusLine: 'Data flow efficiency: 78%',
          actions: [
            { label: 'Integration Analysis', icon: 'Network' },
            { label: 'API Development', icon: 'Code' },
          ],
        },
        {
          id: 'erp-scalability-planning',
          title: 'Scalability Planning',
          subtitle: 'Future growth capacity',
          icon: 'Expand',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '92%', label: 'current capacity' },
          description: 'System can handle 3x current load. Cloud migration and microservices recommended.',
          statusLine: 'Growth-ready architecture',
          actions: [
            { label: 'Scalability Assessment', icon: 'BarChart3' },
            { label: 'Architecture Planning', icon: 'Building' },
          ],
        },
      ],
    },
  ],
};

export default erpUpgradeQ2InsightsCards;