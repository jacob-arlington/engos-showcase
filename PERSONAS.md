# Engineering OS — Personas & Roles

## Overview

Engineering OS serves seven primary user personas across the software delivery lifecycle. Each persona has specific needs, capabilities, and dashboard focus.

---

## 1. Developer

**Primary Stage:** Development

**Key Needs:**
- View impact of code changes on test coverage
- Understand acceptance criteria and requirements
- Check CI status and pipeline failures
- Browse knowledge base for patterns

**Capabilities:**
- View requirements and acceptance criteria
- Browse test cases linked to code changes
- View pipeline runs and status
- Access knowledge base and learning resources

**Dashboard Focus:**
- Coverage impact by change
- Pipeline status
- Linked test cases
- PRD context

**Access Level:** Member

---

## 2. BA / PO

**Primary Stage:** Requirements

**Key Needs:**
- Create and enhance user stories
- Write acceptance criteria in BDD format
- Use RI Chat for guided elicitation
- Track story status and approvals

**Capabilities:**
- Create and edit stories via RI Chat
- Generate and review acceptance criteria
- Upload and manage PRDs
- View requirements coverage dashboard
- Approve/reject AC suggestions

**Dashboard Focus:**
- Story queue
- AC suggestions
- Requirements coverage
- Traceability to evidence

**Access Level:** Lead

---

## 3. QA Engineer

**Primary Stage:** Quality

**Key Needs:**
- Generate test cases from requirements
- Review and approve generated tests
- Execute tests and analyze results
- Report and track defects

**Capabilities:**
- View and filter test cases
- Review AI-generated tests
- Execute manual and automated tests
- Track test results and coverage
- View drift alerts

**Dashboard Focus:**
- Pipeline queue (ready for review)
- Test coverage
- Execution results
- Drift alerts

**Access Level:** Member

---

## 4. QA Lead / Manager

**Primary Stage:** Quality

**Key Needs:**
- Approve test cases and test suites
- Monitor portfolio quality trends
- Manage team and workload
- Track AI spend and budgets

**Capabilities:**
- Approve/reject test cases at CERTIFY gate
- Manage test suites and coverage
- View quality metrics and trends
- Access AI cost centre
- Manage team roles and permissions

**Dashboard Focus:**
- Approvals queue
- Portfolio health
- AI spend tracking
- Quality trends

**Access Level:** Lead

---

## 5. Eng Manager

**Primary Stage:** Development

**Key Needs:**
- Monitor development progress
- Govern AI agent usage
- Track team velocity and quality
- Manage agent fleet and policies

**Capabilities:**
- View development sessions
- Manage agent adapters and policies
- View team metrics and velocity
- Access fleet analytics
- View code review queue

**Dashboard Focus:**
- Agent sessions
- Fleet health
- Velocity metrics
- Code review status

**Access Level:** Lead

---

## 6. Release Manager

**Primary Stage:** Release & Deployment

**Key Needs:**
- Make release readiness decisions
- Review compliance and traceability
- Approve deployment promotions
- View post-deploy status

**Capabilities:**
- Review release readiness dashboard
- Generate compliance packages
- View traceability matrix
- Approve/block deployment promotions
- Monitor post-deploy health

**Dashboard Focus:**
- Release readiness
- Compliance package
- Deployment promotions
- SLO/SLA status

**Access Level:** Lead

---

## 7. Stakeholder / Executive

**Primary Stage:** All (read-only)

**Key Needs:**
- High-level visibility into delivery
- Quality and risk summary
- Compliance and audit status
- Budget and cost trends

**Capabilities:**
- View executive dashboard
- See cross-project metrics
- View compliance status
- Access audit trail (read-only)
- View quality trends

**Dashboard Focus:**
- Executive dashboard
- Cross-project metrics
- Risk summary
- Compliance/audit status

**Access Level:** Viewer

---

## Access Levels

| Level | Capabilities |
|-------|-------------|
| **Viewer** | Read-only access to assigned dashboards. Cannot create, edit, or approve items. |
| **Member** | Read-write access to own work items. Can submit for review but cannot approve. |
| **Lead** | Can approve and manage team work. Can set policies and manage permissions. |
| **Admin** | Full access. Can manage users, roles, integrations, and all system settings. |

---

## RBAC Permissions

| Role | Create Stories | Create Tests | Approve Tests | Approve Stories | Manage Agents | Release Approvals | Admin | View |
|------|---|---|---|---|---|---|---|---|
| **Developer** | - | - | - | - | - | - | - | ✓ |
| **BA / PO** | ✓ | - | - | - | - | - | - | ✓ |
| **QA Engineer** | - | ✓ | - | - | - | - | - | ✓ |
| **QA Lead** | - | ✓ | ✓ | - | - | - | - | ✓ |
| **Eng Manager** | - | - | - | - | ✓ | - | - | ✓ |
| **Release Manager** | - | - | - | - | - | ✓ | - | ✓ |
| **Stakeholder** | - | - | - | - | - | - | - | ✓ |

---

## Typical Workflows

### Bug Fix (Simple)
1. **Developer** discovers bug, creates task
2. **QA Engineer** generates test case from bug description
3. **Developer** fixes bug and passes tests
4. **Release Manager** approves for deployment

### New Feature (Standard)
1. **BA/PO** uses RI Chat to elicit and structure requirement
2. **QA Lead** reviews and approves story
3. **QA Engineer** generates test cases from ACs
4. **QA Lead** approves tests
5. **Developer** implements against requirement
6. **QA Engineer** executes tests, reports results
7. **Release Manager** checks readiness, approves deployment

### Release Decision
1. **QA Lead** ensures all tests passed
2. **Release Manager** reviews compliance package and traceability
3. **Release Manager** checks post-deploy monitoring readiness
4. **Release Manager** makes go/no-go decision
5. **CI/CD** executes deployment automation

---

## Future Personas (Roadmap)

- **DevSecOps** — Manages security scanning, compliance, secrets
- **AI Analyst** — Interprets AI agent patterns, cost optimization, performance tuning
- **Product Manager** — Feature planning, market intelligence, roadmap coordination
