import type { ProjectCardSet } from '../../types';

export const worknestReleaseCardsBA: ProjectCardSet = {
  projectName: 'WorkNest',
  sections: [
    {
      id: 'worknest-release-readiness-ba',
      title: '🎯 Release Readiness',
      cards: [
        {
          id: 'ur-business-signoff-ba',
          title: 'Business Sign-off',
          subtitle: 'Stakeholder approvals',
          icon: 'CheckSquare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '98%', label: 'signed off' },
          description: 'Most stakeholders approved. 1 department still reviewing.',
          statusLine: 'Pending final HR approval',
          actions: [
            { label: 'Sign-off Status', icon: 'FileText' },
            { label: 'Request Approval', icon: 'UserCheck' },
          ],
        },
        {
          id: 'ur-uat-completion-ba',
          title: 'UAT Completion',
          subtitle: 'User acceptance testing',
          icon: 'Users',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '94%', label: 'UAT passed' },
          extraRows: [
            { label: 'Test Cases', value: '41/44' },
            { label: 'Business Users', value: '15' },
          ],
          statusLine: '3 test cases pending due to schedule',
          actions: [
            { label: 'UAT Results', icon: 'FileText' },
            { label: 'Complete Testing', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'ur-go-live-readiness-ba',
          title: 'Go-Live Readiness',
          subtitle: 'Production deployment preparation',
          icon: 'Rocket',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Ready', label: 'for go-live' },
          description: 'All major prerequisites met. Final preparations in progress.',
          statusLine: 'Go-live scheduled for next week',
          actions: [
            { label: 'Readiness Checklist', icon: 'ListChecks' },
            { label: 'Business Training', icon: 'BookOpen' },
          ],
        },
      ],
    },
    {
      id: 'worknest-business-impact-ba',
      title: '📈 Business Impact',
      cards: [
        {
          id: 'ur-impact-assessment-ba',
          title: 'Impact Assessment',
          subtitle: 'Business process changes',
          icon: 'Target',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Medium', label: 'business impact' },
          description: 'Moderate changes to workspace management processes.',
          statusLine: 'Training sessions scheduled',
          actions: [
            { label: 'Impact Analysis', icon: 'FileText' },
            { label: 'Change Management', icon: 'Users' },
          ],
        },
        {
          id: 'ur-stakeholder-comms-ba',
          title: 'Stakeholder Communications',
          subtitle: 'Release notifications',
          icon: 'MessageSquare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '92%', label: 'communicated' },
          extraRows: [
            { label: 'Emails sent', value: '278' },
            { label: 'Response rate', value: '68%' },
          ],
          statusLine: 'Good stakeholder engagement',
          actions: [
            { label: 'Communication Log', icon: 'FileText' },
            { label: 'Send Update', icon: 'Send' },
          ],
        },
        {
          id: 'ur-business-validation-ba',
          title: 'Business Validation',
          subtitle: 'Requirements verification',
          icon: 'CheckCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '97%', label: 'validated' },
          description: 'Business requirements largely verified. Minor gaps identified.',
          statusLine: 'Ready for production with caveats',
          actions: [
            { label: 'Validation Report', icon: 'FileText' },
            { label: 'Business Demo', icon: 'Presentation' },
          ],
        },
      ],
    },
    {
      id: 'worknest-post-release-ba',
      title: '🔍 Post-Release Validation',
      cards: [
        {
          id: 'ur-business-monitoring-ba',
          title: 'Business Monitoring',
          subtitle: 'Post-release business metrics',
          icon: 'Activity',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Normal', label: 'business operations' },
          description: 'Business processes operating normally with expected adoption.',
          statusLine: 'Positive user feedback received',
          actions: [
            { label: 'Business Dashboard', icon: 'BarChart3' },
            { label: 'Monitor KPIs', icon: 'TrendingUp' },
          ],
        },
        {
          id: 'ur-user-feedback-ba',
          title: 'User Feedback',
          subtitle: 'Business user satisfaction',
          icon: 'MessageCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.4/5', label: 'satisfaction' },
          extraRows: [
            { label: 'Responses', value: '26' },
            { label: 'Positive feedback', value: '85%' },
          ],
          statusLine: '↑ 0.4 from previous release',
          actions: [
            { label: 'Feedback Report', icon: 'FileText' },
            { label: 'User Survey', icon: 'ClipboardList' },
          ],
        },
        {
          id: 'ur-release-review-ba',
          title: 'Release Review',
          subtitle: 'Business retrospective',
          icon: 'BookOpen',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Scheduled', label: 'for next week' },
          description: 'Post-release review to capture lessons learned.',
          statusLine: 'Focus on successful features',
          actions: [
            { label: 'Meeting Agenda', icon: 'Calendar' },
            { label: 'Action Items', icon: 'List' },
          ],
        },
      ],
    },
  ],
};

export default worknestReleaseCardsBA;