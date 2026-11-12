# QC Report CLI

## Requirements
- https://security.vng.com.vn/token-gateway/account/login/?next=/token-gateway/token/token 
- Bun 1.3 or newer
- npm
- A local Chrome or Chrome for Testing installation
- Access to the internal TestLink and Jira instances

## Install

Download an archive from the [GitLab Releases page](https://gitlab.zalopay.vn/paymentcoretest/agent/qc-report-cli/-/releases). For example:

```bash
tar -xzf qc-report-0.1.3.tar.gz
cd qc-report-0.1.3
npm link
qc-report --version
```

Copy the example environment file:

```bash
cp .env.example .env
```

## Configuration

| Variable | Purpose |
| --- | --- |
| `TESTLINK_BASE_URL` | TestLink base URL |
| `TESTLINK_USER_DATA_DIR` | Signed-in Chrome user-data directory |
| `TESTLINK_CHROME_EXECUTABLE` | Chrome executable used by Playwright |
| `TESTLINK_HEADLESS` | Defaults to `true`; set to `false` to show the browser window |
| `QC_USER` | TestLink login name |
| `QC_PASS` | TestLink base password before the OTP suffix |
| `QC_OTP_SECRET` | Base32 secret used to generate the login OTP |
| `JIRA_BASE_URL` | Jira base URL |
| `QC_JIRA_TOKEN` | Jira personal access token used for issue lookup and report sync |

The default Chrome profile is `~/.cache/chrome-devtools-mcp/qc-report`. The CLI creates it automatically on first use. Chrome permits only one process to use a profile at a time, so close any other Chrome process using that profile before running the CLI. The TestLink login is retained in the profile.

## Run

Run the CLI from the directory containing the configured `.env` file:

```bash
qc-report --environment=QC PC-1234
qc-report --environment=STG PC-1234
qc-report --environment=PRD PC-1234
```

To select existing TestLink cases explicitly on STG or PRD, repeat `--test-case` or use a comma-separated list:

```bash
qc-report --environment=PRD PC-1234 --test-case=TEST-134000 --test-case=TEST-134001
qc-report --environment=STG PC-1234 --test-cases=134000,134001
```

Providing one or more IDs replaces the Jira-summary test-case selection for STG/PRD, so the command does not require a Passed QC execution for the automatically derived title.

Use `qc-report --version` to print the installed version. To remove the global link, run:

```bash
npm unlink --global qc-report
```
