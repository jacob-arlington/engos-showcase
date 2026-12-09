import type { ProjectCardSet } from '../../types';

export const grantsPortalInsightsCardsBA: ProjectCardSet = {
  projectName: 'GovGrants Portal',
  sections: [
    {
      id: 'govgrants-economic-development',
      title: '📊 Economic Development',
      cards: [
        {
          id: 'govgrants-gdp-contribution',
          title: 'GDP Contribution',
          subtitle: 'Economic impact measurement',
          icon: 'DollarSign',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '$4.2B', label: 'annual contribution' },
          extraRows: [
            { label: 'Direct Impact', value: '$2.8B' },
            { label: 'Indirect Impact', value: '$1.4B' },
          ],
          statusLine: '5.2% of national digital economy',
          actions: [
            { label: 'Economic Impact Report', icon: 'FileText' },
            { label: 'Policy Analysis', icon: 'BarChart3' },
          ],
        },
        {
          id: 'govgrants-investment-attraction',
          title: 'Investment Attraction',
          subtitle: 'Foreign investment facilitation',
          icon: 'Globe',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '$1.8B', label: 'investment secured' },
          extraRows: [
            { label: 'New Companies', value: '234' },
            { label: 'Jobs Created', value: '12,456' },
          ],
          statusLine: '↑ 28% from last year',
          actions: [
            { label: 'Investment Dashboard', icon: 'BarChart3' },
            { label: 'Attraction Strategy', icon: 'Target' },
          ],
        },
        {
          id: 'govgrants-business-growth',
          title: 'Business Growth Metrics',
          subtitle: 'Supported company performance',
          icon: 'TrendingUp',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '156%', label: 'average growth rate' },
          extraRows: [
            { label: 'Revenue Growth', value: '89%' },
            { label: 'Market Expansion', value: '67%' },
          ],
          statusLine: 'Exceptional business outcomes',
          actions: [
            { label: 'Growth Analytics', icon: 'BarChart3' },
            { label: 'Success Stories', icon: 'Trophy' },
          ],
        },
      ],
    },
    {
      id: 'govgrants-policy-effectiveness',
      title: '🔮 Policy Effectiveness',
      cards: [
        {
          id: 'govgrants-program-success',
          title: 'Program Success Rates',
          subtitle: 'Initiative effectiveness analysis',
          icon: 'Target',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '82%', label: 'program success rate' },
          extraRows: [
            { label: 'Grant Utilization', value: '94%' },
            { label: 'Business Survival', value: '89%' },
          ],
          statusLine: 'High policy impact achieved',
          actions: [
            { label: 'Program Evaluation', icon: 'CheckSquare' },
            { label: 'Policy Optimization', icon: 'Target' },
          ],
        },
        {
          id: 'govgrants-sector-development',
          title: 'Sector Development',
          subtitle: 'Industry growth analysis',
          icon: 'Building',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '8', label: 'priority sectors' },
          description: 'Digital services, AI, IoT, and cybersecurity showing accelerated growth.',
          statusLine: 'Sector targets exceeded',
          actions: [
            { label: 'Sector Report', icon: 'FileText' },
            { label: 'Development Strategy', icon: 'Map' },
          ],
        },
        {
          id: 'govgrants-innovation-metrics',
          title: 'Innovation Metrics',
          subtitle: 'Technology adoption rates',
          icon: 'Lightbulb',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '76%', label: 'companies innovating' },
          extraRows: [
            { label: 'Patent Applications', value: '1,234' },
            { label: 'Product Launches', value: '567' },
          ],
          statusLine: 'Innovation ecosystem thriving',
          actions: [
            { label: 'Innovation Dashboard', icon: 'BarChart3' },
            { label: 'Ecosystem Support', icon: 'Network' },
          ],
        },
      ],
    },
    {
      id: 'govgrants-strategic-recommendations',
      title: '💡 Strategic Recommendations',
      cards: [
        {
          id: 'govgrants-market-expansion',
          title: 'Market Expansion Strategy',
          subtitle: 'International growth opportunities',
          icon: 'Globe',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '12', label: 'target countries' },
          description: 'ASEAN expansion, Middle East markets, and European partnerships.',
          statusLine: 'Export potential: $3.2B',
          actions: [
            { label: 'Market Analysis', icon: 'Search' },
            { label: 'Expansion Plan', icon: 'Rocket' },
          ],
        },
        {
          id: 'govgrants-partnership-ecosystem',
          title: 'Partnership Ecosystem',
          subtitle: 'Strategic collaboration network',
          icon: 'Handshake',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '45', label: 'active partnerships' },
          description: 'Universities, corporations, and government agencies collaborating.',
          statusLine: 'Innovation partnerships growing',
          actions: [
            { label: 'Partnership Hub', icon: 'Network' },
            { label: 'Collaboration Strategy', icon: 'Target' },
          ],
        },
        {
          id: 'govgrants-sustainability-goals',
          title: 'Sustainability Goals',
          subtitle: 'ESG performance tracking',
          icon: 'Leaf',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '68%', label: 'sustainability targets met' },
          extraRows: [
            { label: 'Green Initiatives', value: '23' },
            { label: 'Carbon Reduction', value: '15%' },
          ],
          statusLine: 'Strong ESG performance',
          actions: [
            { label: 'Sustainability Report', icon: 'FileText' },
            { label: 'ESG Strategy', icon: 'Target' },
          ],
        },
      ],
    },
  ],
};

export default grantsPortalInsightsCardsBA;