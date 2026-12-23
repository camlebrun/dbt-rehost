## 1. Governance and CI

- [x] 1.1 Add GitHub Actions workflow: lint + type-check on every PR
- [x] 1.2 Add `bandit`, secret scanning (e.g. `gitleaks`), and `pip-audit` to CI
- [x] 1.3 Add pytest-based test suite with a minimum coverage gate in CI
- [x] 1.4 Add `commitlint` (conventional commits) enforcement in CI
- [x] 1.5 Add PR template requiring a linked OpenSpec change ID
- [x] 1.6 Add `CODEOWNERS`
- [ ] 1.7 Enable branch protection on `main` (required status checks, no required review) once 1.1-1.4's checks exist
- [x] 1.8 Add release workflow: `vX.Y.Z` tag on `main` triggers build + GitHub Release + changelog generation from conventional commits
- [x] 1.9 Add `CONTRIBUTING.md` documenting the OpenSpec-first workflow (propose → apply) as the required process for non-trivial changes
