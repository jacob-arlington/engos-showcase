import type { ProjectCardSet } from '../../types';

export const talentHubInsightsCards: ProjectCardSet = {
  projectName: 'SQ Talent Portal',
  sections: [
    {
      id: 'talenthub-recruitment-analytics',
      title: '📊 Recruitment Analytics',
      cards: [
        {
          id: 'talenthub-time-to-hire',
          title: 'Time to Hire',
          subtitle: 'Recruitment cycle efficiency',
          icon: 'Clock',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '18', label: 'days average' },
          extraRows: [
            { label: 'Target', value: '21 days' },
            { label: 'Industry Average', value: '32 days' },
          ],
          statusLine: '↓ 3 days from last quarter',
          actions: [
            { label: 'Recruitment Dashboard', icon: 'BarChart3' },
            { label: 'Process Optimization', icon: 'Target' },
          ],
        },
        {
          id: 'talenthub-candidate-quality',
          title: 'Candidate Quality Score',
          subtitle: 'Applicant pool assessment',
          icon: 'Star',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.2', label: 'out of 5' },
          extraRows: [
            { label: 'Skills Match', value: '87%' },
            { label: 'Cultural Fit', value: '92%' },
          ],
          statusLine: '↑ 0.3 from last month',
          actions: [
            { label: 'Quality Metrics', icon: 'BarChart3' },
            { label: 'Assessment Tools', icon: 'Wrench' },
          ],
        },
        {
          id: 'talenthub-sourcing-effectiveness',
          title: 'Sourcing Effectiveness',
          subtitle: 'Channel performance analysis',
          icon: 'Users',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '73%', label: 'qualified candidates' },
          extraRows: [
            { label: 'LinkedIn', value: '45%' },
            { label: 'Internal Referrals', value: '28%' },
          ],
          statusLine: 'Internal referrals most effective',
          actions: [
            { label: 'Channel Analysis', icon: 'BarChart3' },
            { label: 'Sourcing Strategy', icon: 'Target' },
          ],
        },
      ],
    },
    {
      id: 'talenthub-employee-insights',
      title: '🔮 Employee Insights',
      cards: [
        {
          id: 'talenthub-engagement-prediction',
          title: 'Engagement Prediction',
          subtitle: 'Employee satisfaction forecasting',
          icon: 'Heart',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '85%', label: 'engagement likelihood' },
          extraRows: [
            { label: 'Retention Risk', value: '12%' },
            { label: 'Promotion Readiness', value: '23%' },
          ],
          statusLine: 'Model accuracy: 91%',
          actions: [
            { label: 'Engagement Survey', icon: 'MessageSquare' },
            { label: 'Retention Plan', icon: 'Shield' },
          ],
        },
        {
          id: 'talenthub-skill-gap-analysis',
          title: 'Skill Gap Analysis',
          subtitle: 'Competency assessment',
          icon: 'GraduationCap',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '15%', label: 'skills gap identified' },
          description: 'Critical gaps in digital skills, leadership, and technical expertise.',
          statusLine: 'Training budget: $2.1M allocated',
          actions: [
            { label: 'Skills Assessment', icon: 'Search' },
            { label: 'Development Plan', icon: 'Target' },
          ],
        },
        {
          id: 'talenthub-performance-trends',
          title: 'Performance Trends',
          subtitle: 'Employee development patterns',
          icon: 'TrendingUp',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '88%', label: 'performance improvement' },
          extraRows: [
            { label: 'High Performers', value: '34%' },
            { label: 'Development Rate', value: '+5%/quarter' },
          ],
          statusLine: 'Positive growth trajectory',
          actions: [
            { label: 'Performance Analytics', icon: 'BarChart3' },
            { label: 'Career Planning', icon: 'Map' },
          ],
        },
      ],
    },
    {
      id: 'talenthub-talent-recommendations',
      title: '💡 Talent Recommendations',
      cards: [
        {
          id: 'talenthub-succession-planning',
          title: 'Succession Planning',
          subtitle: 'Leadership pipeline optimization',
          icon: 'Crown',
          iconColor: 'accent-purple',
          span: 4,
          metric: { value: '92%', label: 'key roles covered' },
          extraRows: [
            { label: 'Critical Positions', value: '45' },
            { label: 'Ready Now', value: '12' },
          ],
          statusLine: '3 positions need immediate attention',
          actions: [
            { label: 'Succession Matrix', icon: 'Grid' },
            { label: 'Development Programs', icon: 'Target' },
          ],
        },
        {
          id: 'talenthub-diversity-inclusion',
          title: 'Diversity & Inclusion',
          subtitle: 'Workforce diversity analytics',
          icon: 'Users',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '78%', label: 'diversity score' },
          extraRows: [
            { label: 'Gender Balance', value: '52/48' },
            { label: 'Cultural Diversity', value: '23 nationalities' },
          ],
          statusLine: '↑ 5% from last year',
          actions: [
            { label: 'Diversity Report', icon: 'FileText' },
            { label: 'Inclusion Initiatives', icon: 'Heart' },
          ],
        },
        {
          id: 'talenthub-talent-acquisition',
          title: 'Talent Acquisition Strategy',
          subtitle: 'Recruitment optimization',
          icon: 'Target',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '6', label: 'strategic initiatives' },
          description: 'Employer branding, campus recruitment, and digital marketing focus.',
          statusLine: 'Expected ROI: 3.2x investment',
          actions: [
            { label: 'Acquisition Plan', icon: 'Map' },
            { label: 'Budget Allocation', icon: 'DollarSign' },
          ],
        },
      ],
    },
  ],
};

export default talentHubInsightsCards;