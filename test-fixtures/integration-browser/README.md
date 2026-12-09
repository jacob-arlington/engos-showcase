# Integration UI regression fixture

Exercises the actual `ProjectIntegrationsSettingsView`, shared onboarding
`IntegrationConnectDialog`, and completion bridge in Chromium. Provider consent
pages and API responses are simulated; this is not a live provider acceptance test.
All external requests are intercepted or rejected and the container runs offline.
No deployment environment, provider token, or database is mounted.

From the repository root:

```powershell
rtk proxy docker build -f docker/Dockerfile.integration-browser -t engos-integration-browser-tests .
rtk proxy docker run --rm --network=none --cap-drop=ALL --security-opt=no-new-privileges --memory=2g --cpus=2 --shm-size=256m engos-integration-browser-tests
```

Each of GitHub, Slack, Jira, and Azure DevOps has eight browser cases: blocked
popup, missing operator configuration, denial, early closure, invalid-state
response, wrong callback nonce, cancellation from EngOS, and approval/resource
selection/disconnect/account switch. Assertions check request payloads, no sync
before selection, popup closure, and no reused account/resource selection.
Disconnect persistence and provider revocation remain backend/live-test concerns:
this fixture tests the UI response to the API, not database deletion itself.

The fixture is a separate Vite entrypoint and is not deployed. Browser tooling
is installed only in its dedicated image, not added to the app dependencies.
The `browser` job in EngOS Integration Regressions runs these cases on pull
requests and main pushes and saves a JUnit artifact for seven days.
