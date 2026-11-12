# Releasing

GitLab CI publishes releases from semantic-version tags. Merge requests and the default branch run type checking, unit tests, and a build. A matching tag also uploads the release archive to the generic package registry and creates a GitLab Release.

## Create A Version

The commit to release must already be on a remote branch. Create the first release with an explicit version:

```bash
python3 scripts/release.py 0.1.0
```

After the first release, use a semantic-version bump or provide another explicit version:

```bash
python3 scripts/release.py patch
python3 scripts/release.py minor
python3 scripts/release.py major
python3 scripts/release.py minor --pre rc
python3 scripts/release.py prerelease
```

The script shows the target tag and commit before asking for confirmation. Use `--dry-run` to inspect a release without changing Git, `--ref <sha>` to tag a specific pushed commit, or `--yes` to skip confirmation.

Pushing the tag starts the release pipeline. The tag version is embedded in the executable and overrides the development version in `package.json`.

## Pipeline Output

| Trigger | Jobs | Output |
| --- | --- | --- |
| Merge request | `verify` -> `build` | Job artifact, expires in 4 weeks |
| Default branch | `verify` -> `build` | Job artifact, expires in 4 weeks |
| Tag `v*` | `verify` -> `build` -> `publish` | Generic package and GitLab Release |

The publish job packages the executable, `.env.example`, `INSTALL.md`, and the Playwright runtime as `qc-report-<version>.tar.gz`. It adds the archive to the [GitLab Releases page](https://gitlab.zalopay.vn/paymentcoretest/agent/qc-report-cli/-/releases).

The project or its parent GitLab group must provide a masked `CI_GIT_TOKEN` with API access so the publish job can create releases. Package uploads use the built-in `CI_JOB_TOKEN`.
