## 1. By construct, the most frequent first

- [ ] 1.1 `::decimal`
- [ ] 1.2 `a / b`
- [ ] 1.3 `->>`, `#>>`: not rewritten, a value can differ (ADR 1). The SQL is suggested by `suggest-the-sql`
- [ ] 1.4 `to_char`, `date_trunc`
- [ ] 1.5 `string_to_array`, `cardinality`, `json_build_object`, `json_agg`, `row_to_json`, `json_array_elements_text`
- [ ] 1.6 The operators warned by `report-silent-operators`: arrays, regular expressions, bits, `#`
- [ ] 1.7 `initcap`, `nullif`, the `count(*) filter` expressions

## 2. Prove

- [ ] 2.1 The converted example builds on DuckDB, and its tables are compared with Postgres
- [ ] 2.2 Run the campaigns and the `verify` skill
