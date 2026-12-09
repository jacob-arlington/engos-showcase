"""Provider declarations shared by onboarding and the integration API."""

from dataclasses import dataclass


@dataclass(frozen=True)
class CredentialField:
    key: str
    label: str
    secret: bool = False
    required: bool = True
    placeholder: str = ""


@dataclass(frozen=True)
class ProviderSpec:
    id: str
    label: str
    category: str
    auth_type: str
    fields: tuple[CredentialField, ...]
    access_mode: str = "read_only"
    note: str = ""
    unavailable_reason: str = ""

    def public_dict(self) -> dict[str, object]:
        from app.credential_vault import credential_encryption_ready
        from app.github_app import github_app_is_configured
        from app.provider_oauth import callback_uri, configured_posthog_regions, provider_is_configured

        oauth_configured = (
            provider_is_configured(self.id)
            if self.auth_type == "oauth_authorization_code"
            else False
        )
        github_app_configured = (
            github_app_is_configured(require_slug=True)
            if self.auth_type == "github_app"
            else False
        )
        storage_configured = credential_encryption_ready()
        private_url = self.auth_type == "private_url"
        connect_available = storage_configured and (oauth_configured or github_app_configured or private_url)
        if self.auth_type == "oauth_authorization_code":
            auth_method = "oauth"
        elif self.auth_type == "github_app":
            auth_method = "github_app"
        elif private_url:
            auth_method = "private_url"
        else:
            auth_method = "unavailable"

        if connect_available:
            availability_reason = None
        elif not storage_configured and (oauth_configured or github_app_configured or private_url):
            availability_reason = "EngOS secure credential storage is not configured, so sign-in is temporarily unavailable."
        elif self.auth_type in {"oauth_authorization_code", "github_app"}:
            availability_reason = "EngOS's provider app is not configured for this integration yet. End users do not create provider apps or supply credentials."
        else:
            availability_reason = self.unavailable_reason or "EngOS-managed sign-in is not available for this integration yet. It will appear here when secure approval is supported."

        oauth_redirect_uri = None
        if self.auth_type == "oauth_authorization_code":
            oauth_redirect_uri = callback_uri(self.id)
        fields = []
        for field in self.fields:
            if not (connect_available and self.auth_type in {"oauth_authorization_code", "private_url"} and not field.secret):
                continue
            public_field = {
                "key": field.key,
                "label": field.label,
                "secret": field.secret,
                "required": field.required,
                "placeholder": field.placeholder,
            }
            if self.id == "posthog" and field.key == "base_url":
                public_field["options"] = [
                    {"value": region, "label": "US Cloud" if region == "https://us.posthog.com" else "EU Cloud"}
                    for region in configured_posthog_regions()
                ]
            fields.append(public_field)

        return {
            "id": self.id,
            "label": self.label,
            "category": self.category,
            "auth_type": self.auth_type,
            "auth_method": auth_method,
            "oauth_configured": oauth_configured,
            "connect_available": connect_available,
            "availability_status": "available" if connect_available else "unavailable",
            "availability_reason": availability_reason,
            "status": "ready_to_connect" if connect_available else "unavailable",
            "oauth_redirect_uri": oauth_redirect_uri,
            "access_mode": self.access_mode,
            "note": self.note,
            "fields": fields,
        }


PROVIDERS: tuple[ProviderSpec, ...] = (
    ProviderSpec("jira", "Jira Cloud", "work_management", "oauth_authorization_code", (), "read_only", note="Connect using your Atlassian account and approve read-only project and issue access. My Story matches assignments only when Jira returns the assignee email under that user's privacy settings. EngOS stores a normalized email hash, not the raw email; hidden or unavailable addresses keep the card N/A."),
    ProviderSpec("azure_devops", "Azure DevOps Boards", "work_management", "oauth_authorization_code", (
        CredentialField("organization_url", "Organization URL", placeholder="https://dev.azure.com/example"),
        CredentialField("tenant_id", "Directory (tenant) ID (optional for directory guest accounts)", required=False, placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"),
    ), "read_only", note="Sign in with Microsoft and approve the requested Azure DevOps read permissions. Code Review Queue needs read-only access to repository code and metadata as well as pull requests. Existing connections need renewed consent for this access. New Azure DevOps connections use Microsoft Entra OAuth, not personal access tokens. My Story and My Test Queue match assignments only when the source returns an email-form identity; EngOS stores a normalized email hash, not the raw email."),
    ProviderSpec("github", "GitHub", "code", "github_app", (), note=(
        "Continue to GitHub to sign in, approve the EngOS GitHub App's read-only permissions, and choose the repositories it can access. EngOS never asks users to paste a GitHub token. It stores the installation ID encrypted and mints short-lived repository-scoped tokens only on the server. The GitHub App registration must request Metadata: read, Contents: read, Issues: read, Pull requests: read, Actions: read, Checks: read, Commit statuses: read, Deployments: read, Environments: read, Attestations: read, Code scanning alerts: read, and Dependabot alerts: read for the full set of GitHub-backed cards. Administration: read is optional and only adds classic branch-protection details; without it those details remain N/A. "
        "Contents: read allows EngOS to request GitHub's asynchronous SPDX dependency graph; only a bounded normalized package graph is retained. PR queues, My PRs/Review Requests, and submitted-review decisions use bounded snapshots. The cards do not evaluate pull-request mergeability or authorize releases. Deployments and environment names populate bounded deployment evidence; EngOS does not retain environment protection rules, deployment branch policies, provider logs, or provider-supplied status descriptions. Deployment Success remains N/A when required outcome/status coverage is unavailable and is never replaced with workflow-run status. Release Cycle Time matches successful deployments to exact SHA/ref values and requires Contents: read for the committer timestamp; only that timestamp is retained. "
        "For Artifact Cryptography, the App needs Attestations: read; EngOS checks up to five latest published releases per selected repository and reports N/A when evidence is missing. Security Findings and Automated Scanning need Code scanning alerts: read and enabled Code Scanning; Dependabot alerts: read adds dependency advisories and package-to-graph identity evidence. Vulnerable-range comparisons support PyPI/pip, npm, bounded numeric Maven intervals, and Go/Rust stable comparators; unsupported ecosystems/ranges remain review-required, and graph matches do not prove installed-binary impact. EngOS retains no PR/review bodies, assignee/reviewer names, code snippets, rule help, dismissal comments, dependency paths/manifests, or advisory descriptions."
    )),
    ProviderSpec("github_actions", "GitHub Actions", "ci_cd", "personal_access_token", (
        CredentialField("personal_access_token", "Fine-grained personal access token", True),
    ), note="For private repositories, grant read-only Actions repository permission to sync workflows, runs, and bounded artifact metadata for the 25 latest completed runs. EngOS stores artifact names, type/size/expiry metadata, and run lineage only; it does not download artifact archives or retain provider download URLs, workflow YAML, or author identities.", unavailable_reason="Connect GitHub above to import Actions workflows, runs and artifact metadata through the managed GitHub App. This separate legacy token connector is disabled; no personal access token is required."),
    ProviderSpec("sonarqube", "SonarQube", "code", "bearer_token", (
        CredentialField("base_url", "SonarQube URL", placeholder="https://sonarcloud.io"),
        CredentialField("organization", "SonarQube Cloud organization (optional for Server)", False, False, "organization-key"),
        CredentialField("api_token", "Read-only user token", True),
    ), note="Use a user token with Browse permission on selected projects. SonarQube Cloud requires the organization key; self-hosted servers must be allow-listed by the EngOS administrator. EngOS stores only allow-listed project measures and latest analysis dates, never source code or issue details. Analyses older than 30 days remain N/A."),
    ProviderSpec("celonis", "Celonis Process Intelligence", "operations", "oauth_client_credentials", (
        CredentialField("base_url", "Celonis team URL", placeholder="https://team.region.celonis.cloud"),
        CredentialField("client_id", "OAuth client ID"),
        CredentialField("client_secret", "OAuth client secret", True),
    ), note="Celonis currently needs machine-to-machine authentication. Customer connections stay unavailable until EngOS supports delegated user sign-in. Select one process-event record per project to avoid combining potentially overlapping case cohorts; EngOS stores aggregated process metrics only.", unavailable_reason="EngOS does not yet support delegated user sign-in for Celonis. Customer-provided client IDs and secrets are not accepted."),
    ProviderSpec("posthog", "PostHog Product Analytics", "product_analytics", "oauth_authorization_code", (
        CredentialField("base_url", "PostHog Cloud region", placeholder="https://us.posthog.com"),
    ), note="Choose an EngOS-configured PostHog Cloud region, sign in, and approve read-only project, event-definition, feature-flag, and query scopes. Select one accessible project after sign-in and map its exact events. EngOS keeps only 30-day aggregate counts, never person IDs or event rows; feature-flag lifecycle remains unavailable without change-history evidence."),
    ProviderSpec("surveymonkey", "SurveyMonkey Feedback", "customer_feedback", "oauth_authorization_code", (), note="Sign in to SurveyMonkey and approve the app's read-only survey and response scopes. Select one project-scoped survey and a discovered numeric rating question. EngOS retains only bounded aggregates, never respondents, identities, free text, or individual answers. Some SurveyMonkey plans and app approval may be required."),
    ProviderSpec("bamboohr", "BambooHR Workforce", "hris", "oauth_authorization_code", (
        CredentialField("company_domain", "BambooHR company subdomain", placeholder="company"),
    ), note="Sign in to the BambooHR company subdomain and approve read-only report access. EngOS requests only the employee dataset's eeid and status fields, uses employee IDs in memory to validate and count the complete roster, and retains aggregate active/inactive counts only. The Headcount & Capacity card reports active headcount; project allocations and workforce capacity remain N/A until an allocation source is connected."),
    ProviderSpec("slack", "Slack", "communications", "oauth_authorization_code", (), "read_only", note="Sign in to Slack and approve the EngOS app's read-only channel and message-history access. EngOS stores bounded, privacy-safe aggregates from selected channels. Disconnect clears EngOS credentials and imported connector data; Slack may keep its own app approval and browser sign-in session."),
    ProviderSpec("microsoft_teams", "Microsoft Teams", "communications", "oauth_authorization_code", (), "read_only", note="Sign in with Microsoft and approve read-only Microsoft Graph access. Collaboration Rate additionally requires Channel.ReadBasic.All, TeamMember.Read.All, and ChannelMessage.Read.All; message content is read transiently and only privacy-safe aggregate participation counts are stored after explicit onboarding confirmation."),
    ProviderSpec("gmail", "Gmail", "communications", "oauth_authorization_code", (), "read_only", note="Sign in with Google and approve metadata-only Gmail access. EngOS stores bounded metadata and does not request message-body access."),
    ProviderSpec("outlook", "Outlook", "communications", "oauth_authorization_code", (), "read_only", note="Sign in with Microsoft and approve read-only access to the selected mailbox folders. EngOS stores bounded records from selected folders."),
    ProviderSpec("zoom", "Zoom", "communications", "oauth_authorization_code", (), note="Sign in to Zoom and approve the read-only meeting scopes configured for the EngOS Zoom app. EngOS stores bounded meeting metadata only."),
    ProviderSpec("google_meet", "Google Meet", "communications", "oauth_authorization_code", (), note="Sign in with Google and approve read-only conference metadata access. The Google Meet scope is sensitive and the EngOS OAuth app may require Google verification before public use."),
    ProviderSpec("figma", "Figma", "design", "oauth_authorization_code", (
        CredentialField("team_id", "Figma team ID", False, False),
    ), "read_only", note="Sign in to Figma and approve read-only access. The optional Team ID limits discovery to one team; EngOS never asks you to paste a personal access token."),
    ProviderSpec("aws", "Amazon Web Services", "cloud", "access_key", (
        CredentialField("access_key_id", "Access key ID"),
        CredentialField("secret_access_key", "Secret access key", True),
        CredentialField("region", "AWS region", False, False, "us-east-1"),
    )),
    ProviderSpec("gcp", "Google Cloud", "cloud", "service_account", (
        CredentialField("service_account_json", "Service-account JSON", True),
        CredentialField("project_id", "Default project ID", False, False),
    )),
    ProviderSpec("azure", "Microsoft Azure", "cloud", "service_principal", (
        CredentialField("tenant_id", "Tenant ID"),
        CredentialField("client_id", "Client ID"),
        CredentialField("client_secret", "Client secret", True),
    )),
    ProviderSpec("azure_pipelines", "Azure Pipelines", "ci_cd", "personal_access_token", (
        CredentialField("organization_url", "Organization URL", placeholder="https://dev.azure.com/example"),
        CredentialField("personal_access_token", "Personal access token", True),
    ), note="Use a least-privilege read-only PAT with Project and Team (Read), Build (Read), and Test Management (Read) scopes. Build (Read) also enables bounded artifact metadata for the 25 latest completed builds; EngOS does not download artifact contents or retain provider download URLs. Per-test outcomes are read for at most the 25 latest completed automated runs per selected project and require complete result inventories; only test title, normalized outcome, duration, and a hashed case reference are retained. Identities, comments, failure messages, stack traces, and logs are discarded."),
    ProviderSpec("testrail", "TestRail", "testing", "api_key", (
        CredentialField("base_url", "TestRail instance URL", placeholder="https://example.testrail.io"),
        CredentialField("email", "TestRail username or email"),
        CredentialField("api_key", "TestRail API key", True),
    ), note="TestRail supports OAuth in eligible versions, but the permission boundary for this connector has not been verified as read-only.", unavailable_reason="EngOS has not enabled TestRail sign-in because the provider's current OAuth permissions do not confirm a read-only boundary. No API key form is offered."),
    ProviderSpec("jenkins", "Jenkins", "ci_cd", "api_token", (
        CredentialField("base_url", "Jenkins URL", placeholder="https://jenkins.example.com"),
        CredentialField("username", "Username"),
        CredentialField("api_token", "Jenkins API token", True),
    )),
    ProviderSpec("circleci", "CircleCI", "ci_cd", "personal_access_token", (
        CredentialField("personal_access_token", "CircleCI API token", True),
        CredentialField("project_slug", "Project slug (optional)", False, False, "gh/organization/repository"),
    )),
    ProviderSpec("gitlab_ci", "GitLab CI", "ci_cd", "oauth_authorization_code", (), note="Sign in to GitLab.com and approve EngOS read-only API access (read_api). EngOS stores the OAuth credentials server-side and syncs only selected projects. Self-managed GitLab is not enabled by this central app. GitLab CI pipeline evidence can be explicitly linked to requirements only from a complete latest inventory, bounded to 100 runs per selected project across the default project list and the parent_pipeline child-pipeline list; pipeline status alone does not prove acceptance. Deployment and environment inventories require API read access; Recent Deployments uses bounded deployment history, while Deployment Success requires explicit deployable success/failed outcomes and is separate from CI pipeline status. The Release workflow can separately match observed deployments to an exact entered ref or commit SHA and target environment; this does not prove complete service coverage or authorize promotion. Auto-Rollback Readiness can additionally compare a configured exact GitLab deployable/job name and known-good ref against provider-reported deployments; deployable metadata may be absent, in which case the card remains N/A. This telemetry does not prove an automatic trigger or service restoration. EngOS retains normalized deployment metadata only."),
    ProviderSpec("argocd", "Argo CD", "ci_cd", "bearer_token", (
        CredentialField("base_url", "Argo CD URL", placeholder="https://argocd.example.com"),
        CredentialField("auth_token", "Argo CD token", True),
    )),
    ProviderSpec("harness", "Harness", "ci_cd", "api_key", (
        CredentialField("base_url", "Harness API URL", False, False, "https://app.harness.io"),
        CredentialField("account_id", "Account identifier"),
        CredentialField("api_key", "Harness API key", True),
    )),
    ProviderSpec("prometheus", "Prometheus", "operations", "private_url", (
        CredentialField("base_url", "Prometheus URL", placeholder="http://prometheus:9090"),
    ), note="Private-network Prometheus only: EngOS stores no secret, refuses public and link-local addresses, and re-checks the address before every sync."),
)


PROVIDER_BY_ID = {provider.id: provider for provider in PROVIDERS}


SUPPORTED_CUSTOMER_AUTH_TYPES = frozenset({"oauth_authorization_code", "github_app", "private_url"})


def connection_unavailable_reason(
    provider_id: str,
    auth_type: str | None,
    settings: dict[str, object] | None = None,
) -> str | None:
    """Return a safe reason when a saved connection cannot use EngOS sign-in."""
    provider = PROVIDER_BY_ID.get(provider_id)
    if provider is None or provider.auth_type not in SUPPORTED_CUSTOMER_AUTH_TYPES or auth_type != provider.auth_type:
        return "integration_auth_method_unsupported"

    from app.credential_vault import credential_encryption_ready

    if not credential_encryption_ready():
        return "integration_secure_storage_unavailable"

    if provider.auth_type == "oauth_authorization_code":
        from app.provider_oauth import provider_is_configured

        context = {
            str(key): str(value)
            for key, value in (settings or {}).items()
            if isinstance(value, (str, int, float, bool))
        }
        if not provider_is_configured(provider_id, context or None):
            return "integration_provider_unavailable"
    elif provider.auth_type == "github_app":
        from app.github_app import github_app_is_configured

        if not github_app_is_configured(require_slug=True):
            return "integration_provider_unavailable"

    return None


def public_catalog() -> list[dict[str, object]]:
    return [provider.public_dict() for provider in PROVIDERS]
