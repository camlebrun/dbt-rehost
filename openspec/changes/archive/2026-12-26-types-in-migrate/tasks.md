Each task is red, green, then the whole suite.

## 1. Read what is missing

- [x] 1.1 Red: only the models without valid types are asked, and none when all are known
- [x] 1.2 Red: `--model` limits the reading to these models
- [x] 1.3 Red: nothing is asked when the source is BigQuery
- [x] 1.4 Red: a dry run leaves the project as it is, `models/` included, and still uses the types

## 2. Never silent, never blocking

- [x] 2.1 Red: no answer, no adapter, a model that isn't built: the command goes on, with the same exit code
- [x] 2.2 Red: the reading stops after the timeout, and leaves no temporary model behind
- [x] 2.3 Red: the screen and the report give the number of models without types, the reason, and what to do

## 3. The commands

- [x] 3.1 Red: `migrate`, `coexist`, `diff` and `analyze` read the types, and `--no-types` keeps them offline
- [x] 3.2 Red: with `--no-types`, an existing file is still used

## 4. Proof

- [x] 4.1 A project on Postgres, converted for ClickHouse and DuckDB: the same SQL with `types` then `migrate`, and with `migrate` alone
- [x] 4.2 The same with Postgres stopped: converted, more by hand, and said
- [x] 4.3 The rates of the README don't move: `python conformance/pairs.py` isn't concerned, `tests/test_pairs.py` stays green

## 5. Documentation

- [x] 5.1 README: one command instead of two, `--no-types`, what is asked to the database
- [x] 5.2 `docs/architecture.md`: which commands need a connection
- [x] 5.3 `docs/verification.md`, then `openspec validate --all --strict`
