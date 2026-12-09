# engOS (Engineering OS): showcase

> **Showcase copy.** This is a public snapshot of engOS, an engineering and product management platform I designed and built end to end. The production repository is private. This copy has no commit history, its deployment and machine-specific config have been removed, and the demo projects use **made-up names**, so any resemblance to real projects is a placeholder. It is **not meant to be deployed as-is**.
>
> Built by **[Amirreza Vossough (Jacob A.)](https://github.com/jacob-arlington)**, Product Builder & Design Engineer.

## The idea

Every team is adopting AI coding tools, but few are governing them. engOS is the mission-control layer for AI-assisted software delivery. It connects Jira, GitHub and Azure DevOps with AI agents to track work from a change request through development, QA, release gates and deployment, and turns that evidence into quality scores and insights for each role on the team.

See [PRODUCT_VISION_AND_ROADMAP.md](PRODUCT_VISION_AND_ROADMAP.md) and [PERSONAS.md](PERSONAS.md) for the product thinking behind it.

## What I built

- **Product and UX:** role-based dashboards for engineering managers, QA, SDETs, DevSecOps, release managers, business analysts and stakeholders, built from a card-based design system, with Gantt timelines and project views.
- **Integrations:** GitHub (an app, OAuth, Projects, PR CI, JUnit and SARIF results, SBOM attestations), Azure DevOps (PR evidence, flaky-test statistics, release inventory), Jira, GitLab and Slack, through a unified OAuth and credential layer.
- **Release governance:** release gates, gate overrides with an audit trail, release reviews and quality scores calculated from real CI evidence.
- **AI:** AI recommendations, agent task tracking and LLM usage tracking through OpenAI-compatible providers.
- **Backend:** Python FastAPI, SQLAlchemy and Alembic migrations, Postgres with pgvector, and Celery workers on Redis.
- **Frontend:** React, TypeScript, Vite and Zustand.
- **Quality:** a large pytest suite, browser integration tests, rendered-card contract tests, load tests and Semgrep security scanning. The CI workflow definitions are in [`docs/ci-workflows/`](docs/ci-workflows/).
- **AI-assisted workflow:** designed, specified and built with AI coding agents as an engineering partner.

**Stack:** React · TypeScript · Vite · Zustand · Python · FastAPI · SQLAlchemy · Postgres/pgvector · Celery · Redis · Docker · Nginx · Prometheus

## Repository layout

| Path | What's there |
|---|---|
| `src/` | React frontend: views, components, card data and stores |
| `backend/app/` | FastAPI services, integrations, governance logic and tests |
| `backend/migrations/` | Alembic database migrations |
| `docker/` | Nginx, Prometheus and integration-test images |
| `scripts/` | Test, contract and load-testing tooling |
| `docs/ci-workflows/` | GitHub Actions definitions (inactive in this copy) |
