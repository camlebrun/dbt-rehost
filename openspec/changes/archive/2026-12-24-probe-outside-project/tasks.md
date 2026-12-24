Each task is red, green, then the whole suite.

## 1. Probes outside the project

- [x] 1.1 Red: with a model that raises on the target, `migrate --dry-run` fails today. Then with a source without `database`
- [x] 1.2 Red: a replaced macro that reads a `var` gives the same SQL as inside the project
- [x] 1.3 Green: `compile_probe` builds the temporary project. `profiles.yml` comes from where the tool found it
- [x] 1.4 Red then green: `dispatch` on `dbt` keeps the packages
- [x] 1.5 Red then green: the user's project is the same, file by file, after a probe that works and one that fails
- [x] 1.6 `macro_implementations` reads the manifest of the temporary project

## 2. Does dbt read the result

- [x] 2.1 Red: the converted project is parsed on the target, the same answer with `--dry-run` and `--yes`
- [x] 2.2 Red: the first refusal in the terminal, in the Markdown and in the JSON. The rate doesn't move
- [x] 2.3 Red: a source with a `database`, plain or already conditional, is read by dbt on ClickHouse once converted

## 3. Proof

- [x] 3.1 `/verify`: the suite, then `examples/fuel` on the five engines, same values
- [x] 3.2 The 20 pairs: same rates, no wrong value
- [x] 3.3 A copy of `dbt_fuel_project`, unchanged, `migrate --dry-run` to the five engines: a report each time
- [x] 3.4 README, `docs/architecture.md`, and `docs/verification.md`

## 4. The PR

- [x] 4.1 One subject, one commit per concern, no merge commit: rebase on `main` before the first push if it moved
- [x] 4.2 The description lists the tests, how to run them, and what wasn't tested. Opened once 3 is done
