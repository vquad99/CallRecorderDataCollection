# Security tools

Which security tools this repository uses, where they run, and how to run them by hand. Chosen
and checked on 2026-12-11 (D-202): each tool's licence, upkeep and published advisories were
looked at before use, and each download is checked before it runs.

## Where each check runs

| Check | On every push and pull request (`ci.yml`, blocks a deploy when it fails) | Weekly and on demand (`security-scan.yml`, report only) |
|---|---|---|
| Secrets | gitleaks (the push's new commits) | gitleaks (all history) |
| Python packages | pip-audit | OSV-Scanner (`uv.lock`) |
| npm packages | `npm audit --audit-level=moderate` | OSV-Scanner (`package-lock.json`) |
| Code patterns (SAST) | ruff (incl. its bandit rules), mypy, eslint | Semgrep |
| Images, compose, Terraform | container start-up jobs; pinning tests | Trivy |
| GitHub workflows | pinning tests (`test_pinned_build_inputs.py`) | zizmor |
| Access rules | `test_security_access.py` (every route, every role) | — |
| Browser behaviour | Playwright journeys (Chromium; Edge locally) | — |

**Weekly package updates** (`updates.yml`, D-205): not a scanner, but it keeps packages current.
Its push job applies only the patch whose SHA-256 the first job gave as its output, so package
code run during the checks cannot swap it (D-207).
It needed one new permission, recorded here: a deploy key with **write** access to this
repository (GitHub > Settings > Deploy keys, "weekly updates (D-205)"), whose private half is the
secret `WEEKLY_UPDATES_KEY` of the `weekly-updates` environment (only `main` may use it). Only the
workflow's last job reads it; that job runs no package's code. To stop the updates: disable the
workflow in Actions; to take the right away: delete the deploy key.

The weekly run's results are in the repository's Security tab (Code scanning) and in the run's
summary. It never runs on a push, so it never holds up a deploy (the server waits only for the
push's own CI runs, D-188).

## Tools

| Tool | Version | Source, licence | Checked by | Notes |
|---|---|---|---|---|
| gitleaks | 8.30.1 | github.com/gitleaks/gitleaks, MIT | SHA-256 from the release | `.gitleaksignore` lists accepted old hits, each with its reason |
| OSV-Scanner | 2.7.1 | github.com/google/osv-scanner, Apache-2.0 | SHA-256 from the release | Sends package names and versions to osv.dev |
| Trivy | 0.77.0 | github.com/aquasecurity/trivy, Apache-2.0 | SHA-256 from an immutable release | Advisory GHSA-69fq-xp46-6x23: v0.69.4 to v0.69.6 and the `trivy-action`/`setup-trivy` actions were hijacked in March 2026. Use the binary, never those actions by tag |
| Semgrep | 1.189.0 | github.com/semgrep/semgrep, LGPL-2.1 | Docker image digest in CI; pinned pip version locally | Run with `--metrics=off`; rules come from the Semgrep registry |
| zizmor | 1.33.1 | github.com/zizmorcore/zizmor, MIT | SHA-256 from GitHub's release record; build attestation checked locally | Advisory GHSA-f42p-wjw5-97qh: debug logging printed credentials in old versions; do not use `--verbose` with a token |
| Checkov | 3.4.14 | github.com/bridgecrewio/checkov, Apache-2.0 | Pinned pip version | Local only: overlaps Trivy for Terraform and Dockerfiles |
| vibe-check | benavlabs/vibe-check 3afad99 | MIT | Read before use | User-level agent skill: live header scan of a running copy, and a 17-area code checklist |
| vibe-security-checker | sondberg84/vibe-security-checker 9623c95 | MIT | Read before use | User-level agent skill: pattern scan; many false alarms here (see the security-scan skill) |

The SHA-256 values are in `.github/workflows/security-scan.yml`; use the same ones locally.

## Running them locally

Rules: never point a scanner at dubdesk.live; keep each tool in its own folder outside the
repository; Python tools in their own virtual environment, never in `backend/.venv`; never print
a secret. The `security-scan` skill (`.claude/skills/security-scan/SKILL.md`) has the same steps
for an AI agent, with this project's known false alarms.

```sh
SCAN=$(mktemp -d); git archive HEAD | tar -x -C "$SCAN"      # an exact copy of the commit
gitleaks git . --redact --no-banner                           # all history, from the repo root
osv-scanner scan source -r "$SCAN"                            # exit 1 = vulnerabilities found
trivy fs --scanners vuln,misconfig "$SCAN"
semgrep scan --metrics=off --config p/python --config p/typescript --config p/react \
  --config p/owasp-top-ten --config p/dockerfile --config p/github-actions --config p/secrets "$SCAN"
zizmor --offline .github/                                     # from the repo root
checkov -d "$SCAN" --framework terraform dockerfile github_actions
```

On Windows the same releases exist as `.exe` or `.zip` files (gitleaks `windows_x64.zip`, Trivy
`windows-64bit.zip`, `osv-scanner_windows_amd64.exe`, zizmor
`x86_64-pc-windows-msvc.zip`); check each against its release's checksum file. Semgrep and
Checkov: `python -m venv <folder>`, then `pip install semgrep==1.189.0 checkov==3.4.14` in it.

## Moving a tool to a new version

1. Read the release notes and the project's security advisories.
2. Wait 7 days after the release (the same rule as for packages, D-203).
3. Take the new SHA-256 from the release's checksum file (or the image digest), update
   `security-scan.yml` and this page, and run the workflow by hand once.

## Not adopted

- **CodeQL:** Semgrep covers the same languages here; CodeQL can be added later as GitHub's
  default setup (no file needed).
- **OWASP ZAP (DAST):** not run yet. It must run against a local or CI copy only, never the live
  site.
- **A live scan in CI:** vibe-check's `check.py` could run against the AWS stack CI already
  starts behind HTTPS; not added yet.
