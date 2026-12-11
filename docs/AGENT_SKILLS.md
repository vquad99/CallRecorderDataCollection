# Agent instructions and skills

What AI coding agents (Claude Code and others) are given for this repository, where it lives,
and what was looked at and decided on 2026-12-11 (D-202). Skills are folders with a `SKILL.md`
that an agent loads when a task matches its description.

## In this repository (everyone who clones it gets these)

| What | Where | Purpose |
|---|---|---|
| Project instructions | `CLAUDE.md` | The stack, the checks, ten secure coding rules for this codebase, and what every change must include (test, decision row, guide, practice) |
| `security-scan` skill | `.claude/skills/security-scan/SKILL.md` | Runs gitleaks, OSV-Scanner, Trivy, Semgrep, zizmor and Checkov the same way every time, on a clean copy, never against the live site; lists this project's known false alarms |

Keep them short and true: when a rule in `CLAUDE.md` changes in the code (a helper renamed, a
check added), change `CLAUDE.md` in the same commit.

## On the owner's machine (user level, not in the repository)

| Skill | Source (commit) | Licence | State |
|---|---|---|---|
| vibe-check | github.com/benavlabs/vibe-check (3afad99) | MIT | Installed before this audit; identical to the source |
| vibe-security-checker | github.com/sondberg84/vibe-security-checker (9623c95) | MIT | Installed 2026-12-11 after reading all its code: standard library only; its dependency check sends package names to osv.dev |
| webapp-testing | github.com/anthropics/skills, `skills/webapp-testing` (c82f95b) | Apache-2.0 | Installed 2026-12-11 after reading. Needs Python Playwright, which is not installed (not in `backend/.venv`; a separate environment if wanted). Its examples write to Linux paths |
| Superpowers | github.com/obra/superpowers, v7.0.2 (22f0b46) | MIT | Reviewed 2026-12-11; **not installed yet**: needs the owner to type the commands below |

Superpowers adds 15 workflow skills and a start-of-session hook that tells the agent to use them
for nearly every task. Nothing malicious was found. Points to know for this project:

- Its worktree and branch workflow conflicts with this project's way of working (commits go
  straight to `main`); the user's own instructions take priority over its skills.
- Some skills commit files without asking (`docs/superpowers/specs/`, `docs/superpowers/plans/`,
  `.worktrees` in `.gitignore`) and one runs `npm install` / `pip install` in a new worktree.
- Its optional browser view loads a logo from primeradiant.com unless
  `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC` or `SUPERPOWERS_DISABLE_TELEMETRY` is set.

To install it at the reviewed version, in Claude Code:

```
/plugin marketplace add https://github.com/obra/superpowers.git#v7.0.2
/plugin install superpowers@superpowers-dev
```

(or `superpowers@claude-plugins-official` from Anthropic's marketplace, which pinned the same
commit on 2026-12-11; turn off its auto-update to stay on the reviewed version).

## Looked at and not added

- **anthropics/skills, the rest:** `docx`, `pdf`, `pptx`, `xlsx`, `skill-creator` and `claude-api`
  are already available to the owner; the others (art, branding, Slack) do not apply.
- **OWASP ASVS 5.0 and the Web Security Testing Guide:** standards, not tools. Used as the
  coverage map in `docs/SECURITY_AUDIT.md`.
- **Trivy, gitleaks, Semgrep, OSV-Scanner, zizmor, Checkov:** tools, not skills: see
  `docs/SECURITY_TOOLS.md`; the `security-scan` skill runs them.

## Rules for adding a skill

1. Read every file it contains, hooks and scripts first, before installing.
2. Pin it to a commit or release; record the source, commit and licence (a `SOURCE.txt` next to
   a user-level skill, this page for the repository).
3. Prefer a project skill (in `.claude/skills/`) for anything about this codebase, and keep
   personal preferences out of the repository.
4. A skill never overrides `CLAUDE.md`'s rules on production, secrets or data.
