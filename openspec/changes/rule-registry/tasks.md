## 1. rule-registry

- [ ] 1.1 Design and implement the public registration API for external detection rules and rewrite strategies
- [ ] 1.2 Enforce that a registered rule supplies a confidence-tier resolution strategy; reject registration otherwise
- [ ] 1.3 Implement `rules list` command, showing built-in and externally-registered rules together
- [ ] 1.4 Document (in code/docstrings) that custom macro distribution is out of scope for this package — no command generates `.sql` macro files into a user's `macros/` directory
