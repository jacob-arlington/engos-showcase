import type { ProjectCardSet } from '../../types';

/**
 * Seeded PRNG — deterministic per project name, so switching projects
 * shows visibly different data while keeping it stable across renders.
 */
function hashSeed(name: string): number {
  let h = 0;
  for (let i = 0; i < name.length; i++) {
    h = ((h << 5) - h + name.charCodeAt(i)) | 0;
  }
  return Math.abs(h) || 1;
}

function prng(seed: number): () => number {
  let s = seed;
  return () => {
    s = (s * 1664525 + 1013904223) & 0xffffffff;
    return (s >>> 0) / 0xffffffff;
  };
}

const clamp = (v: number, min: number, max: number) => Math.round(Math.min(max, Math.max(min, v)));
const pick = <T>(rng: () => number, arr: T[]): T => arr[Math.floor(rng() * arr.length)];

interface StoryNames {
  inbox: string[][];
  devReturn: string[][];
  completeness: string[];
  conflicts: string[];
  acStories: string[];
  bddStories: string[];
  compliance: string[];
  domainRules: string[];
  stakeholders: string[];
  transcripts: string[];
}

const storyPools: StoryNames = {
  inbox: [
    ['REQ-301', 'REQ-302'], ['USR-440', 'USR-441'], ['FEAT-78', 'FEAT-79', 'FEAT-80'],
    ['API-22', 'API-23'], ['UI-105', 'UI-106', 'UI-107'], ['AUTH-33', 'AUTH-34'],
    ['PAY-55', 'PAY-56'], ['NOTIF-12', 'NOTIF-13'], ['REPORT-28', 'REPORT-29'],
    ['EXPORT-8', 'EXPORT-9'], ['SEARCH-19', 'SEARCH-20'], ['DASH-14', 'DASH-15'],
  ],
  devReturn: [
    ['MOD-88'], ['COMP-34'], ['LAYOUT-12'], ['PERF-5'], ['SEC-21'], ['TEST-47'],
    ['CONFIG-9'], ['LOG-33'], ['CACHE-7'], ['SYNC-16'],
  ],
  completeness: [
    'missing ACs', 'no edge cases', 'undefined acceptance criteria', 'incomplete user stories',
    'vague scope', 'missing acceptance tests', 'no BDD scenarios', 'partial requirements',
    'unconfirmed dependencies', 'lacks error handling',
  ],
  conflicts: [
    'approval threshold vs audit trigger', 'data model mismatch', 'scope overlap',
    'threshold conflict', 'workflow contradiction', 'state transition clash',
    'permission model conflict', 'validation rule overlap', 'timeout discrepancy',
    'retry logic contradiction', 'currency rounding mismatch', 'role-based access conflict',
  ],
  acStories: [
    'AC generation', 'edge case coverage', 'BDD scenario authoring', 'compliance review',
    'API contract validation', 'UI component testing', 'integration test setup',
    'performance baseline', 'security scan', 'accessibility audit',
  ],
  bddStories: [
    'login flow', 'data export', 'notification dispatch', 'approval workflow',
    'search filtering', 'dashboard rendering', 'payment processing', 'user onboarding',
    'report generation', 'file upload', 'role assignment', 'audit logging',
  ],
  compliance: [
    'GDPR', 'SOX', 'PCI-DSS', 'HIPAA', 'PDPA', 'CCPA', 'ISO 27001', 'SOC 2',
    'WCAG', 'Internal Audit', 'Data Residency', 'Encryption Policy',
  ],
  domainRules: [
    'approval workflows', 'notification routing', 'data validation', 'access control',
    'audit logging', 'error handling', 'retry policies', 'rate limiting',
    'caching strategies', 'data retention', 'currency conversion', 'tax calculation',
    'inventory management', 'scheduling algorithms', 'escalation rules',
  ],
  stakeholders: [
    'Product Owner', 'Tech Lead', 'Compliance Officer', 'Finance Controller',
    'UX Designer', 'QA Lead', 'Security Architect', 'Data Analyst',
    'Operations Manager', 'Legal Counsel', 'Business Analyst', 'Scrum Master',
  ],
  transcripts: [
    'Sprint Planning', 'Backlog Refinement', 'Design Review', 'Architecture Sync',
    'Compliance Review', 'Stakeholder Demo', 'Retrospective', 'Daily Standup',
    'Release Planning', 'Incident Postmortem', 'Quarterly Review', '1:1 Coaching',
  ],
};

/**
 * Generate a full BA/PO card set for any project name.
 * Uses seeded randomness so each project gets unique but stable data.
 */
export function generateBACardSet(projectName: string): ProjectCardSet {
  const seed = hashSeed(projectName);
  const rng = prng(seed);

  const rand = (min: number, max: number) => clamp(Math.floor(rng() * (max - min + 1)) + min, min, max);
  const randPct = (min: number, max: number) => clamp(Math.round(rng() * (max - min) + min), min, max);
  const pickFrom = <T>(arr: T[]) => pick(rng, arr);

  // Requirements Pipeline
  const inboxCount = rand(3, 12);
  const newUnread = rand(1, 5);
  const returnedDev = rand(0, 4);
  const inReview = rand(2, inboxCount);
  const readyForDev = inboxCount - newUnread - returnedDev - inReview > 0
    ? rand(1, inboxCount - newUnread - returnedDev - inReview) : 0;
  const triageStories = rand(1, inboxCount);
  const flaggedConflicts = rand(0, 3);
  const [inboxStory1, inboxStory2] = pickFrom(storyPools.inbox);
  pickFrom(storyPools.devReturn); // unused, kept for consistency

  // Completeness
  const completeness = randPct(45, 92);
  const belowThreshold = rand(1, 6);
  const completenessTrend = rng() > 0.5 ? '↑' : '↓';
  const completenessDelta = rand(1, 8);
  const completenessVerdict = completeness >= 75 ? 'good' : completeness >= 55 ? 'fair' : 'poor';
  const [completenessIssue] = pickFrom(storyPools.completeness);

  // Conflicts
  const conflictCount = rand(0, 5);
  const [conflictType] = pickFrom(storyPools.conflicts);
  const conflictAge = rand(1, 14);
  const conflictSeverity = rng() > 0.6 ? 'critical' : rng() > 0.3 ? 'high' : 'medium';
  const hasRegulatory = rng() > 0.5;

  // Analysis & Refinement
  const acDrafts = rand(2, 20);
  const acGenSprint = rand(1, 8);
  const acQuality = (rand(35, 50) / 10).toFixed(1);
  const [acStory1, acStory2, acStory3] = pickFrom(storyPools.acStories);

  // BDD
  const bddTotal = rand(10, 60);
  const bddApproved = rand(Math.floor(bddTotal * 0.3), Math.floor(bddTotal * 0.8));
  const bddRework = rand(1, Math.floor(bddTotal * 0.4));
  const bddDraft = bddTotal - bddApproved - bddRework > 0 ? rand(1, bddTotal - bddApproved - bddRework) : 0;
  const bddRefinement = rand(1, 6);
  pickFrom(storyPools.bddStories); // unused, kept for consistency

  // Compliance
  const complianceTotal = rand(3, 15);
  const gdpr = rand(1, complianceTotal);
  const sox = rand(0, Math.floor(complianceTotal / 2));
  const pci = rand(0, 2);
  const untagged = rand(0, 4);
  const [compliance1, compliance2] = pickFrom(storyPools.compliance);
  const complianceStatus = untagged > 2 ? '⚠ action needed' : untagged > 0 ? 'minor gaps' : 'fully compliant';

  // Business Knowledge
  const domainRules = rand(5, 25);
  const domainNew = rand(0, 4);
  const [domain1, domain2] = pickFrom(storyPools.domainRules);

  const signOffs = rand(0, 5);
  const [stakeholder1, stakeholder2] = pickFrom(storyPools.stakeholders);
  const overdue = rng() > 0.4 ? rand(1, 7) : 0;

  const meetingIntel = rand(0, 5);
  const [transcript1, transcript2] = pickFrom(storyPools.transcripts);
  const signals1 = rand(1, 5);
  const signals2 = rand(0, 3);
  const lastProcessed = rand(1, 48);

  // Build card set
  const slug = projectName.toLowerCase().replace(/\s+/g, '-');

  return {
    projectName,
    sections: [
      {
        id: `${slug}-requirements`,
        title: '📋 Requirements Pipeline',
        cards: [
          {
            id: `${slug}-story-inbox`,
            title: 'Story Inbox',
            subtitle: `Unreviewed & draft stories — ${projectName}`,
            icon: 'Inbox',
            iconColor: 'accent-blue',
            span: 4,
            metric: { value: String(inboxCount), label: 'awaiting review' },
            extraRows: [
              { label: 'New (unread)', value: String(newUnread) },
              { label: 'Returned by Dev', value: String(returnedDev) },
              { label: 'In review', value: String(inReview) },
              { label: 'Ready for dev', value: String(readyForDev) },
            ],
            statusLine: `${triageStories} stories need BA triage this sprint${flaggedConflicts > 0 ? ` · ${flaggedConflicts} flagged for conflict` : ''}`,
            ...(flaggedConflicts > 0 && {
              highlightBox: {
                text: `⚠ ${inboxStory1} has zero ACs — blocker for sprint commit`,
                color: 'red' as const,
              },
            }),
            actions: [
              { label: 'Triage', icon: 'ListFilter' },
              { label: 'Assign', icon: 'UserPlus' },
            ],
          },
          {
            id: `${slug}-completeness-score`,
            title: 'Completeness Score',
            subtitle: 'AC coverage across stories',
            icon: 'Target',
            iconColor: completenessVerdict === 'good' ? 'accent-green' : completenessVerdict === 'fair' ? 'accent-amber' : 'accent-red',
            span: 4,
            metric: { value: `${completeness}%`, label: 'avg completeness' },
            description: `${belowThreshold} stories below 50% threshold — ${completenessIssue}.`,
            statusLine: `${completenessTrend} ${completenessDelta}% from last sprint`,
            actions: [
              { label: 'Detail Report', icon: 'BarChart3' },
              { label: 'Fix Lowest', icon: 'Sparkles' },
            ],
          },
          {
            id: `${slug}-conflict-radar`,
            title: 'Conflict Radar',
            subtitle: 'Cross-story contradictions',
            icon: 'GitBranch',
            iconColor: conflictSeverity === 'critical' ? 'accent-red' : conflictSeverity === 'high' ? 'accent-amber' : 'accent-blue',
            span: 4,
            metric: { value: String(conflictCount), label: 'active conflicts', color: conflictSeverity === 'critical' ? 'var(--red)' : conflictSeverity === 'high' ? 'var(--amber)' : 'var(--blue)' },
            description: `${inboxStory1} vs ${inboxStory2} — ${conflictType}.`,
            statusLine: conflictCount > 0 ? `Unresolved — ${conflictAge}d old${hasRegulatory ? ' · regulatory impact' : ''}` : 'All clear — no active conflicts',
            ...(hasRegulatory && conflictCount > 0 && {
              highlightBox: {
                text: `🚨 ${inboxStory1}: ${conflictType} — regulatory risk`,
                color: 'red' as const,
              },
            }),
            actions: conflictCount > 0
              ? [
                  { label: 'Resolve', icon: 'CheckCircle' },
                  { label: 'Explore Graph', icon: 'Share2' },
                ]
              : [
                  { label: 'Explore Graph', icon: 'Share2' },
                ],
          },
        ],
      },
      {
        id: `${slug}-analysis`,
        title: '🔍 Analysis & Refinement',
        cards: [
          {
            id: `${slug}-ac-review`,
            title: 'AC Review Queue',
            subtitle: 'AI-generated acceptance criteria',
            icon: 'Wand2',
            iconColor: 'accent-blue',
            span: 4,
            metric: { value: String(acDrafts), label: 'drafts pending' },
            description: `ACs generated for ${acStory1}, ${acStory2}, ${acStory3}.`,
            statusLine: `+${acGenSprint} generated this sprint · avg quality ${acQuality} ★`,
            extraRows: [
              { label: pickFrom(storyPools.acStories), value: `${rand(1, 8)} drafts` },
              { label: pickFrom(storyPools.acStories), value: `${rand(1, 6)} drafts` },
              { label: pickFrom(storyPools.acStories), value: `${rand(1, 4)} drafts` },
            ],
            actions: [
              { label: 'Review All', icon: 'Eye' },
              { label: 'Batch Approve', icon: 'CheckCircle' },
            ],
          },
          {
            id: `${slug}-bdd-review`,
            title: 'BDD Scenario Review',
            subtitle: 'Gherkin feature files',
            icon: 'FileCode',
            iconColor: 'accent-green',
            span: 4,
            metric: { value: String(bddTotal), label: 'active scenarios' },
            extraRows: [
              { label: 'Approved', value: String(bddApproved) },
              { label: 'Needs Rework', value: String(bddRework) },
              { label: 'Draft', value: String(bddDraft) },
            ],
            statusLine: `${bddRefinement} scenarios tagged for BA refinement`,
            description: `Linked to ${rand(5, 30)} story cards.`,
            actions: [
              { label: 'Browse', icon: 'FolderOpen' },
              { label: 'Generate', icon: 'Bot' },
            ],
          },
          {
            id: `${slug}-compliance-tags`,
            title: 'Compliance Tags',
            subtitle: 'Regulatory requirements mapping',
            icon: 'ShieldCheck',
            iconColor: untagged > 2 ? 'accent-amber' : 'accent-green',
            span: 4,
            metric: { value: String(complianceTotal), label: 'active tags' },
            extraRows: [
              { label: compliance1, value: `${gdpr} tagged` },
              { label: compliance2, value: `${sox} tagged` },
              { label: 'PCI-DSS', value: `${pci} tagged` },
              { label: 'Untagged stories', value: `${untagged} flagged` },
            ],
            statusLine: complianceStatus,
            ...(untagged > 2 && {
              highlightBox: { text: `⚠ ${untagged} stories need compliance review`, color: 'amber' as const },
            }),
            actions: [
              { label: 'Tag All', icon: 'Tag' },
              { label: 'Audit Report', icon: 'ScrollText' },
            ],
          },
        ],
      },
      {
        id: `${slug}-knowledge`,
        title: '🧠 Business Knowledge',
        cards: [
          {
            id: `${slug}-domain-rules`,
            title: 'Domain Patterns',
            subtitle: 'Extracted business rules',
            icon: 'Brain',
            iconColor: 'accent-green',
            span: 4,
            metric: { value: String(domainRules), label: 'active rules' },
            description: `Covering ${domain1}, ${domain2}, and related policies.`,
            statusLine: `+${domainNew} new patterns this sprint`,
            actions: [
              { label: 'Browse', icon: 'FolderOpen', onClick: 'domain-patterns-browse' },
              { label: 'Validate', icon: 'CheckCircle', onClick: 'domain-patterns-validate' },
            ],
          },
          {
            id: `${slug}-stakeholder-alignment`,
            title: 'Stakeholder Alignment',
            subtitle: 'Sign-off & review status',
            icon: 'Users',
            iconColor: 'accent-blue',
            span: 4,
            metric: { value: String(signOffs), label: 'pending sign-offs' },
            description: `${stakeholder1} and ${stakeholder2} review pending.`,
            statusLine: overdue > 0 ? `${stakeholder1} sign-off overdue by ${overdue} days` : 'All reviews on track',
            actions: [
              { label: 'Send Reminder', icon: 'Mail' },
              { label: 'Schedule Review', icon: 'Calendar' },
            ],
          },
          {
            id: `${slug}-meeting-intel`,
            title: 'Meeting Intelligence',
            subtitle: 'Transcript analysis',
            icon: 'Mic',
            iconColor: 'accent-green',
            span: 4,
            metric: { value: String(meetingIntel), label: 'pending analysis' },
            description: `${transcript1} and ${transcript2} recordings ready.`,
            statusLine: `Last processed: ${lastProcessed}h ago`,
            extraRows: [
              { label: transcript1, value: `${signals1} signals found` },
              { label: transcript2, value: `${signals2 === 0 ? 'New' : signals2 + ' signals found'}` },
            ],
            actions: [
              { label: 'Analyse', icon: 'Play', onClick: 'meeting-intel-analyse' },
              { label: 'Upload', icon: 'Upload', onClick: 'meeting-intel-upload' },
            ],
          },
        ],
      },
    ],
  };
}