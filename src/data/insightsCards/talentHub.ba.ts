import type { ProjectCardSet } from '../../types';

export const talentHubInsightsCardsBA: ProjectCardSet = {
  projectName: 'SQ Talent Portal',
  sections: [
    {
      id: 'talenthub-business-impact',
      title: '📊 Business Impact',
      cards: [
        {
          id: 'talenthub-roi-analysis',
          title: 'Talent Investment ROI',
          subtitle: 'HR program effectiveness',
          icon: 'DollarSign',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '3.8x', label: 'ROI achieved' },
          extraRows: [
            { label: 'Cost per Hire', value: '$4,200' },
            { label: 'Time to Productivity', value: '28 days' },
          ],
          statusLine: 'Above industry benchmarks',
          actions: [
            { label: 'ROI Dashboard', icon: 'BarChart3' },
            { label: 'Investment Analysis', icon: 'Calculator' },
          ],
        },
        {
          id: 'talenthub-workforce-productivity',
          title: 'Workforce Productivity',
          subtitle: 'Employee output metrics',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '112%', label: 'productivity index' },
          extraRows: [
            { label: 'Revenue per Employee', value: '$185K' },
            { label: 'Efficiency Gains', value: '↑ 8%' },
          ],
          statusLine: 'High-performing workforce',
          actions: [
            { label: 'Productivity Report', icon: 'BarChart3' },
            { label: 'Performance Incentives', icon: 'Trophy' },
          ],
        },
        {
          id: 'talenthub-talent-costs',
          title: 'Talent Management Costs',
          subtitle: 'HR budget utilization',
          icon: 'Receipt',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '$8.2M', label: 'annual budget' },
          extraRows: [
            { label: 'Recruitment', value: '35%' },
            { label: 'Development', value: '45%' },
          ],
          statusLine: '12% under budget',
          actions: [
            { label: 'Budget Analysis', icon: 'Calculator' },
            { label: 'Cost Optimization', icon: 'Target' },
          ],
        },
      ],
    },
    {
      id: 'talenthub-strategic-planning',
      title: '🔮 Strategic Planning',
      cards: [
        {
          id: 'talenthub-workforce-planning',
          title: 'Workforce Planning',
          subtitle: 'Future talent requirements',
          icon: 'Users',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '94%', label: 'planning accuracy' },
          extraRows: [
            { label: 'Skills Forecast', value: '2-year horizon' },
            { label: 'Hiring Needs', value: '127 positions' },
          ],
          statusLine: 'Proactive talent strategy',
          actions: [
            { label: 'Workforce Plan', icon: 'Calendar' },
            { label: 'Resource Allocation', icon: 'Map' },
          ],
        },
        {
          id: 'talenthub-organizational-health',
          title: 'Organizational Health',
          subtitle: 'Company culture and engagement',
          icon: 'Heart',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.3', label: 'health score out of 5' },
          extraRows: [
            { label: 'Employee Satisfaction', value: '4.5' },
            { label: 'Leadership Trust', value: '4.1' },
          ],
          statusLine: 'Strong organizational culture',
          actions: [
            { label: 'Culture Survey', icon: 'MessageSquare' },
            { label: 'Health Initiatives', icon: 'Target' },
          ],
        },
        {
          id: 'talenthub-competitor-analysis',
          title: 'Talent Market Analysis',
          subtitle: 'Competitive positioning',
          icon: 'Target',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '1st', label: 'quartile ranking' },
          description: 'Leading in compensation, development, and work-life balance.',
          statusLine: 'Employer brand strength: High',
          actions: [
            { label: 'Market Benchmarking', icon: 'BarChart3' },
            { label: 'Compensation Strategy', icon: 'DollarSign' },
          ],
        },
      ],
    },
    {
      id: 'talenthub-business-recommendations',
      title: '💡 Business Recommendations',
      cards: [
        {
          id: 'talenthub-transformation-initiatives',
          title: 'HR Transformation',
          subtitle: 'Digital HR modernization',
          icon: 'Zap',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '8', label: 'transformation projects' },
          description: 'AI-driven recruitment, predictive analytics, and employee experience platforms.',
          statusLine: 'Expected benefits: $5.2M annually',
          actions: [
            { label: 'Transformation Roadmap', icon: 'Map' },
            { label: 'Change Management', icon: 'Users' },
          ],
        },
        {
          id: 'talenthub-risk-mitigation',
          title: 'Talent Risk Mitigation',
          subtitle: 'Workforce continuity planning',
          icon: 'Shield',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '3', label: 'high-risk areas' },
          extraRows: [
            { label: 'Key Person Risk', value: '5 positions' },
            { label: 'Skills Shortage', value: 'Tech roles' },
          ],
          statusLine: 'Contingency plans developed',
          actions: [
            { label: 'Risk Assessment', icon: 'AlertTriangle' },
            { label: 'Backup Planning', icon: 'Shield' },
          ],
        },
        {
          id: 'talenthub-growth-strategy',
          title: 'Growth Strategy',
          subtitle: 'Expansion talent requirements',
          icon: 'TrendingUp',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '45%', label: 'growth projection' },
          description: 'New markets and business lines requiring specialized talent acquisition.',
          statusLine: 'Talent pipeline: 89 positions ready',
          actions: [
            { label: 'Growth Planning', icon: 'Rocket' },
            { label: 'Talent Acquisition', icon: 'Users' },
          ],
        },
      ],
    },
  ],
};

export default talentHubInsightsCardsBA;