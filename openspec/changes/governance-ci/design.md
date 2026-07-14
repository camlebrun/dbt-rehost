## Context

Stakeholder: solo maintainer building this for reuse across dbt projects, not just the one it started in — governance here substitutes for the code-review depth a larger team would otherwise provide.

## Goals / Non-Goals

**Goals:**
- Governance is CI-enforced, not documentation-only.
- Releases are reproducible, automated semver tags, not manual version bumps/uploads.

**Non-Goals:**
- True GitOps (continuous reconciliation of live infrastructure state). Not applicable — this is a published package, not deployed infrastructure; the equivalent rigor here is CI/CD + branch protection + semver release automation.

## Decisions

**1. Governance is CI-enforced, not documentation-only.**
PR template requires a linked OpenSpec change; CI runs `openspec validate`, `commitlint` (conventional commits, required for the semver automation), lint/type-check, `bandit`, secret scanning, `pip-audit`, and tests; branch protection on `main` (required reviews + required status checks) is turned on as soon as the CI checks it references exist — not before, since a protection rule requiring a nonexistent check blocks all merges.

**2. Release convention: semver git tags trigger the publish workflow.**
A tag push on `main` builds and publishes to PyPI and generates the changelog from conventional commits — no manual version bump or manual PyPI upload.

## Risks / Trade-offs

- [Risk] Enabling branch protection before its referenced CI checks exist blocks all merges. → Mitigation: task ordering — CI workflow tasks land before the branch-protection task.

## Migration Plan

Layered in progressively alongside `dialect-config` through `rule-registry`, not blocking them.
