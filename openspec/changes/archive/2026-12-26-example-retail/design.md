## Context

`conformance/cases.yml` proves one function at a time, on 12 rows. What several of them give together, in a project with seeds,
contracts and configurations, was only seen on `examples/fuel`.

## Decisions

### An invented project, not a public one
No public project was found that uses many functions of BigQuery and brings its data. Generated seeds have a fixed random seed:
the tables are the same each time.

### It isn't simplified for the tool
The share by hand is a result, not a defect. A shape that is known to stay by hand is only moved to a final table, so that the
models after it can still be built and compared.

### By hand, or a defect
The report of the conversion says which models have a line left by hand. A table that isn't built because of one of them, or of a
model it reads, is counted apart. Anything else that fails or differs is a defect of the tool.

### The seeds
Step 3 of the arbitration: a seed is created with the author's word, not with a cast, so no dbt macro applies. The types are those
already probed, by abstract type per dialect, never by pair. Confidence: the seeds were loaded on the five engines, run-verified,
and emulator-verified for Snowflake.

## Risks / Trade-offs

- [It fails today] → the defects are listed in the proposal. The campaign isn't in the CI, as the one of `fuel`.
