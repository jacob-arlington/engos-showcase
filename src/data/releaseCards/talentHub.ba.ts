import type { ProjectCardSet } from '../../types';

export const talentHubReleaseCardsBA: ProjectCardSet = {
  projectName: 'SQ Talent Portal',
  sections: [
    {
      id: 'sqtp-release-readiness-ba',
      title: '🎯 Release Readiness',
      cards: [
        {
          id: 'sqtp-business-signoff-ba',
          title: 'Business Sign-off',
          subtitle: 'Stakeholder approvals',
          icon: 'CheckSquare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '100%', label: 'signed off' },
          description: 'All business stakeholders have approved the release.',
          statusLine: 'Last sign-off: 1 day ago',
          actions: [
            { label: 'Sign-off Status', icon: 'FileText' },
            { label: 'Request Approval', icon: 'UserCheck' },
          ],
        },
        {
          id: 'sqtp-uat-completion-ba',
          title: 'UAT Completion',
          subtitle: 'User acceptance testing',
          icon: 'Users',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '97%', label: 'UAT passed' },
          extraRows: [
            { label: 'Test Cases', value: '52/54' },
            { label: 'Business Users', value: '18' },
          ],
          statusLine: '2 minor UI issues resolved',
          actions: [
            { label: 'UAT Results', icon: 'FileText' },
            { label: 'Schedule Retest', icon: 'Calendar' },
          ],
        },
        {
          id: 'sqtp-go-live-readiness-ba',
          title: 'Go-Live Readiness',
          subtitle: 'Production deployment preparation',
          icon: 'Rocket',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Ready', label: 'for go-live' },
          description: 'All prerequisites met. User training completed.',
          statusLine: 'Go-live scheduled for tomorrow',
          actions: [
            { label: 'Readiness Checklist', icon: 'ListChecks' },
            { label: 'Business Training', icon: 'BookOpen' },
          ],
        },
      ],
    },
    {
      id: 'sqtp-business-impact-ba',
      title: '📈 Business Impact',
      cards: [
        {
          id: 'sqtp-impact-assessment-ba',
          title: 'Impact Assessment',
          subtitle: 'Business process changes',
          icon: 'Target',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Medium', label: 'business impact' },
          description: 'Moderate changes to recruitment processes. Training provided.',
          statusLine: 'Communication plan executed',
          actions: [
            { label: 'Impact Analysis', icon: 'FileText' },
            { label: 'Change Management', icon: 'Users' },
          ],
        },
        {
          id: 'sqtp-stakeholder-comms-ba',
          title: 'Stakeholder Communications',
          subtitle: 'Release notifications',
          icon: 'MessageSquare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '98%', label: 'communicated' },
          extraRows: [
            { label: 'Emails sent', value: '312' },
            { label: 'Response rate', value: '78%' },
          ],
          statusLine: 'Excellent stakeholder engagement',
          actions: [
            { label: 'Communication Log', icon: 'FileText' },
            { label: 'Send Update', icon: 'Send' },
          ],
        },
        {
          id: 'sqtp-business-validation-ba',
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
      id: 'sqtp-post-release-ba',
      title: '🔍 Post-Release Validation',
      cards: [
        {
          id: 'sqtp-business-monitoring-ba',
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
          id: 'sqtp-user-feedback-ba',
          title: 'User Feedback',
          subtitle: 'Business user satisfaction',
          icon: 'MessageCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.7/5', label: 'satisfaction' },
          extraRows: [
            { label: 'Responses', value: '34' },
            { label: 'Positive feedback', value: '91%' },
          ],
          statusLine: '↑ 0.2 from previous release',
          actions: [
            { label: 'Feedback Report', icon: 'FileText' },
            { label: 'User Survey', icon: 'ClipboardList' },
          ],
        },
        {
          id: 'sqtp-release-review-ba',
          title: 'Release Review',
          subtitle: 'Business retrospective',
          icon: 'BookOpen',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Scheduled', label: 'for next week' },
          description: 'Post-release review with business stakeholders.',
          statusLine: 'Focus on successful adoption',
          actions: [
            { label: 'Meeting Agenda', icon: 'Calendar' },
            { label: 'Action Items', icon: 'List' },
          ],
        },
      ],
    },
  ],
};

export default talentHubReleaseCardsBA;