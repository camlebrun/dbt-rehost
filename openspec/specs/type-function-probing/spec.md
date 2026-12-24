# type-function-probing Specification

## Purpose
How the types and functions of each adapter are established by compiling, never by hand.
## Requirements
### Requirement: Type and function mappings are always resolved by compiling, never hand-typed
The system SHALL resolve every abstract type/function literal for a given dialect by running `dbt compile` on a throwaway probe model and reading the rendered output — never by a hand-authored lookup table.

#### Scenario: New dialect requires no code change to type mapping logic
- **WHEN** a dialect not previously probed is requested
- **THEN** the system probes it via compilation and caches the result, without requiring a new hand-written mapping entry in source code

### Requirement: Mappings are indexed by abstract type per dialect, never by dialect pair
The system's cached type/function map SHALL be structured as one entry per abstract type containing one value per dialect (e.g. `{"int64": {"bigquery": ..., "snowflake": ...}}`), and SHALL NOT contain any table indexed by a `(source, target)` pair.

#### Scenario: Adding a new dialect does not require new pair entries
- **WHEN** a new dialect is probed
- **THEN** it adds one new value under each existing abstract type entry, not a new set of pairwise entries against every other dialect

### Requirement: Probing never requires a live warehouse connection
The system SHALL invoke `dbt compile` with `--no-populate-cache` unconditionally, for every dialect, so that probing a network-backed adapter (Trino, Snowflake, ...) succeeds without a reachable server or live credentials.

#### Scenario: Probing Trino with no reachable cluster
- **WHEN** `probe --dialect trino` is run with a syntactically valid but unreachable Trino profile
- **THEN** the probe compiles successfully and returns rendered type/function literals, with no connection attempt

### Requirement: Cache key includes connector, not just dialect and adapter version
The system's probe cache SHALL be keyed by at least `(dialect, adapter_package_version, connector)` where `connector` applies (currently: Trino), so that two profiles sharing a dialect and adapter version but differing connectors never share a cache entry.

#### Scenario: Same adapter version, different connector
- **WHEN** two Trino profiles have the same `dbt-trino` package version but different connectors (Iceberg vs. Hive)
- **THEN** probing one does not return the other's cached result

### Requirement: Cache is invalidated on adapter version change
The system SHALL re-probe and update the cache automatically when the installed adapter package version for a dialect changes, rather than silently serving a stale cached mapping.

#### Scenario: Adapter upgraded since last probe
- **WHEN** the installed adapter version for a cached dialect no longer matches the version recorded in the cache
- **THEN** the system re-probes that dialect and updates the cache before returning a result

### Requirement: Probe results carry a confidence tier reflecting compile-only vs. real-execution verification
The system SHALL distinguish, per probed type/function/dialect, whether correctness was confirmed only by `dbt compile` (`compile-verified`) or by real execution such as `dbt show`/`dbt run` (`run-verified`), and SHALL surface this distinction rather than treating all cached entries as equally trustworthy.

#### Scenario: Precision-sensitive type only compile-checked
- **WHEN** a numeric/float type mapping has only been confirmed to compile, not measured for precision loss via real execution
- **THEN** its confidence tier is `compile-verified`, not `run-verified`

#### Scenario: Execution evidence does not outlive what it verified
- **WHEN** a `run-verified` mapping is re-probed and the adapter version or the rendered output has changed
- **THEN** its confidence tier goes back to `compile-verified`

### Requirement: The verified dialect core includes ClickHouse
The system SHALL ship probed mappings for BigQuery, Snowflake, Trino (Iceberg), DuckDB, Postgres and ClickHouse, indexed by abstract type per dialect, never by pair.

#### Scenario: Probing ClickHouse with no reachable server
- **WHEN** types are probed for a ClickHouse profile whose server is unreachable
- **THEN** the probe compiles successfully and every mapping is `compile-verified`

### Requirement: Probes don't depend on the models of the project
The system SHALL compile its probes in a temporary dbt project that has the name, the variables and the macros of the user's project, and none of its models, sources, seeds, snapshots or tests. It SHALL NOT write in the user's project to do so. Mappings stay indexed by abstract type per dialect, never by pair, and stay `compile-verified`.

#### Scenario: A macro that refuses the target
- **WHEN** a model calls a macro that raises a compiler error on Postgres, and the project is migrated to Postgres
- **THEN** the probes compile, and the other files are rewritten as usual

#### Scenario: A source that dbt refuses on the target
- **WHEN** the `database` of a source is undefined on ClickHouse
- **THEN** the probes compile

#### Scenario: A macro of dbt replaced by the project
- **WHEN** the project defines `postgres__type_string`, which reads a variable of `dbt_project.yml`
- **THEN** the probe gives the type written by that macro

#### Scenario: A macro of dbt replaced by a package
- **WHEN** `dbt_project.yml` has a `dispatch` for `dbt` that names a package
- **THEN** the probe uses the packages of the project, and gives the type written by the package

#### Scenario: Nothing is left behind
- **WHEN** a probe ends, with or without an error
- **THEN** no file was added to or changed in the user's project

