import type { ProjectCardSet } from '../../types';

export const flowlineInsightsCards: ProjectCardSet = {
  projectName: 'FlowLine',
  sections: [
    {
      id: 'flowline-metrics',
      title: '📊 Workflow Metrics',
      cards: [
        {
          id: 'fp-process-efficiency',
          title: 'Process Efficiency',
          subtitle: 'End-to-end workflow performance',
          icon: 'Zap',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'efficiency rate' },
          extraRows: [
            { label: 'Avg Processing Time', value: '2.3 min' },
            { label: 'Automation Rate', value: '87%' },
          ],
          statusLine: '↑ 5% from last month',
          actions: [
            { label: 'Efficiency Dashboard', icon: 'BarChart3' },
            { label: 'Optimization Report', icon: 'Target' },
          ],
        },
        {
          id: 'fp-user-adoption',
          title: 'User Adoption',
          subtitle: 'Platform utilization metrics',
          icon: 'Users',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '78%', label: 'active users' },
          extraRows: [
            { label: 'Daily Active Users', value: '1,247' },
            { label: 'Feature Usage', value: '65%' },
          ],
          statusLine: '↑ 12% from last quarter',
          actions: [
            { label: 'Adoption Analytics', icon: 'TrendingUp' },
            { label: 'User Engagement', icon: 'Heart' },
          ],
        },
        {
          id: 'fp-bottleneck-analysis',
          title: 'Bottleneck Analysis',
          subtitle: 'Workflow constraint identification',
          icon: 'AlertTriangle',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '3', label: 'critical bottlenecks' },
          description: 'Approval stage 2, document upload, and validation steps showing delays.',
          statusLine: 'Impact: +45 min avg processing',
          actions: [
            { label: 'Bottleneck Map', icon: 'Map' },
            { label: 'Resolution Plan', icon: 'Wrench' },
          ],
        },
      ],
    },
    {
      id: 'flowline-predictive',
      title: '🔮 Predictive Insights',
      cards: [
        {
          id: 'fp-demand-forecast',
          title: 'Demand Forecast',
          subtitle: 'Workflow volume predictions',
          icon: 'TrendingUp',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '23%', label: 'increase expected' },
          extraRows: [
            { label: 'Peak Hours', value: '9-11 AM' },
            { label: 'Seasonal Trend', value: '↑ Q4' },
          ],
          statusLine: 'Model accuracy: 89%',
          actions: [
            { label: 'Forecast Dashboard', icon: 'BarChart3' },
            { label: 'Capacity Planning', icon: 'Calendar' },
          ],
        },
        {
          id: 'fp-risk-prediction',
          title: 'Risk Prediction',
          subtitle: 'Failure point identification',
          icon: 'Shield',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '12%', label: 'failure risk' },
          description: 'High-risk areas: integration points, peak load periods.',
          statusLine: '2 critical risks identified',
          actions: [
            { label: 'Risk Assessment', icon: 'AlertTriangle' },
            { label: 'Mitigation Strategies', icon: 'Shield' },
          ],
        },
        {
          id: 'fp-performance-trends',
          title: 'Performance Trends',
          subtitle: 'Long-term efficiency patterns',
          icon: 'LineChart',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '96%', label: 'trend accuracy' },
          extraRows: [
            { label: 'Improvement Rate', value: '+2.1%/month' },
            { label: 'Stability Score', value: '92%' },
          ],
          statusLine: 'Positive trajectory maintained',
          actions: [
            { label: 'Trend Analysis', icon: 'LineChart' },
            { label: 'Future Projections', icon: 'Eye' },
          ],
        },
      ],
    },
    {
      id: 'flowline-recommendations',
      title: '💡 Data-Driven Recommendations',
      cards: [
        {
          id: 'fp-automation-opportunities',
          title: 'Automation Opportunities',
          subtitle: 'Process optimization suggestions',
          icon: 'Bot',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '5', label: 'high-impact automations' },
          description: 'Document verification, approval routing, and notification systems.',
          statusLine: 'Potential time savings: 340 hours/month',
          actions: [
            { label: 'Automation Roadmap', icon: 'Map' },
            { label: 'ROI Calculator', icon: 'Calculator' },
          ],
        },
        {
          id: 'fp-ux-improvements',
          title: 'UX Improvements',
          subtitle: 'User experience enhancements',
          icon: 'Smile',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '87%', label: 'satisfaction score' },
          extraRows: [
            { label: 'Drop-off Points', value: '3 identified' },
            { label: 'Completion Rate', value: '94%' },
          ],
          statusLine: '↑ 3% from last survey',
          actions: [
            { label: 'UX Analytics', icon: 'BarChart3' },
            { label: 'Improvement Plan', icon: 'Target' },
          ],
        },
        {
          id: 'fp-scalability-insights',
          title: 'Scalability Insights',
          subtitle: 'Growth capacity analysis',
          icon: 'Expand',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '85%', label: 'current capacity' },
          description: 'System can handle 2.3x current load. Memory optimization needed.',
          statusLine: 'Scaling threshold: 3 months',
          actions: [
            { label: 'Capacity Report', icon: 'BarChart3' },
            { label: 'Scaling Plan', icon: 'ArrowUp' },
          ],
        },
      ],
    },
  ],
};

export default flowlineInsightsCards;