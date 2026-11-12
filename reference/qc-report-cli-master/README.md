# QC Report Automation

QC Report Automation handles the TestLink and Jira work needed to move a Payment Core Story through QC, staging, and production. It runs with Bun and Playwright, uses a local Chrome session, and safely reuses records created by an earlier run.

## Features

### Prepare TestLink

The project can create a Payment Core regression test plan from a sprint value:

```bash
bun run testlink:create-plan -- 8B
```

The sprint may be written as `8B`, `08.B`, or `2026.08.B`. The command creates the following plan when it does not already exist:

```text
[PC][Payment Core] - Regression - Sprint 2026.08.B
```

It can also create or reuse the QC, staging, and production builds for a Jira Story:

```bash
bun run testlink:create-builds -- PC-1234 2026.08.B
```

These commands are available when running the project from source. The installed release provides the QC, staging, and production workflow described below.

### Run QC

Run the QC workflow with a Jira Story:

```bash
qc-report --environment=QC PC-1234
```

The Story must already be in `In Test`. The command reads its summary and active sprint, selects the corresponding TestLink plan, and creates or reuses the QC build and test case. It executes the test as Passed, sets `SBQC Status` to `PASSED`, syncs the report to Jira, and moves the linked Test Run to `Ready For Testing QC`.

Pass the sprint explicitly when Jira does not contain the expected sprint:

```bash
qc-report --environment=QC PC-1234 2026.08.A
```

### Run Staging or Production

After QC passes, run the same Story through staging or production:

```bash
qc-report --environment=STG PC-1234
qc-report --environment=PRD PC-1234
```

Both commands require the exact test case to have passed on the QC build for the same sprint. They reuse that test case and its existing plan link instead of creating another repository test case.

STG and production can select test cases explicitly by TestLink ID. Repeat `--test-case` or pass a comma-separated list:

```bash
qc-report --environment=STG PC-1234 --test-case=TEST-134000
qc-report --environment=PRD PC-1234 --test-cases=TEST-134000,TEST-134001
```

When IDs are provided, they replace the Jira-summary test-case selection for STG or PRD. The CLI does not require or execute the automatically derived QC test case. For each requested ID, it applies the Test Execution ID filter, resolves the matching internal test-case and version IDs, and executes that case as Passed on the target build. Each test case must already belong to the selected sprint plan.

Staging sets `Staging Status` to `PASSED`. Production sets `Production Status` to `PASSED`. Both sync the report to Jira without changing the linked Test Run status.

```mermaid
flowchart TB
    START(["Run QC, STG, or PRD command"]) --> JIRA["Read Jira summary and sprint"]
    JIRA --> TARGET{"Choose environment"}

    TARGET -->|QC| STATUS{"Story is In Test?"}
    STATUS -->|No| STOP(["Stop before changing TestLink"])
    STATUS -->|Yes| QC_SETUP["Log in, select plan, and create or reuse QC build"]
    QC_SETUP --> QC_CASE["Create or reuse test case and add it to the plan"]
    QC_CASE --> QC_PASS["Execute as Passed and set SBQC Status to PASSED"]
    QC_PASS --> QC_DONE(["Sync Jira and move Test Run to Ready For Testing QC"])

    TARGET -->|STG or PRD| VERIFY["Log in, select plan, and require the exact Passed QC test case"]
    VERIFY --> REUSE["Reuse the QC test case and its existing plan link"]
    REUSE --> DEPLOY_TARGET{"STG or PRD?"}

    DEPLOY_TARGET -->|STG| STG_RUN["Create or reuse STG build and execute as Passed"]
    STG_RUN --> STG_DONE(["Set Staging Status to PASSED and sync Jira"])

    DEPLOY_TARGET -->|PRD| PRD_RUN["Create or reuse PRD build and execute as Passed"]
    PRD_RUN --> PRD_DONE(["Set Production Status to PASSED and sync Jira"])

    STG_DONE --> UNCHANGED(["Linked Test Run status stays unchanged"])
    PRD_DONE --> UNCHANGED
```

Running the same command again reuses the existing TestLink records. It does not create duplicate builds, test cases, or plan links.

## Install A Release

Bun 1.3 or newer, npm, and a local Chrome installation are required.

Open the [GitLab Releases page](https://gitlab.zalopay.vn/paymentcoretest/agent/qc-report-cli/-/releases) and download the release archive. For example, after downloading `qc-report-0.1.3.tar.gz`, run:

```bash
tar -xzf qc-report-0.1.3.tar.gz
cd qc-report-0.1.3
npm link
qc-report --version
```

Copy the example configuration and provide the TestLink, Jira, and Chrome settings for your environment:

```bash
cp .env.example .env
```

Run the command from the directory containing `.env`:

```bash
qc-report --environment=QC PC-1234
```

See [INSTALL.md](INSTALL.md) for the complete installation and configuration reference.

## Documentation

Local development, validation, and integration testing are documented in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

The process for publishing a new version is documented in [docs/RELEASING.md](docs/RELEASING.md).
