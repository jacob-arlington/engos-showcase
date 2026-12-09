import type { ProjectCardSet } from '../../types';

/**
 * ERP Upgrade Q2 — BA/PO Cards (SAP Expense Approval Demo)
 * Aligned with the REQ-142 through REQ-145 demo narrative:
 *   • REQ-142: Approval threshold at £10K (conflicts with BR-08 audit trigger at £5K)
 *   • REQ-143: Multi-currency expense submission (EUR/GBP/CHF)
 *   • REQ-144: Manager delegation chain
 *   • REQ-145: Receipt OCR attachment
 *   • JIRA-8842: Reporting dashboard update (vague, needs enhancement)
 */
const erpUpgradeQ2BACards: ProjectCardSet = {
  projectName: 'ERP Upgrade Q2',
  sections: [
    {
      id: 'erpba-requirements',
      title: '📋 Requirements Pipeline',
      cards: [
        {
          id: 'erpba-story-inbox',
          title: 'Story Inbox',
          subtitle: 'SAP Expense — Sprint 11 backlog',
          icon: 'Inbox',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '5', label: 'awaiting review' },
          extraRows: [
            { label: 'New (unread)', value: '2 — REQ-144, REQ-145' },
            { label: 'Returned by Dev', value: '1 — JIRA-8842' },
          ],
          statusLine: '4 stories need BA triage this sprint',
          actions: [
            { label: 'Triage', icon: 'ListFilter' },
            { label: 'Assign', icon: 'UserPlus' },
          ],
        },
        {
          id: 'erpba-completeness-score',
          title: 'Completeness Score',
          subtitle: 'AC coverage across SAP Expense stories',
          icon: 'Target',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '62%', label: 'avg completeness' },
          description: 'REQ-142 has ACs but no edge cases or affected systems mapped. JIRA-8842 has zero ACs.',
          statusLine: '↓ 11% from Sprint 10 — 2 stories below threshold',
          highlightBox: { text: '⚠ JIRA-8842 has zero ACs — blocker for sprint commit', color: 'red' },
          actions: [
            { label: 'Detail Report', icon: 'BarChart3' },
            { label: 'Fix Lowest', icon: 'Sparkles' },
          ],
        },
        {
          id: 'erpba-conflict-radar',
          title: 'Conflict Radar',
          subtitle: 'Rule vs. requirement clashes',
          icon: 'GitBranch',
          iconColor: 'accent-red',
          span: 4,
          metric: { value: '1', label: 'active conflict', color: 'var(--red)' },
          description: 'REQ-142 sets the approval threshold at £10K, but BR-08 triggers an audit at £5K. Approvals between £5K–£10K would be auto-approved but still audited.',
          statusLine: 'Detected 2h ago — regulatory impact, needs BA decision',
          highlightBox: { text: '🚨 REQ-142 vs BR-08: Audit trigger (£5K) < Approval threshold (£10K)', color: 'red' },
          actions: [
            { label: 'Resolve', icon: 'CheckCircle' },
            { label: 'Explore Graph', icon: 'Share2' },
          ],
        },
      ],
    },
    {
      id: 'erpba-analysis',
      title: '🔍 Analysis & Refinement',
      cards: [
        {
          id: 'erpba-ac-review',
          title: 'AC Review Queue',
          subtitle: 'AI-generated acceptance criteria',
          icon: 'Wand2',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '4', label: 'drafts pending' },
          description: 'ACs generated for REQ-143 (multi-currency), REQ-144 (delegation chain), REQ-145 (receipt OCR).',
          statusLine: '+3 generated this sprint',
          actions: [
            { label: 'Review All', icon: 'Eye' },
            { label: 'Batch Approve', icon: 'CheckCircle' },
          ],
        },
        {
          id: 'erpba-bdd-review',
          title: 'BDD Scenario Review',
          subtitle: 'Gherkin feature files for expense flow',
          icon: 'FileCode',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '8', label: 'scenarios' },
          extraRows: [
            { label: 'Approved', value: '3 — REQ-142' },
            { label: 'Needs Rework', value: '3 — REQ-143' },
            { label: 'Draft', value: '2 — REQ-144, REQ-145' },
          ],
          statusLine: 'REQ-143 multi-currency scenarios need BA refinement (EUR/GBP edge cases)',
          actions: [
            { label: 'Browse', icon: 'FolderOpen' },
            { label: 'Generate', icon: 'Bot' },
          ],
        },
        {
          id: 'erpba-compliance-tags',
          title: 'Compliance Tags',
          subtitle: 'Regulatory & policy alignment',
          icon: 'ShieldCheck',
          iconColor: 'accent-amber',
          span: 4,
          metric: { value: '3', label: 'tags mapped' },
          description: 'SOX tagged on REQ-142 (approval threshold), REQ-143 (currency conversion audit trail). JIRA-8842 and REQ-145 untagged.',
          statusLine: '⚠ JIRA-8842 + REQ-145 missing compliance tags',
          highlightBox: { text: '⚠ REQ-145 (receipt OCR) handles personal data — needs GDPR tag', color: 'amber' },
          actions: [
            { label: 'Tag Missing', icon: 'Tag' },
            { label: 'Audit Report', icon: 'FileText' },
          ],
        },
      ],
    },
    {
      id: 'erpba-knowledge',
      title: '🧠 Business Knowledge',
      cards: [
        {
          id: 'erpba-domain-rules',
          title: 'Domain Patterns',
          subtitle: 'Extracted business rules — expense approvals',
          icon: 'Brain',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '6', label: 'active rules' },
          description: 'BR-08 (audit trigger £5K), BR-12 (dual approval >£25K), BR-15 (FX rate source), BR-22 (receipt retention 7yr).',
          statusLine: '+2 new patterns from Q3 Billing Sync transcript',
          actions: [
            { label: 'Browse', icon: 'FolderOpen', onClick: 'domain-patterns-browse' },
            { label: 'Validate', icon: 'CheckCircle', onClick: 'domain-patterns-validate' },
          ],
        },
        {
          id: 'erpba-stakeholder-alignment',
          title: 'Stakeholder Alignment',
          subtitle: 'Sign-off & review status',
          icon: 'Users',
          iconColor: 'accent-blue',
          span: 4,
          metric: { value: '2', label: 'pending sign-offs' },
          description: 'Finance Controller (REQ-142 threshold change) and Internal Audit (BR-08 compliance).',
          statusLine: 'Finance Controller overdue by 3 days — blocking REQ-142',
          actions: [
            { label: 'Send Reminder', icon: 'Mail' },
            { label: 'Schedule Review', icon: 'Calendar' },
          ],
        },
        {
          id: 'erpba-meeting-intel',
          title: 'Meeting Intelligence',
          subtitle: 'Transcript analysis',
          icon: 'Mic',
          iconColor: 'accent-green',
          span: 4,
          metric: { value: '1', label: 'pending analysis' },
          description: 'Q3 Billing Sync — 3 signals: new invoice approval flow for EU, dunning threshold change, GDPR deletion request.',
          statusLine: 'Last processed: 45 min ago',
          actions: [
            { label: 'Analyse', icon: 'Play', onClick: 'meeting-intel-analyse' },
            { label: 'Upload', icon: 'Upload', onClick: 'meeting-intel-upload' },
          ],
        },
      ],
    },
  ],
};

export default erpUpgradeQ2BACards;
