# How dbt-portable works

The [C4 model](https://c4model.com), from the outside in: who uses the tool, what it is made of, what is in
the main part, then what happens during a `migrate`.

How a rewrite is chosen is in [arbitration.md](arbitration.md), and what was tested in
[verification.md](verification.md).

## 1. Context

```mermaid
flowchart TB
    user(["<b>Data engineer</b><br/>moves a dbt project to another warehouse"])
    tool["<b>dbt-portable</b><br/>finds the SQL and YAML that only work on one warehouse,<br/>rewrites what is proven, reports the rest"]
    project[("<b>dbt project</b><br/>models, macros, tests, snapshots, seeds,<br/>profiles.yml")]
    dbt["<b>dbt Core v1 and its adapters</b><br/>renders macros, compiles SQL"]
    source[("<b>Source warehouse</b>")]
    target[("<b>Target warehouse</b>")]
    parity["<b>Parity check</b><br/>another project: is the data the same?"]

    user -->|"analyze, migrate"| tool
    tool -->|"reads, and writes with --yes"| project
    tool -->|"dbt compile"| dbt
    user -->|"dbt build, after the migration"| target
    parity -->|"compares"| source
    parity -->|"compares"| target
    tool -->|"types: only the types of the columns"| source
```

`analyze`, `migrate`, `coexist` and `diff` connect to the source when the types of some models are missing, unless it is
BigQuery or `--no-types` is given. They go on without an answer. `types` needs the connection. None of them reads a row. The tool never runs a model and never compares data.

## 2. Containers

```mermaid
flowchart TB
    user(["<b>Data engineer</b>"])

    subgraph installed["dbt-portable, the installed package"]
        cli["<b>Command line</b><br/>Python, dbt_portable/cli.py"]
        engine["<b>Engine</b><br/>Python and sqlglot<br/>finds, decides, rewrites"]
        proofs[("<b>Proofs</b><br/>evidence.json, equivalents.json, executed.json<br/>what was executed, and where")]
        maps[("<b>Maps</b><br/>type_map.json, function_map.json<br/>what each adapter renders")]
    end

    subgraph dev["Development only"]
        conformance["<b>Conformance</b><br/>conformance/*.py<br/>runs the cases on each engine"]
        engines[("<b>Engines</b><br/>DuckDB, Postgres, Trino, ClickHouse,<br/>a Snowflake emulator, BigQuery")]
    end

    dbt["<b>dbt Core v1</b>"]
    project[("<b>dbt project</b>")]
    report["<b>Report</b><br/>Markdown and JSON"]
    types[("<b>types.json</b><br/>in the dbt project, written by types,<br/>and by migrate and coexist with --yes")]

    user --> cli
    cli --> engine
    cli --> report
    engine --> proofs
    engine --> maps
    engine -->|"reads, rewrites"| project
    engine -->|"dbt compile, as a subprocess"| dbt
    conformance -->|"same SQL on both sides"| engines
    conformance -->|"writes, never by hand"| proofs
    engine -->|"writes what is missing, then reads"| types
```

The proofs are the heart of the tool. They are measured before a release and shipped in the package, so a
migration needs none of the engines.

## 3. Components of the engine

```mermaid
flowchart TB
    cli["cli.py"]

    subgraph engine["Engine"]
        scanner["<b>Scanner</b><br/>scanner.py<br/>which rules on which files"]
        registry["<b>Rules</b><br/>builtin_rules.py, registry.py<br/>built-in ones and yours"]
        yaml["<b>YAML and Jinja rules</b><br/>rules.py, incremental.py, jinja_strings.py,<br/>contract_consistency.py"]
        rewriter["<b>SQL rewriter</b><br/>sql_rewriter.py"]
        mask["<b>Jinja mask</b><br/>jinja_mask.py<br/>hides Jinja from sqlglot"]
        detector["<b>Detector</b><br/>sql_detector.py<br/>does the target read it the same?"]
        chain["<b>Chain</b><br/>chain.py, reading.py<br/>from any source: which case is it?"]
        qualify["<b>QUALIFY</b><br/>qualify.py<br/>a subquery, or the reason why not"]
        dialects["<b>Hand-written rewrites</b><br/>dialects/*.py"]
        evidence["<b>Evidence</b><br/>evidence.py"]
        catalog["<b>Types of the columns</b><br/>catalog.py"]
        warehouse["<b>Types read in the source</b><br/>warehouse_types.py"]
        probes["<b>dbt probes</b><br/>compile_check.py, probe_base.py, converted.py,<br/>type_probe.py, function_probe.py"]
    end

    audit["<b>Report</b><br/>audit.py, report.py"]

    cli --> scanner
    cli --> audit
    scanner --> registry
    registry --> yaml
    registry --> rewriter
    rewriter --> mask
    rewriter --> detector
    rewriter --> chain
    rewriter --> dialects
    rewriter --> qualify
    qualify --> evidence
    rewriter --> evidence
    chain --> evidence
    registry --> catalog
    registry --> warehouse
    cli -->|"before a rewrite, and types"| warehouse
    warehouse --> probes
    rewriter --> probes
    yaml --> probes
```

| To change | Look at |
|---|---|
| A function that returns another value on one target | `dialects/<target>.py`, with a case in `conformance/cases.yml` |
| SQL from another source than BigQuery | `conformance/natural.yml` and `equivalents.yml`, then `chain.py` |
| A YAML setting | `rules.py`, and one entry in `builtin_rules.py` |
| What the report says | `audit.py` |

## 4. During a `migrate`

```mermaid
sequenceDiagram
    actor User
    participant CLI
    participant Scanner
    participant Rewriter as SQL rewriter
    participant Proofs
    participant dbt

    User->>CLI: migrate --target snowflake --dry-run
    CLI->>dbt: the types of the models that have none, unless from BigQuery
    dbt-->>CLI: the types, or why they are unknown
    CLI->>Scanner: files of the project
    Scanner->>Rewriter: all the SQL files
    loop each expression, the innermost first
        Rewriter->>Rewriter: hide the Jinja, read it with sqlglot
        Rewriter->>Proofs: was it executed on the target? same value?
        Proofs-->>Rewriter: the SQL to write, or nothing
    end
    Rewriter->>dbt: compile the translations and the macros, together
    dbt-->>Rewriter: what compiles
    Scanner-->>CLI: new text of each file, and the findings
    CLI->>dbt: parse the converted project on the target
    dbt-->>CLI: read, or its first error
    CLI-->>User: the diff and what is left to do by hand
    Note over CLI,User: with --yes, the files are written
```

For each expression, there are three ways out:

```mermaid
flowchart LR
    e["Expression"] --> same{"Same value on<br/>the target as it is?"}
    same -->|yes| keep["Left as it is"]
    same -->|no| proven{"A rewrite that is<br/>accepted, and types<br/>that are known?"}
    proven -->|yes| write["Rewritten"]
    proven -->|no| report["Reported,<br/>with the reason"]
```

"Accepted" is most often "executed with the same value". Some translations by sqlglot are only compiled: the
report gives them a lower confidence, see [the README](../README.md#reading-the-report).

## Good to know

- For the type of a column: `types.json`, for that very model. Without it, the catalog, for the whole project.
- To compile, the tool makes a temporary dbt project with your macros and none of your models, so a model that refuses
  the target doesn't stop it. To read the types, it works on a copy of your project: nothing is left in `models/`.
- `analyze` doesn't compile the translations: it says `if_it_compiles`.
- `verify` compiles the project's own models. It needs a connection if one of them queries the warehouse.
- `coexist` goes through the same parts, with several targets at once and dbt's macros kept.
