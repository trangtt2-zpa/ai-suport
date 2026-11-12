# Repository Guidelines

## Project Structure

This repository generates QA test-plan drafts for Jira epics and Confluence.

- `scripts/` contains the Python CLI workflow: Jira/Confluence clients, ticket-section parsing, template filling, draft creation, and draft updates.
- `references/` contains the content schema, template documentation, plaintext fallback, cached Confluence storage-format template, and environment example.
- `content.json` is the current generated-plan input; use it as a schema example, not as a place to store credentials.
- `SKILL.md` defines the end-to-end operating workflow and should be read before changing the generator.
- There is currently no dedicated test directory or test framework.

## Development Setup and Commands

Use a virtual environment; do not install dependencies into system Python:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r scripts/requirements.txt
```

Useful commands:

```bash
python3 scripts/jira_client.py ABC-101 --out /tmp/issues.json
python3 scripts/confluence_client.py resolve "<page-url>"
python3 scripts/confluence_client.py text <page-id>
python3 scripts/fill_template.py --template references/template_storage_cache.html \
  --content content.json --title "Test Plan - Example" --out /tmp/plan.html
python3 scripts/create_draft.py --epic-key ABC-100 --epic-title "Example" --content content.json
```

The final command creates a Confluence draft. Use only with valid internal credentials and VPN access.

## Coding Style and Validation

Follow existing Python style: 4-space indentation, `snake_case` functions/variables, descriptive CLI flags, UTF-8 text, and small single-purpose client functions. Keep API access in the appropriate client module. Validate JSON with `python3 -m json.tool content.json` and render locally with `fill_template.py` before creating a draft. No formatter or linter is configured.

## Testing Guidelines

No automated test suite is present. For changes, perform smoke checks covering JSON/schema validation, template rendering, mocked or sandbox Jira/Confluence reads, and draft creation/update behavior. Preserve `TODO`/`TBD` placeholders for execution data that is not yet known.

## Commits and Pull Requests

Git history is not available in this workspace, so no repository-specific commit convention can be inferred. Use concise imperative subjects (for example, `Add draft section updater`) and keep each commit focused. Pull requests should explain the workflow or schema impact, list validation commands, identify configuration changes, and avoid including `.env.local`, tokens, or generated secrets.

## Configuration and Security

Copy `references/env.local.example` to `.env.local`. Keep Jira and Confluence tokens local; never print, commit, or place them in `content.json`. Treat cached Confluence content and generated drafts as potentially internal data. Use `/tmp` for fetched issue JSON and rendered HTML during development.
