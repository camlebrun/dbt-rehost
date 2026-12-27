## 1. Check the name

- [x] 1.1 Check that `dbt-rehost` is free on PyPI (`https://pypi.org/pypi/dbt-rehost/json`, ask before the request) and on GitHub

## 2. Rename

- [x] 2.1 `git mv dbt_portable dbt_rehost`, substitute the old names everywhere but the archive, `openspec/specs/` and the generated files
- [x] 2.2 Replace `my-project` in `rules.py` and `my-bucket` in the current tree
- [x] 2.3 README: first sentence says the SQL is rewritten
- [x] 2.4 Reinstall, run the tests, `ruff`, `mypy`; run the campaigns again if `test_pairs.py` asks for it
- [x] 2.5 Run the `verify` skill; a search for the old name outside the archive finds nothing
- [ ] 2.6 PR here, merged once CI is green

## 3. Copy

- [ ] 3.1 Fresh clone, `git filter-repo` on `main`: replace the two names, drop the tags, apply the email decision
- [ ] 3.2 `gitleaks` on all commits and search for the two names: nothing found
- [ ] 3.3 Create `camlebrun/dbt-rehost` as private and push `main`
- [ ] 3.4 CI green there

## 4. Release

- [ ] 4.1 Tag `v1.0.0` on `main` of the new repository and push it
- [ ] 4.2 The GitHub Release is published with the wheel and the sdist, and the wheel installs
