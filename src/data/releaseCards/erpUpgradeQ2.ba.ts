import type { ProjectCardSet } from '../../types';

export const erpUpgradeQ2ReleaseCardsBA: ProjectCardSet = {
  projectName: 'ERP Upgrade Q2',
  sections: [
    {
      id: 'erp-release-readiness-ba',
      title: '🎯 Release Readiness',
      cards: [
        {
          id: 'erp-business-signoff-ba',
          title: 'Business Sign-off',
          subtitle: 'Stakeholder approvals',
          icon: 'CheckSquare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '96%', label: 'signed off' },
          description: 'Comprehensive approvals from all business units and executives.',
          statusLine: 'Final executive sign-off received',
          actions: [
            { label: 'Sign-off Status', icon: 'FileText' },
            { label: 'Request Approval', icon: 'UserCheck' },
          ],
        },
        {
          id: 'erp-uat-completion-ba',
          title: 'UAT Completion',
          subtitle: 'User acceptance testing',
          icon: 'Users',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '98%', label: 'UAT passed' },
          extraRows: [
            { label: 'Test Cases', value: '67/68' },
            { label: 'Business Users', value: '45' },
          ],
          statusLine: '1 minor issue identified and resolved',
          actions: [
            { label: 'UAT Results', icon: 'FileText' },
            { label: 'Schedule Retest', icon: 'Calendar' },
          ],
        },
        {
          id: 'erp-go-live-readiness-ba',
          title: 'Go-Live Readiness',
          subtitle: 'Production deployment preparation',
          icon: 'Rocket',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Ready', label: 'for go-live' },
          description: 'All enterprise readiness criteria met. Business continuity plans activated.',
          statusLine: 'Go-live scheduled for maintenance window',
          actions: [
            { label: 'Readiness Checklist', icon: 'ListChecks' },
            { label: 'Business Training', icon: 'BookOpen' },
          ],
        },
      ],
    },
    {
      id: 'erp-business-impact-ba',
      title: '📈 Business Impact',
      cards: [
        {
          id: 'erp-impact-assessment-ba',
          title: 'Impact Assessment',
          subtitle: 'Business process changes',
          icon: 'Target',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: 'Critical', label: 'business impact' },
          description: 'Major ERP upgrade affecting all core business processes. Zero tolerance for disruption.',
          statusLine: 'Business continuity plan activated',
          actions: [
            { label: 'Impact Analysis', icon: 'FileText' },
            { label: 'Change Management', icon: 'Users' },
          ],
        },
        {
          id: 'erp-stakeholder-comms-ba',
          title: 'Stakeholder Communications',
          subtitle: 'Release notifications',
          icon: 'MessageSquare',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '97%', label: 'communicated' },
          extraRows: [
            { label: 'Emails sent', value: '1,247' },
            { label: 'Response rate', value: '82%' },
          ],
          statusLine: 'Comprehensive communication campaign completed',
          actions: [
            { label: 'Communication Log', icon: 'FileText' },
            { label: 'Send Update', icon: 'Send' },
          ],
        },
        {
          id: 'erp-business-validation-ba',
          title: 'Business Validation',
          subtitle: 'Requirements verification',
          icon: 'CheckCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '99%', label: 'validated' },
          description: 'All business requirements validated through comprehensive testing.',
          statusLine: 'Ready for production deployment',
          actions: [
            { label: 'Validation Report', icon: 'FileText' },
            { label: 'Business Demo', icon: 'Presentation' },
          ],
        },
      ],
    },
    {
      id: 'erp-post-release-ba',
      title: '🔍 Post-Release Validation',
      cards: [
        {
          id: 'erp-business-monitoring-ba',
          title: 'Business Monitoring',
          subtitle: 'Post-release business metrics',
          icon: 'Activity',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: 'Normal', label: 'business operations' },
          description: 'All business processes operating normally. ERP upgrade successful.',
          statusLine: 'No business disruptions reported',
          actions: [
            { label: 'Business Dashboard', icon: 'BarChart3' },
            { label: 'Monitor KPIs', icon: 'TrendingUp' },
          ],
        },
        {
          id: 'erp-user-feedback-ba',
          title: 'User Feedback',
          subtitle: 'Business user satisfaction',
          icon: 'MessageCircle',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '4.5/5', label: 'satisfaction' },
          extraRows: [
            { label: 'Responses', value: '89' },
            { label: 'Positive feedback', value: '87%' },
          ],
          statusLine: '↑ 0.3 from previous system',
          actions: [
            { label: 'Feedback Report', icon: 'FileText' },
            { label: 'User Survey', icon: 'ClipboardList' },
          ],
        },
        {
          id: 'erp-release-review-ba',
          title: 'Release Review',
          subtitle: 'Business retrospective',
          icon: 'BookOpen',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: 'Scheduled', label: 'for next week' },
          description: 'Post-upgrade review with business leadership and key stakeholders.',
          statusLine: 'Focus on successful migration and benefits realization',
          actions: [
            { label: 'Meeting Agenda', icon: 'Calendar' },
            { label: 'Action Items', icon: 'List' },
          ],
        },
      ],
    },
  ],
};

export default erpUpgradeQ2ReleaseCardsBA;