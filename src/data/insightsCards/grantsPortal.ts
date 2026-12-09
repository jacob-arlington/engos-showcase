import type { ProjectCardSet } from '../../types';

export const grantsPortalInsightsCards: ProjectCardSet = {
  projectName: 'GovGrants Portal',
  sections: [
    {
      id: 'govgrants-portal-usage',
      title: '📊 Portal Usage Analytics',
      cards: [
        {
          id: 'govgrants-user-engagement',
          title: 'User Engagement',
          subtitle: 'Portal interaction metrics',
          icon: 'Users',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '15,632', label: 'active businesses' },
          extraRows: [
            { label: 'Monthly Visitors', value: '89,421' },
            { label: 'Session Duration', value: '8.5 min' },
          ],
          statusLine: '↑ 22% from last quarter',
          actions: [
            { label: 'Usage Dashboard', icon: 'BarChart3' },
            { label: 'User Experience', icon: 'Smile' },
          ],
        },
        {
          id: 'govgrants-application-processing',
          title: 'Application Processing',
          subtitle: 'Service request efficiency',
          icon: 'FileCheck',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'processing efficiency' },
          extraRows: [
            { label: 'Avg Processing Time', value: '3.2 days' },
            { label: 'Auto-approval Rate', value: '67%' },
          ],
          statusLine: 'Streamlined application workflow',
          actions: [
            { label: 'Processing Analytics', icon: 'BarChart3' },
            { label: 'Automation Optimization', icon: 'Bot' },
          ],
        },
        {
          id: 'govgrants-service-utilization',
          title: 'Service Utilization',
          subtitle: 'Platform feature adoption',
          icon: 'Settings',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '78%', label: 'service adoption' },
          extraRows: [
            { label: 'Grant Applications', value: '12,345' },
            { label: 'Consultation Requests', value: '8,921' },
          ],
          statusLine: 'High service engagement',
          actions: [
            { label: 'Service Analytics', icon: 'BarChart3' },
            { label: 'Feature Enhancement', icon: 'Target' },
          ],
        },
      ],
    },
    {
      id: 'govgrants-business-insights',
      title: '🔮 Business Development Insights',
      cards: [
        {
          id: 'govgrants-economic-impact',
          title: 'Economic Impact Analysis',
          subtitle: 'Business growth metrics',
          icon: 'DollarSign',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '$2.8B', label: 'economic value created' },
          extraRows: [
            { label: 'Jobs Created', value: '45,231' },
            { label: 'Investment Attracted', value: '$1.2B' },
          ],
          statusLine: 'Significant economic contribution',
          actions: [
            { label: 'Impact Report', icon: 'FileText' },
            { label: 'Growth Analytics', icon: 'TrendingUp' },
          ],
        },
        {
          id: 'govgrants-sector-analysis',
          title: 'Sector Performance',
          subtitle: 'Industry-specific insights',
          icon: 'BarChart3',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '12', label: 'high-growth sectors' },
          description: 'Digital services, fintech, and e-commerce showing strongest growth.',
          statusLine: 'Sector diversification achieved',
          actions: [
            { label: 'Sector Dashboard', icon: 'BarChart3' },
            { label: 'Investment Strategy', icon: 'Target' },
          ],
        },
        {
          id: 'govgrants-success-prediction',
          title: 'Success Prediction',
          subtitle: 'Business outcome forecasting',
          icon: 'Brain',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '87%', label: 'prediction accuracy' },
          extraRows: [
            { label: 'Success Rate', value: '76%' },
            { label: 'Risk Mitigation', value: '89%' },
          ],
          statusLine: 'AI-driven decision support',
          actions: [
            { label: 'Prediction Model', icon: 'Brain' },
            { label: 'Success Factors', icon: 'Target' },
          ],
        },
      ],
    },
    {
      id: 'govgrants-portal-recommendations',
      title: '💡 Portal Optimization',
      cards: [
        {
          id: 'govgrants-digital-transformation',
          title: 'Digital Transformation',
          subtitle: 'Technology modernization',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '9', label: 'transformation initiatives' },
          description: 'API ecosystem, mobile app, and AI-powered services implementation.',
          statusLine: 'Expected user growth: 40%',
          actions: [
            { label: 'Digital Roadmap', icon: 'Map' },
            { label: 'Technology Assessment', icon: 'Search' },
          ],
        },
        {
          id: 'govgrants-user-experience',
          title: 'User Experience Enhancement',
          subtitle: 'Interface and usability improvements',
          icon: 'Smile',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '4.4', label: 'user satisfaction out of 5' },
          extraRows: [
            { label: 'Task Completion', value: '92%' },
            { label: 'Error Reduction', value: '35%' },
          ],
          statusLine: '↑ 0.3 from last survey',
          actions: [
            { label: 'UX Analytics', icon: 'BarChart3' },
            { label: 'Design Improvements', icon: 'Palette' },
          ],
        },
        {
          id: 'govgrants-data-integration',
          title: 'Data Integration',
          subtitle: 'Connected-source synchronization status',
          icon: 'Link',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: 'N/A', label: 'completed latest syncs' },
          description: 'N/A · No connected-source sync outcomes are available yet.',
          statusLine: 'N/A · Connect and sync providers to show their latest outcomes.',
          actions: [
            { label: 'Integration Hub', icon: 'Network' },
            { label: 'API Development', icon: 'Code' },
          ],
        },
      ],
    },
  ],
};

export default grantsPortalInsightsCards;
