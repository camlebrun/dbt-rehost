## 1. The measure

- [ ] 1.1 `project.py --retail --source X`: takes the native project, checks it on its source, then converts it
- [ ] 1.2 The columns a source can't write alike are declared with their reason, and checked

## 2. The projects, each proven on its source then measured to the 4 others

- [ ] 2.1 Postgres
- [ ] 2.2 DuckDB
- [ ] 2.3 Trino
- [ ] 2.4 ClickHouse
- [ ] 2.5 Snowflake (emulator)
- [ ] 2.6 From BigQuery to the 5 others, run again with the same command
- [ ] 2.7 To BigQuery from the 5 others: ask before each run

## 3. Results

- [ ] 3.1 The table of the 30 directions in `docs/verification.md`, and in the README what is under 95 %
- [ ] 3.2 `openspec validate --all --strict`, `verify`
