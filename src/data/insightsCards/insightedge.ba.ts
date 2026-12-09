import type { ProjectCardSet } from '../../types';

export const insightedgeInsightsCardsBA: ProjectCardSet = {
  projectName: 'InsightEdge Engine',
  sections: [
    {
      id: 'insightedge-business-intelligence',
      title: '📊 Business Intelligence',
      cards: [
        {
          id: 'insightedge-kpi-tracking',
          title: 'KPI Performance',
          subtitle: 'Key business metrics tracking',
          icon: 'Target',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '87%', label: 'KPIs on target' },
          extraRows: [
            { label: 'Revenue Growth', value: '↑ 15%' },
            { label: 'Customer Satisfaction', value: '4.6/5' },
          ],
          statusLine: '3 KPIs exceeding targets',
          actions: [
            { label: 'KPI Dashboard', icon: 'BarChart3' },
            { label: 'Performance Review', icon: 'FileText' },
          ],
        },
        {
          id: 'insightedge-market-intelligence',
          title: 'Market Intelligence',
          subtitle: 'Competitive and market analysis',
          icon: 'Globe',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '92%', label: 'market coverage' },
          extraRows: [
            { label: 'Competitor Tracking', value: '15 companies' },
            { label: 'Market Share', value: '23%' },
          ],
          statusLine: 'Market position strengthening',
          actions: [
            { label: 'Market Report', icon: 'FileText' },
            { label: 'Competitive Analysis', icon: 'Target' },
          ],
        },
        {
          id: 'insightedge-financial-insights',
          title: 'Financial Insights',
          subtitle: 'Revenue and cost analytics',
          icon: 'DollarSign',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '$12.4M', label: 'quarterly revenue' },
          extraRows: [
            { label: 'Profit Margin', value: '28%' },
            { label: 'Cost Efficiency', value: '94%' },
          ],
          statusLine: '↑ 8% from last quarter',
          actions: [
            { label: 'Financial Dashboard', icon: 'BarChart3' },
            { label: 'Budget Analysis', icon: 'Calculator' },
          ],
        },
      ],
    },
    {
      id: 'insightedge-strategic-insights',
      title: '🔮 Strategic Insights',
      cards: [
        {
          id: 'insightedge-growth-opportunities',
          title: 'Growth Opportunities',
          subtitle: 'Business expansion analysis',
          icon: 'TrendingUp',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '5', label: 'high-potential areas' },
          description: 'New market segments, product lines, and partnership opportunities.',
          statusLine: 'Potential revenue: $18M',
          actions: [
            { label: 'Opportunity Analysis', icon: 'Search' },
            { label: 'Growth Strategy', icon: 'Rocket' },
          ],
        },
        {
          id: 'insightedge-risk-assessment',
          title: 'Strategic Risk Assessment',
          subtitle: 'Business risk identification',
          icon: 'AlertTriangle',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: 'Medium', label: 'overall risk level' },
          extraRows: [
            { label: 'Market Risks', value: '3' },
            { label: 'Operational Risks', value: '2' },
          ],
          statusLine: 'Risk mitigation plans in place',
          actions: [
            { label: 'Risk Register', icon: 'Shield' },
            { label: 'Mitigation Plan', icon: 'Target' },
          ],
        },
        {
          id: 'insightedge-customer-analytics',
          title: 'Customer Analytics',
          subtitle: 'Customer behavior and value insights',
          icon: 'Users',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'customer retention' },
          extraRows: [
            { label: 'Lifetime Value', value: '$45K' },
            { label: 'Churn Risk', value: '3.2%' },
          ],
          statusLine: 'Strong customer loyalty metrics',
          actions: [
            { label: 'Customer Insights', icon: 'BarChart3' },
            { label: 'Retention Strategy', icon: 'Heart' },
          ],
        },
      ],
    },
    {
      id: 'insightedge-executive-recommendations',
      title: '💡 Executive Recommendations',
      cards: [
        {
          id: 'insightedge-digital-transformation',
          title: 'Digital Transformation',
          subtitle: 'Technology modernization strategy',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '7', label: 'transformation initiatives' },
          description: 'Cloud migration, AI integration, and process automation priorities.',
          statusLine: '3-year roadmap defined',
          actions: [
            { label: 'Transformation Plan', icon: 'Map' },
            { label: 'ROI Analysis', icon: 'Calculator' },
          ],
        },
        {
          id: 'insightedge-organizational-insights',
          title: 'Organizational Insights',
          subtitle: 'Workforce and culture analytics',
          icon: 'Building',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '89%', label: 'employee engagement' },
          extraRows: [
            { label: 'Talent Retention', value: '96%' },
            { label: 'Innovation Index', value: '4.2/5' },
          ],
          statusLine: 'High-performing organization',
          actions: [
            { label: 'Culture Survey', icon: 'MessageSquare' },
            { label: 'Development Plan', icon: 'GraduationCap' },
          ],
        },
        {
          id: 'insightedge-sustainability-metrics',
          title: 'Sustainability Metrics',
          subtitle: 'ESG performance tracking',
          icon: 'Leaf',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '76%', label: 'sustainability score' },
          extraRows: [
            { label: 'Carbon Footprint', value: '-12%' },
            { label: 'Diversity Index', value: '4.1/5' },
          ],
          statusLine: 'Above industry average',
          actions: [
            { label: 'Sustainability Report', icon: 'FileText' },
            { label: 'ESG Strategy', icon: 'Target' },
          ],
        },
      ],
    },
  ],
};

export default insightedgeInsightsCardsBA;