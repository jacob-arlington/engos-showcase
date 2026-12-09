import type { ProjectCardSet } from '../../types';

export const worknestInsightsCardsBA: ProjectCardSet = {
  projectName: 'WorkNest',
  sections: [
    {
      id: 'worknest-business-value',
      title: '📊 Business Value',
      cards: [
        {
          id: 'worknest-roi-metrics',
          title: 'Platform ROI',
          subtitle: 'Investment return analysis',
          icon: 'DollarSign',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.2x', label: 'ROI achieved' },
          extraRows: [
            { label: 'Annual Savings', value: '$3.8M' },
            { label: 'Productivity Gains', value: '32%' },
          ],
          statusLine: 'Strong business case validated',
          actions: [
            { label: 'ROI Analysis', icon: 'Calculator' },
            { label: 'Value Proposition', icon: 'Target' },
          ],
        },
        {
          id: 'worknest-adoption-impact',
          title: 'Adoption Business Impact',
          subtitle: 'Organizational transformation metrics',
          icon: 'TrendingUp',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '89%', label: 'employee adoption' },
          extraRows: [
            { label: 'Knowledge Sharing', value: '↑ 45%' },
            { label: 'Innovation Rate', value: '↑ 28%' },
          ],
          statusLine: 'Transformational impact achieved',
          actions: [
            { label: 'Impact Assessment', icon: 'BarChart3' },
            { label: 'Change Management', icon: 'Users' },
          ],
        },
        {
          id: 'worknest-cost-efficiency',
          title: 'Cost Efficiency',
          subtitle: 'Operational cost optimization',
          icon: 'Receipt',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '$2.1M', label: 'annual cost savings' },
          extraRows: [
            { label: 'IT Infrastructure', value: '-35%' },
            { label: 'Administrative Costs', value: '-42%' },
          ],
          statusLine: 'Significant efficiency gains',
          actions: [
            { label: 'Cost Analysis', icon: 'Calculator' },
            { label: 'Efficiency Report', icon: 'FileText' },
          ],
        },
      ],
    },
    {
      id: 'worknest-market-strategy',
      title: '🔮 Market Strategy',
      cards: [
        {
          id: 'worknest-market-opportunities',
          title: 'Market Expansion',
          subtitle: 'Growth opportunity analysis',
          icon: 'Globe',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '6', label: 'target market segments' },
          description: 'Enterprise clients, SMB sector, and international expansion opportunities.',
          statusLine: 'Market potential: $45M',
          actions: [
            { label: 'Market Research', icon: 'Search' },
            { label: 'Go-to-Market Strategy', icon: 'Rocket' },
          ],
        },
        {
          id: 'worknest-competitive-positioning',
          title: 'Competitive Positioning',
          subtitle: 'Market leadership analysis',
          icon: 'Target',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '2nd', label: 'market position' },
          extraRows: [
            { label: 'Market Share', value: '18%' },
            { label: 'Brand Strength', value: '4.3/5' },
          ],
          statusLine: 'Strong competitive advantages',
          actions: [
            { label: 'Competitive Analysis', icon: 'BarChart3' },
            { label: 'Positioning Strategy', icon: 'Map' },
          ],
        },
        {
          id: 'worknest-partnership-opportunities',
          title: 'Partnership Opportunities',
          subtitle: 'Strategic alliance potential',
          icon: 'Handshake',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '8', label: 'potential partnerships' },
          description: 'Technology integrations, content partnerships, and platform extensions.',
          statusLine: 'Revenue potential: $12M',
          actions: [
            { label: 'Partner Analysis', icon: 'Users' },
            { label: 'Alliance Strategy', icon: 'Target' },
          ],
        },
      ],
    },
    {
      id: 'worknest-strategic-recommendations',
      title: '💡 Strategic Recommendations',
      cards: [
        {
          id: 'worknest-product-roadmap',
          title: 'Product Roadmap',
          subtitle: 'Strategic feature development',
          icon: 'Map',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '15', label: 'roadmap initiatives' },
          description: 'AI enhancements, mobile expansion, and enterprise features prioritized.',
          statusLine: '3-year strategic plan defined',
          actions: [
            { label: 'Product Strategy', icon: 'Target' },
            { label: 'Development Planning', icon: 'Calendar' },
          ],
        },
        {
          id: 'worknest-customer-success',
          title: 'Customer Success Strategy',
          subtitle: 'Client retention and growth',
          icon: 'Star',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '96%', label: 'customer satisfaction' },
          extraRows: [
            { label: 'Net Promoter Score', value: '78' },
            { label: 'Expansion Revenue', value: '23%' },
          ],
          statusLine: 'Excellent customer loyalty',
          actions: [
            { label: 'Success Metrics', icon: 'BarChart3' },
            { label: 'Retention Program', icon: 'Heart' },
          ],
        },
        {
          id: 'worknest-innovation-ecosystem',
          title: 'Innovation Ecosystem',
          subtitle: 'Technology and partnership network',
          icon: 'Lightbulb',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '12', label: 'innovation partnerships' },
          description: 'Startup collaborations, research institutions, and technology vendors.',
          statusLine: 'Innovation pipeline active',
          actions: [
            { label: 'Innovation Lab', icon: 'Flask' },
            { label: 'Ecosystem Development', icon: 'Network' },
          ],
        },
      ],
    },
  ],
};

export default worknestInsightsCardsBA;