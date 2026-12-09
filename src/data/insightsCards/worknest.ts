import type { ProjectCardSet } from '../../types';

export const worknestInsightsCards: ProjectCardSet = {
  projectName: 'WorkNest',
  sections: [
    {
      id: 'worknest-engagement-metrics',
      title: '📊 User Engagement',
      cards: [
        {
          id: 'worknest-active-users',
          title: 'Active User Metrics',
          subtitle: 'Platform utilization statistics',
          icon: 'Users',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '12,847', label: 'monthly active users' },
          extraRows: [
            { label: 'Daily Active', value: '8,923' },
            { label: 'Session Duration', value: '24 min' },
          ],
          statusLine: '↑ 18% from last month',
          actions: [
            { label: 'Engagement Dashboard', icon: 'BarChart3' },
            { label: 'User Analytics', icon: 'TrendingUp' },
          ],
        },
        {
          id: 'worknest-content-interaction',
          title: 'Content Interaction',
          subtitle: 'User-generated content metrics',
          icon: 'FileText',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'content engagement' },
          extraRows: [
            { label: 'Views per Post', value: '127' },
            { label: 'Share Rate', value: '23%' },
          ],
          statusLine: 'High content quality maintained',
          actions: [
            { label: 'Content Analytics', icon: 'BarChart3' },
            { label: 'Content Strategy', icon: 'Target' },
          ],
        },
        {
          id: 'worknest-collaboration-rate',
          title: 'Collaboration Rate',
          subtitle: '30-day participation in one selected Team',
          icon: 'Users',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: 'N/A', label: 'eligible members active' },
          extraRows: [
            { label: 'Active team members', value: 'N/A' },
            { label: 'Eligible team members', value: 'N/A' },
          ],
          statusLine: 'N/A · Connect a Microsoft Team and sync complete activity data',
          actions: [
            { label: 'Collaboration Report', icon: 'Users', onClick: 'teams-participation-report' },
            { label: 'Team Building', icon: 'Heart' },
          ],
        },
      ],
    },
    {
      id: 'worknest-predictive-insights',
      title: '🔮 Predictive Insights',
      cards: [
        {
          id: 'worknest-user-churn-prediction',
          title: 'User Churn Prediction',
          subtitle: 'Retention risk analysis',
          icon: 'AlertTriangle',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '8%', label: 'churn risk' },
          extraRows: [
            { label: 'High Risk Users', value: '1,023' },
            { label: 'Intervention Success', value: '67%' },
          ],
          statusLine: 'Proactive retention program active',
          actions: [
            { label: 'Churn Analysis', icon: 'BarChart3' },
            { label: 'Retention Campaign', icon: 'Target' },
          ],
        },
        {
          id: 'worknest-content-trends',
          title: 'Content Trend Analysis',
          subtitle: 'Popular topics and patterns',
          icon: 'TrendingUp',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '89%', label: 'trend prediction accuracy' },
          description: 'AI-driven content recommendations and trending topic identification.',
          statusLine: 'Content algorithm optimized',
          actions: [
            { label: 'Trend Dashboard', icon: 'LineChart' },
            { label: 'Content Planning', icon: 'Calendar' },
          ],
        },
        {
          id: 'worknest-network-analysis',
          title: 'Network Analysis',
          subtitle: 'User connection patterns',
          icon: 'Network',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '4.2', label: 'avg connections per user' },
          extraRows: [
            { label: 'Network Density', value: '78%' },
            { label: 'Community Clusters', value: '23 identified' },
          ],
          statusLine: 'Strong network effects observed',
          actions: [
            { label: 'Network Map', icon: 'Map' },
            { label: 'Community Building', icon: 'Users' },
          ],
        },
      ],
    },
    {
      id: 'worknest-platform-recommendations',
      title: '💡 Platform Recommendations',
      cards: [
        {
          id: 'worknest-feature-optimization',
          title: 'Feature Optimization',
          subtitle: 'Usage pattern analysis',
          icon: 'Settings',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '12', label: 'optimization opportunities' },
          description: 'Mobile app improvements, search enhancements, and notification systems.',
          statusLine: 'Expected engagement boost: 25%',
          actions: [
            { label: 'Feature Analytics', icon: 'BarChart3' },
            { label: 'Development Roadmap', icon: 'Map' },
          ],
        },
        {
          id: 'worknest-personalization',
          title: 'Personalization Engine',
          subtitle: 'AI-driven user experience',
          icon: 'Brain',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '92%', label: 'personalization accuracy' },
          extraRows: [
            { label: 'Content Recommendations', value: '87%' },
            { label: 'User Satisfaction', value: '4.6/5' },
          ],
          statusLine: 'AI model performing optimally',
          actions: [
            { label: 'Personalization Dashboard', icon: 'Brain' },
            { label: 'Model Training', icon: 'GraduationCap' },
          ],
        },
        {
          id: 'worknest-scalability-planning',
          title: 'Scalability Planning',
          subtitle: 'Growth capacity analysis',
          icon: 'Expand',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '85%', label: 'current capacity utilization' },
          description: 'Infrastructure scaling needed for 3x user growth. CDN optimization required.',
          statusLine: 'Scaling threshold: 6 months',
          actions: [
            { label: 'Capacity Report', icon: 'BarChart3' },
            { label: 'Infrastructure Plan', icon: 'Server' },
          ],
        },
      ],
    },
  ],
};

export default worknestInsightsCards;
