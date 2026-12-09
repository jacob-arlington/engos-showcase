import type { ProjectCardSet } from '../../types';

export const grantsPortalReleaseCardsBA: ProjectCardSet = {
  projectName: 'GovGrants Portal',
  sections: [
    {
      id: 'govgrants-release-readiness-ba',
      title: '🎯 Release Readiness',
      cards: [
        {
          id: 'govgrants-business-signoff-ba',
          title: 'Business Sign-off',
          subtitle: 'Stakeholder approvals',
          icon: 'CheckSquare',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '82%', label: 'signed off' },
          description: 'Partial approvals received. Technical issues blocking full sign-off.',
          statusLine: 'Pending resolution of integration problems',
          actions: [
            { label: 'Sign-off Status', icon: 'FileText' },
            { label: 'Request Approval', icon: 'UserCheck' },
          ],
        },
        {
          id: 'govgrants-uat-completion-ba',
          title: 'UAT Completion',
          subtitle: 'User acceptance testing',
          icon: 'Users',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '76%', label: 'UAT passed' },
          extraRows: [
            { label: 'Test Cases', value: '32/42' },
            { label: 'Business Users', value: '11' },
          ],
          statusLine: '10 test cases blocked by system issues',
          actions: [
            { label: 'UAT Results', icon: 'FileText' },
            { label: 'Resolve Blockers', icon: 'AlertTriangle' },
          ],
        },
        {
          id: 'govgrants-go-live-readiness-ba',
          title: 'Go-Live Readiness',
          subtitle: 'Production deployment preparation',
          icon: 'Rocket',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: 'At Risk', label: 'for go-live' },
          description: 'Multiple issues identified. Additional testing and fixes required.',
          statusLine: 'Go-live delayed by 2 weeks',
          actions: [
            { label: 'Readiness Checklist', icon: 'ListChecks' },
            { label: 'Address Critical Issues', icon: 'AlertTriangle' },
          ],
        },
      ],
    },
    {
      id: 'govgrants-business-impact-ba',
      title: '📈 Business Impact',
      cards: [
        {
          id: 'govgrants-impact-assessment-ba',
          title: 'Impact Assessment',
          subtitle: 'Business process changes',
          icon: 'Target',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: 'High', label: 'business impact' },
          description: 'Significant changes to grant management processes. High risk of disruption.',
          statusLine: 'Additional change management required',
          actions: [
            { label: 'Impact Analysis', icon: 'FileText' },
            { label: 'Change Management', icon: 'Users' },
          ],
        },
        {
          id: 'govgrants-stakeholder-comms-ba',
          title: 'Stakeholder Communications',
          subtitle: 'Release notifications',
          icon: 'MessageSquare',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '74%', label: 'communicated' },
          extraRows: [
            { label: 'Emails sent', value: '189' },
            { label: 'Response rate', value: '52%' },
          ],
          statusLine: 'Need better communication about delays',
          actions: [
            { label: 'Communication Log', icon: 'FileText' },
            { label: 'Send Update', icon: 'Send' },
          ],
        },
        {
          id: 'govgrants-business-validation-ba',
          title: 'Business Validation',
          subtitle: 'Requirements verification',
          icon: 'CheckCircle',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '78%', label: 'validated' },
          description: 'Partial validation completed. Critical business scenarios need testing.',
          statusLine: 'Additional validation required before go-live',
          actions: [
            { label: 'Validation Report', icon: 'FileText' },
            { label: 'Business Demo', icon: 'Presentation' },
          ],
        },
      ],
    },
    {
      id: 'govgrants-post-release-ba',
      title: '🔍 Post-Release Validation',
      cards: [
        {
          id: 'govgrants-business-monitoring-ba',
          title: 'Business Monitoring',
          subtitle: 'Post-release business metrics',
          icon: 'Activity',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Monitoring', label: 'active' },
          description: 'Business metrics tracking initiated. Some early adoption issues detected.',
          statusLine: '3 business processes affected by bugs',
          actions: [
            { label: 'Business Dashboard', icon: 'BarChart3' },
            { label: 'Monitor KPIs', icon: 'TrendingUp' },
          ],
        },
        {
          id: 'govgrants-user-feedback-ba',
          title: 'User Feedback',
          subtitle: 'Business user satisfaction',
          icon: 'MessageCircle',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '3.2/5', label: 'satisfaction' },
          extraRows: [
            { label: 'Responses', value: '18' },
            { label: 'Positive feedback', value: '44%' },
          ],
          statusLine: '↓ 0.8 from previous release',
          actions: [
            { label: 'Feedback Report', icon: 'FileText' },
            { label: 'User Survey', icon: 'ClipboardList' },
          ],
        },
        {
          id: 'govgrants-release-review-ba',
          title: 'Release Review',
          subtitle: 'Business retrospective',
          icon: 'BookOpen',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Scheduled', label: 'for next week' },
          description: 'Critical post-release review to address quality and adoption issues.',
          statusLine: 'Focus on root cause analysis',
          actions: [
            { label: 'Meeting Agenda', icon: 'Calendar' },
            { label: 'Action Items', icon: 'List' },
          ],
        },
      ],
    },
  ],
};

export default grantsPortalReleaseCardsBA;