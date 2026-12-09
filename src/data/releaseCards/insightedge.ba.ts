import type { ProjectCardSet } from '../../types';

export const insightedgeReleaseCardsBA: ProjectCardSet = {
  projectName: 'InsightEdge Engine',
  sections: [
    {
      id: 'insightedge-release-readiness-ba',
      title: '🎯 Release Readiness',
      cards: [
        {
          id: 'se-business-signoff-ba',
          title: 'Business Sign-off',
          subtitle: 'Stakeholder approvals',
          icon: 'CheckSquare',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '87%', label: 'signed off' },
          description: 'Most stakeholders approved. 2 departments still reviewing.',
          statusLine: 'Pending IT security approval',
          actions: [
            { label: 'Sign-off Status', icon: 'FileText' },
            { label: 'Request Approval', icon: 'UserCheck' },
          ],
        },
        {
          id: 'se-uat-completion-ba',
          title: 'UAT Completion',
          subtitle: 'User acceptance testing',
          icon: 'Users',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '82%', label: 'UAT passed' },
          extraRows: [
            { label: 'Test Cases', value: '38/46' },
            { label: 'Business Users', value: '8' },
          ],
          statusLine: '8 test cases blocked by integration issues',
          actions: [
            { label: 'UAT Results', icon: 'FileText' },
            { label: 'Resolve Blockers', icon: 'AlertTriangle' },
          ],
        },
        {
          id: 'se-go-live-readiness-ba',
          title: 'Go-Live Readiness',
          subtitle: 'Production deployment preparation',
          icon: 'Rocket',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: 'Pending', label: 'blockers' },
          description: 'Integration testing incomplete. Business processes partially documented.',
          statusLine: 'Go-live delayed by 1 week',
          actions: [
            { label: 'Readiness Checklist', icon: 'ListChecks' },
            { label: 'Complete Integration', icon: 'Link' },
          ],
        },
      ],
    },
    {
      id: 'insightedge-business-impact-ba',
      title: '📈 Business Impact',
      cards: [
        {
          id: 'se-impact-assessment-ba',
          title: 'Impact Assessment',
          subtitle: 'Business process changes',
          icon: 'Target',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: 'High', label: 'business impact' },
          description: 'Significant changes to core business processes. Extended training required.',
          statusLine: 'Change management plan needed',
          actions: [
            { label: 'Impact Analysis', icon: 'FileText' },
            { label: 'Change Management', icon: 'Users' },
          ],
        },
        {
          id: 'se-stakeholder-comms-ba',
          title: 'Stakeholder Communications',
          subtitle: 'Release notifications',
          icon: 'MessageSquare',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '78%', label: 'communicated' },
          extraRows: [
            { label: 'Emails sent', value: '156' },
            { label: 'Response rate', value: '45%' },
          ],
          statusLine: 'Need better engagement from business units',
          actions: [
            { label: 'Communication Log', icon: 'FileText' },
            { label: 'Send Update', icon: 'Send' },
          ],
        },
        {
          id: 'se-business-validation-ba',
          title: 'Business Validation',
          subtitle: 'Requirements verification',
          icon: 'CheckCircle',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '85%', label: 'validated' },
          description: 'Most business requirements verified. Integration scenarios need testing.',
          statusLine: 'Additional validation required',
          actions: [
            { label: 'Validation Report', icon: 'FileText' },
            { label: 'Business Demo', icon: 'Presentation' },
          ],
        },
      ],
    },
    {
      id: 'insightedge-post-release-ba',
      title: '🔍 Post-Release Validation',
      cards: [
        {
          id: 'se-business-monitoring-ba',
          title: 'Business Monitoring',
          subtitle: 'Post-release business metrics',
          icon: 'Activity',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Monitoring', label: 'active' },
          description: 'Business metrics being tracked. Some integration issues detected.',
          statusLine: '2 business processes affected',
          actions: [
            { label: 'Business Dashboard', icon: 'BarChart3' },
            { label: 'Monitor KPIs', icon: 'TrendingUp' },
          ],
        },
        {
          id: 'se-user-feedback-ba',
          title: 'User Feedback',
          subtitle: 'Business user satisfaction',
          icon: 'MessageCircle',
          iconColor: 'accent-yellow',
          span: 4,
          metric: { value: '3.8/5', label: 'satisfaction' },
          extraRows: [
            { label: 'Responses', value: '19' },
            { label: 'Positive feedback', value: '63%' },
          ],
          statusLine: '↓ 0.7 from previous release',
          actions: [
            { label: 'Feedback Report', icon: 'FileText' },
            { label: 'User Survey', icon: 'ClipboardList' },
          ],
        },
        {
          id: 'se-release-review-ba',
          title: 'Release Review',
          subtitle: 'Business retrospective',
          icon: 'BookOpen',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Scheduled', label: 'for next week' },
          description: 'Post-release review to address integration and training issues.',
          statusLine: 'Focus on lessons learned',
          actions: [
            { label: 'Meeting Agenda', icon: 'Calendar' },
            { label: 'Action Items', icon: 'List' },
          ],
        },
      ],
    },
  ],
};

export default insightedgeReleaseCardsBA;