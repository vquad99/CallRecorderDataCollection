---
name: security-scan
description: Run this repository's security scanners (gitleaks, OSV-Scanner, Trivy, Semgrep, zizmor, Checkov) the same way every time, on an exact copy of the committed code, and sort real findings from this project's known false alarms. Use before a release, after a dependency or workflow change, when asked for a security scan or audit of this repo, or to check what the weekly "Security scans" workflow reported.
---

# Security scan of this repository

The weekly workflow `.github/workflows/security-scan.yml` runs the same scanners in CI (report
only; results in the GitHub Security tab). This skill is the local run. Full details, versions
and checksums: `docs/SECURITY_TOOLS.md`. Results so far: `docs/SECURITY_AUDIT.md`.

## Rules

- **Never point a scanner at dubdesk.live** or any live host. Scan files, or a stack started
  locally or in CI.
- **Pinned tools only**, each in its own folder outside the repo, checked before use: the
  versions and SHA-256 values are in `docs/SECURITY_TOOLS.md` (the same as the workflow's).
  Python tools (Semgrep, Checkov) go in their own throwaway virtual environment, never in
  `backend/.venv`.
- **Scan a clean copy**: `git archive HEAD | tar -x -C <empty folder>`, so build output,
  `node_modules` and local files add no noise. gitleaks reads the real repository (`git` mode).
- **Never print a secret.** gitleaks with `--redact`; describe a hit by file, line and length.
- Report what ran and what did not. A tool that could not run is "not run", not "clean".

## Steps

1. Copy: `git archive HEAD | tar -x -C "$SCAN"` (`$SCAN` an empty folder outside the repo).
2. Secrets, all history (from the repo root):
   `gitleaks git . --redact --no-banner --report-format json --report-path "$OUT/gitleaks.json"`.
   `.gitleaksignore` lists accepted old hits, each with its reason.
3. Dependencies: `osv-scanner scan source -r "$SCAN"` (reads `backend/uv.lock` and
   `frontend/package-lock.json`; exit 1 = vulnerabilities found).
4. Images, Terraform, compose: `trivy fs --scanners vuln,misconfig "$SCAN"`.
5. Code: `semgrep scan --metrics=off --config p/python --config p/typescript --config p/react
   --config p/owasp-top-ten --config p/dockerfile --config p/github-actions --config p/secrets
   "$SCAN"`.
6. Workflows: `zizmor --offline .github/` (from the repo root).
7. Infrastructure (optional, overlaps Trivy): `checkov -d "$SCAN" --framework terraform
   dockerfile github_actions`.
8. Write the result into `docs/SECURITY_AUDIT.md` (date, commit, tool, counts, real findings) and
   fix real findings with a test (see `CLAUDE.md`).

## Known false alarms here (checked 2026-12-11; recheck when the code around them changes)

- Semgrep `avoid-sqlalchemy-text`: `text()` holds fixed SQL only (code sequences, index and
  default definitions built from constants).
- Semgrep `request-host-used` (`frontend/nginx.conf`): the backend builds links from
  `PUBLIC_APP_URL`, never from the Host header.
- Trivy/Checkov "no HEALTHCHECK": the compose files define each container's health check.
- Trivy/Checkov on `infra/aws/*.tf`: not applied to the live server (built by hand); hardening
  notes for when Terraform is used.
- Hard-coded passwords and database URLs in `backend/tests`, `frontend/src/**/*.test.*`,
  `frontend/journeys`: made-up test values.
- vibe-security-checker `INJ-040` ("../"): import paths and comments.

## Also available (user-level skills)

`vibe-check` (live header/CORS scan of a running copy, plus a 17-category code checklist) and
`vibe-security-checker` (pattern scan). Run the live scan only against a local or CI copy.
