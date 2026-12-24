Each task is red, green, then the whole suite. The order is the one that gives the most: 1 and 2 alone
bring Trino from 92.9 % above 95 %.

## 1. False alarms

- [x] 1.1 Find why `cast(null as {{ dbt.type_string() }})` is still reported. Red: nothing by hand on any target
  (ClickHouse refuses it as it is: rewritten with `Nullable`)
- [x] 1.3 A column cast to `dbt.type_float()` is reported when its size changes (4 bytes or 8)
- [ ] 1.2 `date(a)` to Snowflake: a case with a DATE, one with a TIMESTAMP, one without a type

## 2. QUALIFY

- [ ] 2.1 Cases: `row_number`, `rank`, ties, a NULL key, then `select *` that must stay manual
- [ ] 2.2 The subquery, executed on Postgres and Trino

## 3. A real project

- [ ] 3.1 Add to `examples/fuel` the shapes found, without the names or the data
- [ ] 3.2 Count by expression, per target: the same way as the cases
- [ ] 3.3 Red: `test_at_least_95_percent_on_a_real_project[target]`. Trino and BigQuery must fail
- [ ] 3.4 The rate in the README, checked by a test, and next to it what isn't an expression
- [ ] 3.5 `analyze` gives both rates, so that 65.6 % isn't read as the 95 % of the cases

## 4. Towards BigQuery

- [ ] 4.1 Ask, then execute the five directions towards BigQuery
- [ ] 4.2 Report there what was never executed
- [ ] 4.3 95 % there too, on the cases and on the project

## 5. The promise

- [ ] 5.1 README: the promise, the directions it covers, and what it doesn't (Snowflake is an emulator)
- [ ] 5.2 Red: a listed direction under 95 % fails the suite
