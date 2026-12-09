import type { ProjectCardSet } from '../../types';

export const erpUpgradeQ2InsightsCardsBA: ProjectCardSet = {
  projectName: 'ERP Upgrade Q2',
  sections: [
    {
      id: 'erp-business-benefits',
      title: '📊 Business Benefits',
      cards: [
        {
          id: 'erp-roi-analysis',
          title: 'ROI Analysis',
          subtitle: 'Investment return metrics',
          icon: 'DollarSign',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '312%', label: 'ROI achieved' },
          extraRows: [
            { label: 'Payback Period', value: '18 months' },
            { label: 'NPV', value: '$8.7M' },
          ],
          statusLine: 'Exceptional financial returns',
          actions: [
            { label: 'ROI Dashboard', icon: 'BarChart3' },
            { label: 'Financial Analysis', icon: 'Calculator' },
          ],
        },
        {
          id: 'erp-competitive-advantage',
          title: 'Competitive Advantage',
          subtitle: 'Market position improvement',
          icon: 'Target',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '1st', label: 'quartile performance' },
          extraRows: [
            { label: 'Operational Efficiency', value: 'Top 25%' },
            { label: 'Customer Satisfaction', value: '4.8/5' },
          ],
          statusLine: 'Market leadership position',
          actions: [
            { label: 'Competitive Analysis', icon: 'BarChart3' },
            { label: 'Strategy Planning', icon: 'Target' },
          ],
        },
        {
          id: 'erp-business-transformation',
          title: 'Business Transformation',
          subtitle: 'Organizational change impact',
          icon: 'Zap',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '89%', label: 'transformation success' },
          extraRows: [
            { label: 'Process Standardization', value: '96%' },
            { label: 'Digital Maturity', value: 'Level 4' },
          ],
          statusLine: 'Digital transformation achieved',
          actions: [
            { label: 'Transformation Report', icon: 'FileText' },
            { label: 'Change Metrics', icon: 'TrendingUp' },
          ],
        },
      ],
    },
    {
      id: 'erp-strategic-insights',
      title: '🔮 Strategic Insights',
      cards: [
        {
          id: 'erp-growth-enablement',
          title: 'Growth Enablement',
          subtitle: 'Business expansion capabilities',
          icon: 'TrendingUp',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '67%', label: 'growth capacity increase' },
          extraRows: [
            { label: 'Market Expansion', value: '3x potential' },
            { label: 'Product Innovation', value: '45% faster' },
          ],
          statusLine: 'Scalable growth foundation',
          actions: [
            { label: 'Growth Strategy', icon: 'Rocket' },
            { label: 'Capacity Planning', icon: 'Calendar' },
          ],
        },
        {
          id: 'erp-risk-reduction',
          title: 'Risk Reduction',
          subtitle: 'Business continuity improvement',
          icon: 'Shield',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '78%', label: 'risk mitigation' },
          extraRows: [
            { label: 'System Downtime', value: '-95%' },
            { label: 'Data Loss Prevention', value: '99.9%' },
          ],
          statusLine: 'Enterprise risk significantly reduced',
          actions: [
            { label: 'Risk Assessment', icon: 'AlertTriangle' },
            { label: 'Continuity Planning', icon: 'Shield' },
          ],
        },
        {
          id: 'erp-innovation-acceleration',
          title: 'Innovation Acceleration',
          subtitle: 'Technology-driven innovation',
          icon: 'Lightbulb',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '234%', label: 'innovation speed increase' },
          extraRows: [
            { label: 'Time to Market', value: '-68%' },
            { label: 'Product Launches', value: '3x rate' },
          ],
          statusLine: 'Innovation capabilities transformed',
          actions: [
            { label: 'Innovation Metrics', icon: 'BarChart3' },
            { label: 'R&D Strategy', icon: 'Flask' },
          ],
        },
      ],
    },
    {
      id: 'erp-strategic-recommendations',
      title: '💡 Strategic Recommendations',
      cards: [
        {
          id: 'erp-ecosystem-expansion',
          title: 'Ecosystem Expansion',
          subtitle: 'Platform and partnership growth',
          icon: 'Network',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '15', label: 'ecosystem opportunities' },
          description: 'App marketplace, partner integrations, and industry-specific solutions.',
          statusLine: 'Platform value: $12M potential',
          actions: [
            { label: 'Ecosystem Strategy', icon: 'Map' },
            { label: 'Partnership Development', icon: 'Handshake' },
          ],
        },
        {
          id: 'erp-digital-workplace',
          title: 'Digital Workplace',
          subtitle: 'Employee experience transformation',
          icon: 'Building',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '92%', label: 'employee satisfaction' },
          extraRows: [
            { label: 'Productivity Gains', value: '34%' },
            { label: 'Work-life Balance', value: '4.6/5' },
          ],
          statusLine: 'Modern workplace achieved',
          actions: [
            { label: 'Workplace Analytics', icon: 'BarChart3' },
            { label: 'Experience Design', icon: 'Palette' },
          ],
        },
        {
          id: 'erp-future-readiness',
          title: 'Future Readiness',
          subtitle: 'Next-generation capabilities',
          icon: 'Eye',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '87%', label: 'future-ready score' },
          description: 'AI integration, IoT connectivity, and advanced analytics capabilities.',
          statusLine: 'Prepared for industry 4.0',
          actions: [
            { label: 'Future Tech Assessment', icon: 'Search' },
            { label: 'Innovation Roadmap', icon: 'Map' },
          ],
        },
      ],
    },
  ],
};

export default erpUpgradeQ2InsightsCardsBA;