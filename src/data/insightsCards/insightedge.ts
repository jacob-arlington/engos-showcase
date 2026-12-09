import type { ProjectCardSet } from '../../types';

export const insightedgeInsightsCards: ProjectCardSet = {
  projectName: 'InsightEdge Engine',
  sections: [
    {
      id: 'insightedge-analytics',
      title: '📊 Data Analytics Performance',
      cards: [
        {
          id: 'insightedge-data-quality',
          title: 'Data Quality Score',
          subtitle: 'Information accuracy and completeness',
          icon: 'Star',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '96%', label: 'quality score' },
          extraRows: [
            { label: 'Data Completeness', value: '98%' },
            { label: 'Accuracy Rate', value: '94%' },
          ],
          statusLine: '↑ 2% from last month',
          actions: [
            { label: 'Quality Dashboard', icon: 'BarChart3' },
            { label: 'Data Cleansing', icon: 'Wrench' },
          ],
        },
        {
          id: 'insightedge-query-performance',
          title: 'Query Performance',
          subtitle: 'Analytics response times',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '1.2s', label: 'avg response time' },
          extraRows: [
            { label: 'Complex Queries', value: '2.8s' },
            { label: 'Cache Hit Rate', value: '87%' },
          ],
          statusLine: 'Within SLA targets',
          actions: [
            { label: 'Performance Monitor', icon: 'Activity' },
            { label: 'Optimization Plan', icon: 'Target' },
          ],
        },
        {
          id: 'insightedge-dashboard-usage',
          title: 'Dashboard Usage',
          subtitle: 'Executive information consumption',
          icon: 'LayoutDashboard',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '1,847', label: 'daily views' },
          extraRows: [
            { label: 'Active Dashboards', value: '23' },
            { label: 'User Engagement', value: '76%' },
          ],
          statusLine: '↑ 15% from last quarter',
          actions: [
            { label: 'Usage Analytics', icon: 'BarChart3' },
            { label: 'Dashboard Optimization', icon: 'Settings' },
          ],
        },
      ],
    },
    {
      id: 'insightedge-predictive',
      title: '🔮 Predictive Analytics',
      cards: [
        {
          id: 'insightedge-trend-analysis',
          title: 'Trend Analysis',
          subtitle: 'Business pattern recognition',
          icon: 'TrendingUp',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '89%', label: 'prediction accuracy' },
          extraRows: [
            { label: 'Revenue Trends', value: '↑ 12%' },
            { label: 'Risk Indicators', value: '3 active' },
          ],
          statusLine: 'Model confidence: High',
          actions: [
            { label: 'Trend Dashboard', icon: 'LineChart' },
            { label: 'Forecast Models', icon: 'Brain' },
          ],
        },
        {
          id: 'insightedge-anomaly-detection',
          title: 'Anomaly Detection',
          subtitle: 'Outlier identification',
          icon: 'AlertTriangle',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '7', label: 'anomalies detected' },
          description: 'Unusual patterns in sales data, inventory levels, and customer behavior.',
          statusLine: '2 require immediate attention',
          actions: [
            { label: 'Anomaly Report', icon: 'FileText' },
            { label: 'Investigation Protocol', icon: 'Search' },
          ],
        },
        {
          id: 'insightedge-ml-models',
          title: 'ML Model Performance',
          subtitle: 'AI algorithm effectiveness',
          icon: 'Brain',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '94%', label: 'model accuracy' },
          extraRows: [
            { label: 'Training Data Quality', value: '96%' },
            { label: 'Model Drift', value: '2.1%' },
          ],
          statusLine: 'All models performing optimally',
          actions: [
            { label: 'Model Monitoring', icon: 'Activity' },
            { label: 'Retraining Schedule', icon: 'Calendar' },
          ],
        },
      ],
    },
    {
      id: 'insightedge-recommendations',
      title: '💡 Intelligence Recommendations',
      cards: [
        {
          id: 'insightedge-data-strategy',
          title: 'Data Strategy Optimization',
          subtitle: 'Information architecture improvements',
          icon: 'Database',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '8', label: 'optimization opportunities' },
          description: 'Data lake consolidation, real-time streaming, and metadata management.',
          statusLine: 'Potential performance gain: 35%',
          actions: [
            { label: 'Data Strategy Plan', icon: 'Map' },
            { label: 'Implementation Roadmap', icon: 'Target' },
          ],
        },
        {
          id: 'insightedge-user-insights',
          title: 'User Insights Enhancement',
          subtitle: 'Executive dashboard improvements',
          icon: 'Users',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '91%', label: 'user satisfaction' },
          extraRows: [
            { label: 'Feature Requests', value: '12 pending' },
            { label: 'Adoption Rate', value: '83%' },
          ],
          statusLine: '↑ 5% from last survey',
          actions: [
            { label: 'User Research', icon: 'MessageSquare' },
            { label: 'UX Enhancement', icon: 'Palette' },
          ],
        },
        {
          id: 'insightedge-integration-opportunities',
          title: 'Integration Opportunities',
          subtitle: 'System connectivity expansion',
          icon: 'Link',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '6', label: 'integration candidates' },
          description: 'ERP systems, CRM platforms, and IoT data sources identified.',
          statusLine: 'Revenue potential: $2.8M',
          actions: [
            { label: 'Integration Analysis', icon: 'Network' },
            { label: 'API Development', icon: 'Code' },
          ],
        },
      ],
    },
  ],
};

export default insightedgeInsightsCards;