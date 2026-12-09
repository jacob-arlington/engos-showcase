# Engineering OS — Product Vision & Roadmap

**Date:** 2026-04-11  
**Version:** 1.1  
**Status:** Draft — Founder Review  
**Author:** Product Strategy

---

## 1. What We Are Building

**Engineering OS** is the mission control plane for AI-assisted software delivery. It governs the entire lifecycle — from the moment a business user types a vague change request to the moment validated, tested, auditable code ships to production and is observed in production.

> *“The operating system for AI-assisted software engineering”*

Every enterprise is adopting AI coding tools. Nobody is governing them. Engineering OS is the governance, quality, and traceability layer that makes AI-assisted development enterprise-safe.

---

## 2. The Market Gap

The software industry is splitting into two realities:

### Reality A — What’s Happening Now

AI coding tools (Claude Code, Cursor, Copilot, Devin, Windsurf) generate code at unprecedented speed. Enterprises are adopting them under competitive pressure. But the output is ungoverned:

- No traceability from requirement to code to test to deploy
- No audit trail for compliance or regulatory review
- No quality gates between “AI wrote this” and “this shipped to production”
- No way to answer “why was this built this way?” six months later
- No systematic testing of AI-generated code beyond what the developer remembers to check

This is “vibe coding” at enterprise scale. It produces features nobody can audit, test, or trust.

### Reality B — What Enterprises Need

A control plane that doesn’t replace AI coding tools — it orchestrates, governs, and validates them. The AI agents write the code, but Engineering OS ensures:

- It’s the **right code** (traced to validated requirements)
- Built from the **right requirements** (elicited, challenged, and approved — not one-liners)
- Tested to the **right standard** (generated, scored, and executed test cases)
- Shipped with **full auditability** (every decision, every artifact, every approval linked)
- **Deployed and observed safely** (automated promotion, canary/blue-green, SLO-gated rollback, and post-deploy drift detection)

### Who Is Not Building This

| Category | Players | What They Do | What They Don’t Do |
|----------|---------|-------------|-------------------|
| AI Coding Tools | Claude Code, Cursor, Copilot, Devin | Generate code fast | Governance, traceability, testing |
| Test Automation | Selenium, Playwright, Cypress | Execute tests | Generate tests, manage requirements |
| Test Management | TestRail, Xray, Zephyr, qTest | Store and track tests | Generate tests, connect to requirements intelligence |
| Project Management | Jira, ADO, Linear | Track tickets | Elicit requirements, validate completeness, generate tests |
| CI/CD | GitHub Actions, GitLab CI, Jenkins | Run pipelines | Requirement traceability, quality scoring, drift detection |
| Security Scanning | Snyk, SonarQube, Semgrep | Find vulnerabilities | Connect findings to requirements or business context |

Nobody owns the full lifecycle. Every tool optimises one step. Engineering OS connects all steps into a governed, traceable, AI-augmented pipeline.

---

## 3. The Four-Stage Lifecycle

Engineering OS governs software delivery across four stages. Each stage has dedicated modules, but they share a unified data model, audit trail, and traceability chain.

```
 STAGE 1                STAGE 2               STAGE 3               STAGE 4
 REQUIREMENTS           DEVELOPMENT           QUALITY               RELEASE
 INTELLIGENCE           ORCHESTRATION         ASSURANCE             GOVERNANCE + CI/CD

 ┌──────────┐          ┌──────────┐          ┌──────────┐          ┌──────────────────────┐
 │ Chat     │          │ AI Agent │          │ Test     │          │ Go/No-Go + CI/CD     │
 │ Meetings │─────────▶│ Sessions │─────────▶│ Gen      │─────────▶│ Automation           │
 │ Jira/ADO │          │ Claude   │          │ Security │          │ - Promotion gates    │
 │ Slack    │          │ Cursor   │          │ Perf     │          │ - Deploy (canary,    │
 │ PRDs     │          │ Copilot  │          │ Execute  │          │   blue/green, FF)    │
 │ SAP CRs  │          │ Custom   │          │          │          │ - Post-deploy obs    │
 └──────────┘          └──────────┘          └──────────┘          │ - Rollback on SLO    │
                                                                    │   breach             │
                                                                    └──────────────────────┘

 "What to build"       "Build it right"      "Prove it works"      "Ship it safe"
```

### Stage 1 — Requirements Intelligence

**Problem:** Business users give one-liners. Teams implement the wrong thing. Testing starts too late from vague acceptance criteria.

**Solution:** AI-powered requirements elicitation that turns vague inputs into structured, testable, traceable requirements. Multiple entry points:

- **Conversational chat** — a business user types “Change the SAP expense approval threshold from £5K to £10K” and gets guided through a structured elicitation producing a proper story card with acceptance criteria, business rules, edge cases, and affected systems
- **Document ingestion** — PRDs, FSDs, meeting notes, Figma designs uploaded and analysed
- **Board sync** — Jira/ADO stories imported, analysed for completeness, enhanced with AI-generated acceptance criteria
- **Channel monitoring** — Slack/Teams conversations flagged as requirement signals, triaged by the team
- **Meeting capture** — Zoom/Teams meeting bots that extract action items and requirement signals from recordings

The output is always a **validated, approved, testable requirement** with full traceability back to its source — whether that source was a chat session, a document, a Jira ticket, or a meeting recording.

### Stage 2 — Development Orchestration

**Problem:** AI coding agents receive no structured input. Nobody monitors what they build. No audit trail connects the code they write to the requirement they were working from.

**Solution:** A control plane for AI-assisted development:

1. Engineering OS generates a **Development Brief** per story — acceptance criteria, evidence, architecture constraints, security policy, test expectations
2. The AI agent (Claude Code, Cursor, Copilot, or any agent via standard protocol) receives the brief and develops against it
3. Engineering OS monitors the session — file changes, AC coverage, cost, time
4. Governance gates: self-test → security scan → quality check → human review → UAT → merge
5. Full audit trail: which agent, which brief, which files, which tests passed, who approved

### Stage 3 — Quality Assurance

**Problem:** Testing is manual, fragmented, and disconnected from requirements. AI-generated code gets less testing than human-written code because teams don’t know what to test.

**Solution:** AI-powered test generation, management, and execution:

- **Test generation pipeline** — evidence extractors, knowledge merger, test planner, test generator, rule-based critic, LLM-as-Judge quality scoring
- **Test repository** — governed, versioned, searchable, with lifecycle states (DRAFT → APPROVED → ACTIVE → STALE → ARCHIVED)
- **Multi-channel execution** — Playwright automation, enterprise suite integration (BrowserStack, qTest, TestRail), manual step-by-step execution
- **Self-healing** — AI detects selector changes in automated tests, proposes fixes, retries
- **Drift detection** — monitors evidence changes and flags tests that may be stale

### Stage 4 — Release Governance + CI/CD Automation

**Problem:** Go/no-go decisions and deployment were manual, and post-deploy monitoring was disconnected from pre-deploy quality data.

**Solution:** Automated release readiness combined with CI/CD orchestration:

- **Go/No-Go scoring** — automated readiness assessment against configurable thresholds; the CI/CD pipeline enforces gates.
- **Compliance package** — auto-assembled: requirement → code → test → execution → approval chain
- **Traceability matrix** — requirement → test case → execution result → defect, fully linked
- **CI/CD Automation** — build signing, SBOM generation, IaC orchestration, environment promotion, deployment strategies (canary/blue-green), feature flags, post-deploy verification
- **Post-deploy monitoring loop** — drift detection continues after release; SLO breaches trigger automatic rollback and feed findings back to Quality Insights and test generation
- **Observability-driven decisions** — live metrics feed readiness scoring and can override promotion if SLOs degrade

---

## 4. The Enterprise Change Request Problem

This is the entry point that makes the product immediately valuable to large organisations.

### The Reality in Enterprise IT

In organisations running SAP, Workday, PowerApps, Salesforce, ServiceNow, and custom CRM systems:

1. **A business user has a need.** A finance manager needs to change an expense approval threshold. A HR lead needs a new onboarding workflow step. A sales ops manager needs a new field on the opportunity record.

2. **They submit a change request.** Typically a one-liner in a ticket system: “Change expense approval limit to £10K for Category B.” No fields specified. No rules defined. No edge cases considered. No affected systems mapped.

3. **The implementation team struggles.** Which approval workflow? Which SAP module? What happens to in-flight approvals? Does the audit log need updating? Does the report change? What about delegation rules? The team sends 5 emails asking for clarification. The business user answers 3 of them, incompletely.

4. **Development happens from incomplete information.** The developer (human or AI) builds what they understood, which is roughly 60% of what was needed.

5. **Testing is based on the incomplete requirement.** The QA team writes test cases against the vague one-liner. They cover the happy path. They miss the delegation edge case, the audit trail update, and the reporting impact.

6. **The change ships and breaks something.** Not the main thing — the main thing works. The delegation rules are wrong. The report shows stale data. The audit log is missing entries. A support ticket is filed. The cycle repeats.

### How Engineering OS Fixes This

**Step 1 — The business user opens an RI Chat session** (or the BA sends them a shared link).

They type: “Change expense approval limit to £10K for Category B.”

**Step 2 — The AI agent activates.** It has already loaded:
- The project’s Knowledge Base (past PRDs, system models, business rules)
- The existing requirements for this SAP module
- Generic SAP expense workflow knowledge (Phase 1) or live SAP config (Phase 3)

It responds: “I can see this project covers the SAP expense approval workflow with 12 existing requirements. I understand you want to increase the threshold for Category B from the current £5K to £10K. A few things I need to confirm before we draft this properly...”

**Step 3 — Guided elicitation.** The agent moves through phases:

- **DISCOVER** — “Does this affect all cost centres or just specific ones? Should in-flight approvals under the old threshold be grandfathered?”
- **CLARIFY** — “Based on the current workflow, changing this threshold also affects the delegation matrix — approvals over £7.5K currently route to the CFO. Should the £10K threshold trigger the same routing?”
- **CHALLENGE** — “I see a conflict with REQ-034, which sets the audit trigger at £5K. If the approval threshold moves to £10K but the audit trigger stays at £5K, approvals between £5K and £10K will be auto-approved but still audited. Is that the intended behaviour?”
- **DRAFT** — Full story card with acceptance criteria, business rules, affected systems, edge cases

**Step 4 — The output is a proper requirement.** Not a one-liner. A story card with:
- 6 acceptance criteria in Given/When/Then format
- 4 business rules, each confirmed or flagged for verification
- Affected systems mapped (SAP FI, audit module, reporting)
- Edge cases documented (in-flight approvals, delegation routing, multi-currency)
- Conflict with REQ-034 flagged and resolved

**Step 5 — Downstream automation kicks in.** The approved story card feeds directly into:
- Test generation (the pipeline has rich, testable acceptance criteria to work from)
- Development briefing (if Dev Orchestrator is active, the AI agent gets a complete brief)
- Traceability (the chat transcript is permanently linked — “why was AC-3 written this way?” is answerable forever)

**The result:** A change that would have taken 3 rounds of email clarification, produced incomplete tests, and shipped with edge case bugs — instead produces a complete, testable, traceable requirement in a single 15-minute conversation.

---

## 5. Module Architecture

Eight modules built on a shared platform core. Organisations buy what they need and expand incrementally.

### Platform Core (Included with Any Module)

The shared foundation:
- Multi-tenant workspace management (Organisation → Workspace → Application)
- Role-based access control (9 roles)
- Audit trail (every action: actor, timestamp, entity, details)
- Notification engine (email, Slack, Teams, in-app)
- API gateway (REST + WebSocket + webhooks)
- User management and authentication (SSO/SAML ready)
- Integration framework (adapter pattern for external tools)

### Module 1 — Evidence Hub

Enterprise data room for ingesting, classifying, and managing all software delivery artifacts.

- File upload with auto-detection of 8+ evidence types
- Evidence freshness tracking and coverage mapping
- Meeting Intelligence (Zoom/Teams/Meet capture, transcript analysis)
- Channel Monitoring (Slack/Teams passive monitoring, requirement signal classification)
- Evidence library with search, filter, preview, deduplication

**Standalone value:** Governed evidence library with meeting and channel intelligence.

### Module 2 — Requirements Intelligence

AI-powered requirements elicitation, analysis, and management.

- **RI Chat** — conversational requirements analyst (the flagship entry point)
  - Guided elicitation through DISCOVER → CLARIFY → DRAFT → REVIEW phases
  - Shared-link mode for business user self-serve
  - External trigger support (Jira webhook, Workday CR, Slack flag)
  - Knowledge Base context loading (past PRDs, system models, existing requirements)
  - Story card output (structured, testable, traceable)
  - Optional full PRD generation (async, stored in Evidence Hub)
- **Board sync** — Jira/ADO bidirectional sync
- **AI story completeness analysis** — vague/missing/gap detection
- **AI acceptance criteria generation** — Given/When/Then, evidence-cited
- **Acceptance Criteria Studio** — review, edit, approve, push to board
- **Requirements readiness scoring**

**Standalone value:** Better requirements, traceable acceptance criteria, AI-assisted BA workflows.

### Module 3 — Test Forge (AI Test Generation)

The core AI test case generation pipeline.

- 7-stage pipeline: INGEST → UNDERSTAND → PLAN → FORGE → CERTIFY → EXECUTE → DRIFT
- 8 parallel evidence extractors + knowledge merger
- Conflict, gap, and assumption detection
- Test planner with coverage strategy
- Test generator with structured output and quality scoring
- Critic (rule-based quality gates) + Judge (LLM-as-Judge, 5-dimension rubric)
- Human-in-the-loop gates at UNDERSTAND, FORGE, and CERTIFY stages
- Multi-provider LLM support with per-task model routing

**Standalone value:** AI-generated, evidence-traced, quality-scored test cases.

### Module 4 — Test Runner (Execution)

Multi-channel test execution and result aggregation.

- Playwright Runner (AI converts structured tests to executable scripts)
- On-Prem Gateway (lightweight agent for internal/VPN apps)
- Self-Healing (AI detects selector changes, proposes fixes, retries)
- Enterprise Suite Integrations (BrowserStack, qTest, TestRail, Zephyr)
- Manual Execution (step-by-step with pass/fail/blocked)
- Unified result aggregation across all channels
- Execution drift detection

**Standalone value:** Governed test execution with self-healing and multi-channel support.

### Module 5 — Dev Orchestrator

Control plane for AI-assisted software development.

- Development Brief Generator (from requirements + evidence + architecture + security policy)
- Agent Integration API (standard protocol for AI coding agents)
- Agent Adapters (Claude Code, Cursor, Copilot Workspace, Devin, Aider, custom)
- Session Monitoring (real-time file changes, AC coverage, cost tracking)
- Development Governance Gates (self-test → security → quality → review → UAT → merge)
- Agent Fleet Management (registry, authorisation, per-agent policies)
- Agent Analytics (success rate, cost, speed, quality — AI vs human comparison)

**Standalone value:** Governed AI-assisted development with briefs, monitoring, and review gates.

### Module 6 — Security Shield

Comprehensive security, performance, and compliance testing.

- SAST (Semgrep/CodeQL)
- DAST (OWASP ZAP via gateway)
- Dependency Audit (Snyk/Trivy for CVE and license scanning)
- Secrets Scanning (Gitleaks/TruffleHog)
- AI Code Scrutiny (hallucination pattern checks)
- Performance Testing (k6/Locust load tests, SLA benchmarks)
- Accessibility Testing (axe-core/Lighthouse, WCAG 2.1)
- Visual Regression (Playwright screenshot diff)
- API Contract Testing (Schemathesis/Dredd vs OpenAPI)

**Standalone value:** Automated security scanning infrastructure for any codebase.

### Module 7 — Quality Insights

Dashboards, reporting, compliance, and organisational intelligence.

- SDLC Cycle Dashboard (milestones through lifecycle phases)
- Go/No-Go Decision Support (automated readiness scoring, formal decision recording)
- Persona-specific dashboards (7 role-optimised views)
- AI Cost Centre (spend tracking, budgets, model performance comparison)
- Reporting (Quality Certificate, Traceability Report, Compliance Package, Drift Report)
- Knowledge Base (learned patterns, rejection reasons, anti-patterns, quality trends)
- Traceability Matrix (requirement → test → execution → result)

**Standalone value:** Project dashboards and reporting (richer with more modules).

### Module 8 — Mission Control

Unified command centre tying all modules together.

- Single pane across requirements, development, quality, release
- Sprint/Release orchestration (track stories from requirement to deploy)
- Cross-module workflow automation (auto-trigger downstream modules)
- Custom workflow builder (org-specific workflows)
- Organisation-wide analytics (aggregate across workspaces and projects)
- Executive dashboard (board-level view)

**Standalone value:** None (orchestration layer — requires 3+ other modules).

### Module 9 — CI/CD Automation

Governed, auditable deployment pipelines integrated with the traceability matrix.

- Pipeline as Code and curated template library
- Environment promotion paths (dev → staging → pre-prod → prod) with approval gates
- Secrets and configuration management (integration with Vault/SSM/Keyless)
- IaC planning & apply orchestration (Terraform/Pulumi/Ansible) with plan review and approval
- Deployment strategies (canary, blue/green, feature flags) with automated health verification
- Post-deploy verification (synthetic checks, SLO validation, automated rollback triggers)
- Integration adapters for GitHub Actions, GitLab CI, Jenkins, ArgoCD, Flux, and on-prem runners

**Standalone value:** Replace fragmented CI scripts and manual promotion steps with governed, auditable pipelines tied to the traceability matrix and readiness gates.

**Dependencies:** Requires Test Runner results, Security Shield scan outputs, and Release Governance readiness score to gate promotions.

### Module Dependency Map

```
Platform Core (always included)
│
├── Evidence Hub ←────────── standalone
│   ├── Requirements Intelligence
│   │   └── (enriches Test Forge and Dev Orchestrator)
│   ├── Test Forge
│   │   └── Test Runner
│   └── Dev Orchestrator
│
├── Security Shield ←─────── standalone
│
├── Quality Insights ←────── standalone (richer with more modules)
│
├── CI/CD Automation ←────── requires Test Runner + Security Shield + Quality Insights
│
└── Mission Control ←──────── requires 3+ modules
```

---

## 6. Product Packaging

| Tier | Modules Included | Target Buyer | Use Case |
|------|-----------------|-------------|----------|
| **QA Starter** | Core + Evidence Hub + Test Forge | QA Lead / QA Manager | AI test generation from evidence |
| **QA Professional** | + Test Runner | Head of QA | Full test lifecycle with execution |
| **Quality Platform** | + Requirements Intelligence + Security Shield | VP QA / VP Engineering | Requirements-to-results pipeline with security |
| **Engineering OS** | + Dev Orchestrator + CI/CD Automation + Mission Control | CTO / VP Engineering | Full lifecycle governance |

A la carte: any module purchasable individually with required dependencies.

---

## 7. Ship Sequence & Rationale

### Guiding Principle: Win the Left Side First

The product wins by owning the **Requirements-to-Results** pipeline before attempting to govern development and release. The rationale:

1. **Requirements Intelligence + Test Generation is immediately valuable** — it replaces 3-4 tools (Jira for requirements authoring, manual test writing, TestRail for management, scattered execution) with one governed pipeline.
2. **Dev Orchestrator requires AI agent ecosystem stability** — Claude Code, Cursor, and Copilot APIs are evolving weekly. Building adapters too early means constant maintenance.
3. **CI/CD Automation requires stable test and security outputs** — pipeline gates depend on Test Runner and Security Shield to enforce quality and safety before promotion.
4. **Security Shield requires deep third-party integration** — Semgrep, Snyk, ZAP, k6 each have their own APIs, auth, and result formats.
5. **Mission Control only makes sense when there are modules to control** — it’s the capstone, not the foundation.

### Ship Waves

| Wave | Timeline | What Ships | Tier Unlocked | Strategic Value |
|------|----------|-----------|---------------|-----------------|
| **Wave 1** | Months 1–3 | Platform Core + Evidence Hub + Test Forge | QA Starter | First customers. Core value prop: AI test generation from evidence. |
| **Wave 2** | Months 3–5 | Test Runner | QA Professional | Complete test lifecycle. Customers can execute what they generate. |
| **Wave 3** | Months 5–7 | Requirements Intelligence (incl. RI Chat) + Quality Insights | Quality Platform (partial) | **The strategic wave.** RI Chat becomes the flagship entry point. Business users enter the platform. Reporting gives managers visibility. |
| **Wave 4** | Months 7–9 | Security Shield | Quality Platform | Enterprise security checkbox. Required for regulated industries. |
| **Wave 5** | Months 9–12 | Dev Orchestrator + CI/CD Automation | Engineering OS (partial) | Govern AI coding agents and automate promotion pipelines. CI/CD Automation depends on stable Test Runner and Security Shield outputs. |
| **Wave 6** | Months 12–14 | Mission Control | Engineering OS | Capstone. Single pane of glass for the entire lifecycle, consuming CI/CD promotion state and observability signals. |

### Why RI Chat Ships in Wave 3, Not Wave 1

RI Chat is the most compelling feature for business users. But it ships in Wave 3 because:

1. **Wave 1 proves the core** — test generation needs to work before we extend upstream.
2. **RI Chat needs the Knowledge Base** — which accumulates from Evidence Hub and Test Forge usage in Waves 1–2.
3. **RI Chat needs existing requirements** — the challenger behaviour is most valuable when it can cross-reference against a populated requirements database.
4. **Wave 3 timing creates a “wow” expansion** — existing customers on QA Starter get a dramatically richer product, driving upgrades.

However, **RI Chat should be prototyped during Wave 1–2** and offered as an early-access feature to design partners.

---

## 8. Requirements Intelligence Chat — The Flagship Entry Point

### Why This Is the Wedge Feature

RI Chat is the single feature that pulls new personas into the platform. Evidence Hub and Test Forge serve QA teams. RI Chat serves **business users, BAs, and product owners** — the people who define what gets built.

Once a business user has used RI Chat to create a requirement, the platform has:
- A structured requirement (feeds Test Forge)
- An audit trail (the chat transcript)
- A relationship (the business user returns for their next change request)
- Domain knowledge (accumulated in the Knowledge Base)

This is the network effect: every conversation makes the system smarter for the next conversation.

### The Guided Elicitation Model

RI Chat is not a chatbot. It is a **domain-expert requirements analyst** that happens to be AI. Its behaviour model:

**Propose, don’t just ask.** Instead of “What fields are affected?”, the agent says “Based on the SAP expense workflow in this project, this change likely affects the approval_limit, delegation_threshold, and audit_trigger fields. Does that match your intent?”

**Challenge, don’t block.** Instead of rejecting incomplete input, the agent flags: “Your acceptance criteria don’t cover the error path. What should happen when the SAP call fails? I’d suggest: the system displays an error message and retains the form data for retry.”

**Reference, don’t guess.** Instead of hallucinating, the agent grounds everything in loaded context: “The last time this workflow was changed (REQ-034, March 2026), the QA team needed 3 additional test scenarios for the approval matrix. Should we include similar coverage?”

**Simplify for business users.** In shared-link mode, the agent uses plain language, shorter questions, more reassurance, and no platform jargon. The interface collapses to a focused chat — no sidebar, no enterprise chrome.

### Three Layers of Context Intelligence

| Layer | Phase 1 | Phase 2 | Phase 3 |
|-------|---------|---------|---------|
| **Knowledge Base** | Project app model, past PRDs, business rules from prior ingestion | + Org-uploaded system config docs, field catalogues | + Learned patterns from all sessions across workspace |
| **Existing Requirements** | All current requirements loaded from DB, pgvector similarity matching | + Cross-project conflict detection | + Dependency graph (changing requirement A affects requirements B, C) |
| **System Connectors** | Generic platform knowledge (SAP, Workday, CRM standard workflows) | + Document connector (org-specific config docs) | + Live connectors (SAP OData, Workday REST, Salesforce REST, ServiceNow Table API) |

**Phase 1 delivers 60–70% of the value** with zero integration work. The agent’s built-in knowledge of enterprise system workflows, combined with the project’s Knowledge Base, is enough to guide most elicitation sessions. Live connectors are Phase 3 — they add precision, not capability.

### Output: Story Card → Full PRD

Every RI Chat session produces a **Story Card** at minimum:
- Title, user story, acceptance criteria (Given/When/Then)
- Business rules (each flagged: Confirmed / Inferred / Needs Verification)
- Priority, affected system, change type
- Linked chat transcript (permanent traceability)

On demand, the user can trigger **Full PRD generation** — a comprehensive document with business context, workflow diagrams, field specifications, edge cases, assumptions, and open items. The PRD is stored in the Evidence Hub as a first-class evidence document and automatically feeds the next test generation run.

---

## 9. Three Operating Modes

Every application runs each module in one of three modes:

### Forge Mode — Start from Zero

No external board or existing test library required.
- **In RI:** AI ingests raw documents and generates epics, stories, and acceptance criteria from scratch.
- **In Test Forge:** AI takes approved RI output and generates test cases from scratch.

### Enhance Mode — Import and Improve

Connect to an existing system.
- **In RI:** Import from Jira/ADO/Linear. AI analyses imported stories for quality — rewrites vague ACs, adds missing edge cases, converts plain text to BDD.
- **In Test Forge:** Import existing test cases from TestRail/Xray/Zephyr. AI analyses coverage gaps, improves weak test steps, updates stale tests.

### Hybrid Mode — Both Sources

Imported items plus new documents simultaneously.
- **In RI:** Imported board items + uploaded documents. AI reconciles: matches stories to document sections, detects conflicts, generates net-new stories only for uncovered areas.
- **In Test Forge:** Existing imported TCs + fresh RI output + new artifacts. AI fills coverage gaps without duplicating what exists.

Mode is set per module, per application. A BA can run RI in Enhance mode (improving Jira stories) while QA runs Test Forge in Forge mode (generating fresh TCs from those improved stories).

---

## 10. Personas & RBAC

### Seven Primary Personas

| Persona | Primary Stage | Key Needs | Dashboard Focus |
|---------|--------------|-----------|-----------------|
| **Business Analyst / PO** | Requirements | Create and enhance stories, ACs, BDD scenarios. Use RI Chat. | Story queue, AC suggestions, requirements coverage |
| **QA Engineer** | Quality | Generate TCs, review drafts, execute tests | Pipeline queue, review queue, drift alerts |
| **QA Lead** | Quality | Approve TCs, monitor quality trends, manage team | Approvals, portfolio health, AI spend |
| **SDET** | Quality | Generate automation candidates, manage test suites | Coverage map, automation readiness, script management |
| **Developer** | Development | Trigger generation from code changes, track drift | Coverage, PR impact, CI status |
| **Engineering Manager** | Development | Govern AI agent sessions, fleet management, velocity | Agent sessions, fleet, code review, velocity |
| **DevSecOps** | Release | Vulnerabilities, scans, secrets, compliance | Vulnerability queue, scan results, compliance status |
| **Release Manager** | Release | Release readiness score, go/no-go decisions, deployment promotion | Readiness dashboard, traceability, compliance package, pipeline status |
| **Executive / Stakeholder** | All (read-only) | Coverage health, quality trends, risk summary | Executive dashboard, cross-app metrics |

### Nine RBAC Roles

Admin, Engineering Manager, QA Manager, DevSecOps, QA Lead, BA/PO, Developer, Reviewer, Stakeholder. Granular permissions per module per capability.

---

## 11. Competitive Positioning

### Versus AI Coding Tools (Claude Code, Cursor, Copilot, Devin)

**They generate code. We govern everything around it.**

Engineering OS is not a competitor — it’s the missing layer. AI coding tools generate code faster than teams can test, review, or audit it. Engineering OS provides the requirements that feed them, the tests that validate them, the security scans that check them, and the audit trail that makes the output enterprise-acceptable.

**The pitch to enterprises:** “Let your teams use any AI coding tool they want. Engineering OS ensures the output meets your quality, security, and compliance standards — regardless of which tool produced it.”

### Versus Test Management (TestRail, Xray, Zephyr, qTest)

**They store tests. We generate, score, execute, and govern them.**

Test management tools are databases with workflows. They don’t generate tests, don’t score quality, don’t detect drift, and don’t connect to requirements intelligence. Engineering OS replaces them as the test system of record while adding AI generation, quality scoring, multi-channel execution, and full lifecycle traceability.

### Versus Requirements Tools (Jira, ADO, Linear)

**They track tickets. We elicit and validate requirements.**

Jira is a ticket system. It captures what was typed, not what was meant. RI Chat actively guides users through elicitation, challenges gaps, cross-references existing requirements, and produces structured, testable output. The story card has acceptance criteria, business rules, edge cases, and traceability — not a title and a one-paragraph description.

### Versus QA AI Startups

**They automate one step. We own the lifecycle.**

Most QA AI startups focus on one capability: test generation from screenshots, or autonomous browser testing, or AI-generated Playwright scripts. Engineering OS connects the full lifecycle — from the moment a business user has an idea to the moment tested code ships to production and is observed post-deploy. The competitive moat is the traceability chain and the accumulating Knowledge Base, not any single AI capability.

---

## 12. The Flywheel

Engineering OS has a compounding advantage:

```
Business user creates requirement via RI Chat
        │
        ▼
Knowledge Base accumulates domain knowledge
        │
        ▼
Next RI Chat session is smarter (references past CRs, existing requirements, known conflicts)
        │
        ▼
Better requirements produce better test cases (higher judge scores, fewer gaps)
        │
        ▼
Execution results feed back (which tests fail, which edge cases matter)
        │
        ▼
Knowledge Base learns quality patterns (what makes a good requirement for this project)
        │
        ▼
The system gets measurably better at every step over time
```

By session 50, the agent knows the SAP expense workflow intimately. By session 200, it knows the entire organisation’s system landscape. By session 1000, it’s the most knowledgeable “analyst” in the building — and it never forgets, never goes on leave, and never misses a cross-reference.

**This is the moat.** A competitor can replicate any single feature. They cannot replicate an organisation’s accumulated Knowledge Base.

---

## 13. Success Metrics

### Product Metrics

| Metric | Target | Why It Matters |
|--------|--------|----------------|
| Time from CR to approved requirement | < 30 minutes (via RI Chat) vs. 3-5 days (traditional) | Validates the RI Chat value prop |
| Requirement completeness score (pre vs post) | 40% → 85%+ (AC coverage, edge cases, business rules) | Proves the AI elicitation quality |
| Test case generation to approval rate | > 70% of generated TCs approved at CERTIFY gate | Proves pipeline quality |
| Average judge score | > 3.5/5.0 across all dimensions | Quality threshold |
| Traceability completeness | 100% of approved TCs linked to requirements and evidence | Governance promise |
| Drift detection latency | < 24 hours from evidence change to affected test flagging | Continuous quality |
| Requirements conflict detection rate | > 80% of conflicts caught during elicitation (vs. found during testing) | Shift-left validation |
| CI/CD pipeline success rate | > 85% first-promotion success | Pipeline reliability |
| Time-to-prod | < 1 hour from merge to prod for green pipelines | Speed to market |
| Rollback frequency | Low; auto-rollback triggered by SLO breaches only | Stability |
| Post-deploy SLO compliance | > 99% of deployments meet SLOs after promotion | Production reliability |

### Business Metrics

| Metric | Target | Why It Matters |
|--------|--------|----------------|
| Module expansion rate | 60% of QA Starter customers upgrade within 6 months | Validates the module packaging strategy |
| RI Chat adoption by business users | 40% of requirements created via chat (vs. manual) within 3 months of Wave 3 | Validates the flagship entry point |
| Net retention | > 130% | Module expansion drives revenue growth |
| Time to value | First pipeline run within 1 hour of signup | Low friction onboarding |

---

## 14. Technical Architecture Summary

### Stack

| Layer | Technology |
|-------|------------|
| Backend | Python 3.12+, FastAPI, Celery + Redis, PostgreSQL 16 + pgvector |
| Agent Framework | LangChain/LangGraph (structured output, human-in-the-loop gates, checkpointing) |
| LLM Providers | Anthropic, OpenAI, Google Gemini, Groq, Ollama, any OpenAI-compatible endpoint |
| Observability | LangSmith (LLM tracing + token tracking) |
| Frontend | Next.js 15 (App Router), TypeScript, Tailwind CSS 4, shadcn/ui |
| State Management | Zustand (global) + TanStack Query (server state) |
| Real-time | WebSocket (pipeline progress, drift alerts, notifications) |
| CI/CD Runtime | GitHub Actions/GitLab CI or Jenkins + ArgoCD/Flux for Kubernetes; self-hosted runners for air-gapped envs |

### Key Architectural Decisions

1. **LangGraph for pipeline orchestration** — human-in-the-loop gates, checkpoint-based persistence, conditional retry loops.
2. **Multi-provider model routing** — any LLM provider per task type, configurable per workspace.
3. **PydanticAI for RI Chat agent** — lightweight, conversation-focused, no graph overhead needed for single-agent elicitation.
4. **pgvector for semantic search** — duplicate detection, conflict detection, Knowledge Base retrieval.
5. **Jinja2 prompt templates** — versioned, editable, A/B testable prompt management.
6. **Fernet encryption** — API keys encrypted at rest.
7. **Pipeline as Code** with centralized template registry and versioning.
8. **Promotion gates enforced by CI/CD** using readiness score, security scan results, and test approval status.
9. **Auto-rollback on SLO breaches** post-deploy; rollback events linked into traceability chain.
10. **Secrets as code** via Vault/SSM with environment-specific access policies.
11. **Artifact signing & SBOM generation** for supply chain integrity.
12. **Blue-green and canary deployments** with automated health checks and traffic shifting.
13. **Observability-driven gating** — live SLOs and error budgets can block or auto-rollback deployments.

---

## 15. What Is Built Today

As of 2026-04-11, the product has a working frontend with mockup data across all core modules:

| Module | Status | What Exists |
|--------|--------|-------------|
| Platform Core | Shell complete | App shell, sidebar, navigation, application switcher, workspace context |
| Evidence Hub | UI mockup | Evidence upload, type detection, freshness tracking, library |
| Requirements Intelligence | UI mockup + RI Chat design approved | Stories board, AC studio. Chat spec finalised, implementation starting |
| Test Forge | UI mockup | Pipeline workspace (7 stages), test generation, pipeline runs |
| Test Repository | UI mockup | Test case list, test suites, coverage map |
| Test Runner | UI mockup | Run queue, execution list, results |
| Quality Insights | UI mockup | Dashboard, drift monitor, release readiness |
| AI Understanding | UI mockup | Knowledge Base, app model, test patterns, generation history |
| Dev Orchestrator | Design started | Agent adapters and orchestration plans |
| Security Shield | Design started | SAST/DAST and dependency audit plans |
| Mission Control | Design started | Governance and dashboard wireframes |
| CI/CD Automation | Design started | Pipeline templates, promotion gate definitions, adapter stubs for GitHub Actions/GitLab CI/ArgoCD |

Backend: v1.0 shipped 2026-04-03 with full PydanticAI pipeline (3,344 LOC Python). LangChain/LangGraph migration spec complete. 301 tests passing.

---

## 16. Open Questions

1. **Pricing model** — per-seat, per-project, per-generation-run, or usage-based? Module pricing vs. tier pricing?
2. **Self-hosted vs. cloud** — enterprise customers in regulated industries may require on-prem deployment. How much do we invest in self-hosted packaging?
3. **RI Chat as standalone product** — could RI Chat be offered as a standalone SaaS tool (not requiring the full platform) to capture business analyst market share before QA teams adopt?
4. **Agent marketplace** — should Dev Orchestrator support community-contributed agent adapters, or keep adapters first-party only?
5. **White-labeling** — enterprise customers (consulting firms, system integrators) may want to white-label the platform for their clients. Worth the engineering investment?

---

## 17. The Bet

Engineering OS bets that:

1. **AI-assisted development will be universal within 2 years** — every enterprise team will use AI coding tools.
2. **Governance will be the bottleneck** — not generation speed, but trust, auditability, and quality assurance.
3. **Requirements are the highest-leverage intervention point** — fixing a vague requirement prevents 10 downstream defects.
4. **Accumulated knowledge compounds** — an organisation’s Knowledge Base becomes its most valuable asset in the platform.
5. **The lifecycle is the moat** — any single AI capability can be replicated; the full traceable lifecycle from requirement to production (including deployment and observation) cannot.

Nobody else is building this. The AI coding tool companies are focused on generation speed. The test management companies are focused on their existing workflows. The project management companies are focused on ticket tracking. Engineering OS sits in the gap between all of them — the governance layer that makes AI-assisted software delivery enterprise-safe.

---

*This document should be reviewed and revised as the product evolves. It is a living strategy, not a fixed plan.*