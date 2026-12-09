import type { ProjectCardSet } from '../../types';

export const flowlineReleaseCardsBA: ProjectCardSet = {
  projectName: 'FlowLine',
  sections: [
    {
      id: 'flowline-release-readiness-ba',
      title: '🎯 Release Readiness',
      cards: [
        {
          id: 'fp-business-signoff-ba',
          title: 'Business Sign-off',
          subtitle: 'Stakeholder approvals',
          icon: 'CheckSquare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '100%', label: 'signed off' },
          description: 'All business stakeholders have approved the release.',
          statusLine: 'Last sign-off: 2 days ago',
          actions: [
            { label: 'Sign-off Status', icon: 'FileText' },
            { label: 'Request Approval', icon: 'UserCheck' },
          ],
        },
        {
          id: 'fp-uat-completion-ba',
          title: 'UAT Completion',
          subtitle: 'User acceptance testing',
          icon: 'Users',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '98%', label: 'UAT passed' },
          extraRows: [
            { label: 'Test Cases', value: '45/46' },
            { label: 'Business Users', value: '12' },
          ],
          statusLine: '2 minor issues resolved',
          actions: [
            { label: 'UAT Results', icon: 'FileText' },
            { label: 'Schedule Retest', icon: 'Calendar' },
          ],
        },
        {
          id: 'fp-go-live-readiness-ba',
          title: 'Go-Live Readiness',
          subtitle: 'Production deployment preparation',
          icon: 'Rocket',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Ready', label: 'for go-live' },
          description: 'All prerequisites met. Business processes documented.',
          statusLine: 'Go-live scheduled for Friday',
          actions: [
            { label: 'Readiness Checklist', icon: 'ListChecks' },
            { label: 'Business Training', icon: 'BookOpen' },
          ],
        },
      ],
    },
    {
      id: 'flowline-business-impact-ba',
      title: '📈 Business Impact',
      cards: [
        {
          id: 'fp-impact-assessment-ba',
          title: 'Impact Assessment',
          subtitle: 'Business process changes',
          icon: 'Target',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Low', label: 'business impact' },
          description: 'Minimal disruption expected. Training provided.',
          statusLine: 'Communication plan in place',
          actions: [
            { label: 'Impact Analysis', icon: 'FileText' },
            { label: 'Change Management', icon: 'Users' },
          ],
        },
        {
          id: 'fp-stakeholder-comms-ba',
          title: 'Stakeholder Communications',
          subtitle: 'Release notifications',
          icon: 'MessageSquare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '95%', label: 'communicated' },
          extraRows: [
            { label: 'Emails sent', value: '234' },
            { label: 'Response rate', value: '67%' },
          ],
          statusLine: 'All key stakeholders notified',
          actions: [
            { label: 'Communication Log', icon: 'FileText' },
            { label: 'Send Update', icon: 'Send' },
          ],
        },
        {
          id: 'fp-business-validation-ba',
          title: 'Business Validation',
          subtitle: 'Requirements verification',
          icon: 'CheckCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '100%', label: 'validated' },
          description: 'All business requirements verified in staging.',
          statusLine: 'Ready for production',
          actions: [
            { label: 'Validation Report', icon: 'FileText' },
            { label: 'Business Demo', icon: 'Presentation' },
          ],
        },
      ],
    },
    {
      id: 'flowline-post-release-ba',
      title: '🔍 Post-Release Validation',
      cards: [
        {
          id: 'fp-business-monitoring-ba',
          title: 'Business Monitoring',
          subtitle: 'Post-release business metrics',
          icon: 'Activity',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Normal', label: 'business operations' },
          description: 'All business processes functioning as expected.',
          statusLine: 'No business disruptions reported',
          actions: [
            { label: 'Business Dashboard', icon: 'BarChart3' },
            { label: 'Monitor KPIs', icon: 'TrendingUp' },
          ],
        },
        {
          id: 'fp-user-feedback-ba',
          title: 'User Feedback',
          subtitle: 'Business user satisfaction',
          icon: 'MessageCircle',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '4.6/5', label: 'satisfaction' },
          extraRows: [
            { label: 'Responses', value: '28' },
            { label: 'Positive feedback', value: '89%' },
          ],
          statusLine: '↑ 0.3 from previous release',
          actions: [
            { label: 'Feedback Report', icon: 'FileText' },
            { label: 'User Survey', icon: 'ClipboardList' },
          ],
        },
        {
          id: 'fp-release-review-ba',
          title: 'Release Review',
          subtitle: 'Business retrospective',
          icon: 'BookOpen',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Scheduled', label: 'for next week' },
          description: 'Post-release review with business stakeholders.',
          statusLine: 'Lessons learned session planned',
          actions: [
            { label: 'Meeting Agenda', icon: 'Calendar' },
            { label: 'Action Items', icon: 'List' },
          ],
        },
      ],
    },
  ],
};

export default flowlineReleaseCardsBA;