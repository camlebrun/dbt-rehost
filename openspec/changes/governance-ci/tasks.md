## 1. Governance and CI

- [ ] 1.1 Add GitHub Actions workflow: lint + type-check on every PR
- [ ] 1.2 Add `bandit`, secret scanning (e.g. `gitleaks`), and `pip-audit` to CI
- [ ] 1.3 Add pytest-based test suite with a minimum coverage gate in CI
- [ ] 1.4 Add `commitlint` (conventional commits) enforcement in CI
- [ ] 1.5 Add PR template requiring a linked OpenSpec change ID
- [ ] 1.6 Add `CODEOWNERS`
- [ ] 1.7 Enable branch protection on `main` (required reviews + required status checks) once 1.1-1.4's checks exist
- [ ] 1.8 Add release workflow: `vX.Y.Z` tag on `main` triggers build + PyPI publish + changelog generation from conventional commits
- [ ] 1.9 Add `CONTRIBUTING.md` documenting the OpenSpec-first workflow (propose → apply) as the required process for non-trivial changes
