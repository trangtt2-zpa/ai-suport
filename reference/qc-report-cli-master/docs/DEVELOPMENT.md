# Development

## Install Dependencies

Local development uses Bun:

```bash
bun install
```

CI installs the same dependencies with npm because `bun install` is unreliable on the internal GitLab runner. When dependencies change, update both lockfiles:

```bash
bun install
npm install --package-lock-only --ignore-scripts
```

Copy `.env.example` to `.env` and configure the values described in [INSTALL.md](../INSTALL.md). Bun loads `.env` automatically.

## Build

Build the QC, staging, and production runner as one executable Bun script:

```bash
bun run build
./dist/qc-report --version
./dist/qc-report --environment=QC PC-1234
```

The bundle contains the application but requires Bun, a local Chrome installation, and the Playwright packages installed by the project.

## Source Commands

Create or reuse a Payment Core test plan:

```bash
bun run testlink:create-plan -- 8B
```

Create or reuse all environment builds for a Jira Story and sprint:

```bash
bun run testlink:create-builds -- PC-1234 2026.08.B
```

Run the workflow directly from source:

```bash
bun run testlink:run-qc -- PC-1234
bun run testlink:run-stg -- PC-1234
bun run testlink:run-prd -- PC-1234
```

## Project Structure

```text
src/
|-- commands/       # Bun command entry points and argument handling
|-- workflows/      # QC, staging, and production orchestration
|-- testlink/       # TestLink browser actions, report API, and types
|-- jira/           # Jira issue and transition client
`-- shared/         # Configuration, environment, OTP, and sprint helpers
tests/              # Unit tests for deterministic shared logic
integration/        # Live Jira and TestLink integration tests
```

Keep stdout reserved for the final JSON command result. Write progress information to stderr. Browser selectors and TestLink HTTP details belong under `src/testlink/`; command files parse input, resolve configuration, invoke a workflow, and print its result.

## Validation

```bash
bun run test
bun run typecheck
bun run build
```

## Live Integration Test

The live test checks that `QC_USER` is an active Jira account, creates a Story in the nearest future sprint, and invokes the real CLI entry points. It runs QC twice and staging twice to verify both creation and reuse. The temporary Jira and TestLink records are retained for investigation.

```bash
bun run test:integration
```

This command changes Jira and TestLink. The package command sets `RUN_LIVE_INTEGRATION=true`; normal discovery through `bun test` skips the live test.

Scan retained Jira fixtures with:

```bash
bun run jira:test-fixtures scan
```

Removal is Jira-only and defaults to a dry run. Associated TestLink records are retained.

```bash
bun run jira:test-fixtures remove PC-1640
bun run jira:test-fixtures remove PC-1640 --execute
bun run jira:test-fixtures remove --older-than-days=7
bun run jira:test-fixtures remove --older-than-days=7 --execute
```
