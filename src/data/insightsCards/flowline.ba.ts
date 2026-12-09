import type { ProjectCardSet } from '../../types';

export const flowlineInsightsCardsBA: ProjectCardSet = {
  projectName: 'FlowLine',
  sections: [
    {
      id: 'flowline-business-metrics',
      title: '📊 Business Performance',
      cards: [
        {
          id: 'fp-business-value',
          title: 'Business Value Delivered',
          subtitle: 'ROI and efficiency gains',
          icon: 'DollarSign',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '$2.4M', label: 'annual savings' },
          extraRows: [
            { label: 'Process Cost Reduction', value: '34%' },
            { label: 'Time to Market', value: '-45%' },
          ],
          statusLine: '↑ 18% from last quarter',
          actions: [
            { label: 'ROI Dashboard', icon: 'BarChart3' },
            { label: 'Value Analysis', icon: 'TrendingUp' },
          ],
        },
        {
          id: 'fp-stakeholder-satisfaction',
          title: 'Stakeholder Satisfaction',
          subtitle: 'Business user feedback',
          icon: 'Star',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '4.6', label: 'out of 5' },
          extraRows: [
            { label: 'Ease of Use', value: '4.8' },
            { label: 'Reliability', value: '4.4' },
          ],
          statusLine: '↑ 0.3 from last survey',
          actions: [
            { label: 'Feedback Analytics', icon: 'MessageSquare' },
            { label: 'Improvement Roadmap', icon: 'Map' },
          ],
        },
        {
          id: 'fp-compliance-metrics',
          title: 'Compliance Metrics',
          subtitle: 'Regulatory adherence',
          icon: 'Shield',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '98%', label: 'compliance rate' },
          extraRows: [
            { label: 'Audit Success', value: '100%' },
            { label: 'Violation Incidents', value: '0' },
          ],
          statusLine: 'Zero violations this quarter',
          actions: [
            { label: 'Compliance Report', icon: 'FileCheck' },
            { label: 'Risk Assessment', icon: 'AlertTriangle' },
          ],
        },
      ],
    },
    {
      id: 'flowline-predictive-business',
      title: '🔮 Business Intelligence',
      cards: [
        {
          id: 'fp-market-demand',
          title: 'Market Demand Forecast',
          subtitle: 'Business opportunity analysis',
          icon: 'TrendingUp',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '28%', label: 'growth opportunity' },
          extraRows: [
            { label: 'Market Size', value: '$45M' },
            { label: 'Competitive Advantage', value: 'High' },
          ],
          statusLine: 'Expansion potential identified',
          actions: [
            { label: 'Market Analysis', icon: 'BarChart3' },
            { label: 'Strategy Planning', icon: 'Target' },
          ],
        },
        {
          id: 'fp-customer-insights',
          title: 'Customer Insights',
          subtitle: 'User behavior patterns',
          icon: 'Users',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '92%', label: 'retention rate' },
          extraRows: [
            { label: 'Satisfaction Score', value: '4.7' },
            { label: 'Usage Frequency', value: 'Daily' },
          ],
          statusLine: 'Strong customer loyalty',
          actions: [
            { label: 'Customer Analytics', icon: 'BarChart3' },
            { label: 'Retention Strategy', icon: 'Heart' },
          ],
        },
        {
          id: 'fp-competitive-analysis',
          title: 'Competitive Analysis',
          subtitle: 'Market position insights',
          icon: 'Target',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '1st', label: 'market position' },
          description: 'Leading in workflow efficiency and user adoption metrics.',
          statusLine: '15% ahead of competitors',
          actions: [
            { label: 'Competitive Report', icon: 'FileText' },
            { label: 'Positioning Strategy', icon: 'Map' },
          ],
        },
      ],
    },
    {
      id: 'flowline-business-recommendations',
      title: '💡 Strategic Recommendations',
      cards: [
        {
          id: 'fp-expansion-opportunities',
          title: 'Expansion Opportunities',
          subtitle: 'Business growth strategies',
          icon: 'Expand',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '3', label: 'high-potential markets' },
          description: 'Healthcare, finance, and manufacturing sectors identified.',
          statusLine: 'Potential revenue: $8.2M',
          actions: [
            { label: 'Market Research', icon: 'Search' },
            { label: 'Go-to-Market Plan', icon: 'Rocket' },
          ],
        },
        {
          id: 'fp-partnerships',
          title: 'Strategic Partnerships',
          subtitle: 'Ecosystem expansion',
          icon: 'Handshake',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '5', label: 'potential partners' },
          extraRows: [
            { label: 'Synergy Score', value: '89%' },
            { label: 'Revenue Potential', value: '$3.1M' },
          ],
          statusLine: 'Partnership pipeline active',
          actions: [
            { label: 'Partner Analysis', icon: 'Users' },
            { label: 'Collaboration Plan', icon: 'Target' },
          ],
        },
        {
          id: 'fp-innovation-roadmap',
          title: 'Innovation Roadmap',
          subtitle: 'Future capability planning',
          icon: 'Lightbulb',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '12', label: 'innovation initiatives' },
          description: 'AI integration, mobile expansion, and API ecosystem development.',
          statusLine: '3 initiatives in development',
          actions: [
            { label: 'Innovation Lab', icon: 'Flask' },
            { label: 'R&D Planning', icon: 'Calendar' },
          ],
        },
      ],
    },
  ],
};

export default flowlineInsightsCardsBA;