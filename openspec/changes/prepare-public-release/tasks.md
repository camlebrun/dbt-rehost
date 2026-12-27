## 1. Install

- [ ] 1.1 CI job: build the wheel, install it in an empty environment, convert an example

## 2. Campaigns

- [x] 2.1 Give Trino 1800 MB in `jvm.config` and a container limit to match. `pairs.py` ran to the end with these values
      on 2026-12-27

## 3. Publish

- [x] 3.1 Shorten the README, with the limits on the first screen
- [x] 3.2 Ignore `SUIVI.md`, `LEARNING.md` and `.claude/sessions/`
- [ ] 3.3 After `remove-project-values`: filter the history into a new repository, scan it, ask before making it public
- [ ] 3.4 Turn on branch protection there, and close `governance-ci`
