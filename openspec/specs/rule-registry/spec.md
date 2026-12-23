# rule-registry Specification

## Purpose
TBD - created by archiving change rule-registry. Update Purpose after archive.
## Requirements
### Requirement: Rules and strategies are publicly registrable without forking the package
The system SHALL expose a public Python API allowing a consuming project to register a custom detection rule or rewrite strategy, such that adding a new pattern does not require modifying this package's own source.

#### Scenario: Custom rule registered from outside the package
- **WHEN** a user's own Python code calls the public registration API with a new detection rule
- **THEN** subsequent `analyze`/`migrate`/`coexist` runs include findings/fixes from that rule alongside the built-in ones

### Requirement: Registered rules follow the same confidence-tier contract as built-in rules
Any externally-registered rule's findings SHALL carry an explicit `confidence` value from the same enumeration used by built-in rules (`run-verified` / `compile-verified` / `sqlglot-unverified`); the registry SHALL reject a rule that does not supply one.

#### Scenario: Rule missing a confidence tier is rejected at registration
- **WHEN** a custom rule is registered without specifying how its findings' confidence should be determined
- **THEN** registration fails with a clear error, rather than silently defaulting to an unverified guess

### Requirement: Registered rules can be introspected
The system SHALL provide a `rules list` command that shows every currently registered rule (built-in and externally registered), including its support level and confidence-tier behavior.

#### Scenario: Listing shows both built-in and custom rules
- **WHEN** a user has registered one custom rule and runs `dbt-portable rules list`
- **THEN** the output includes all built-in rules plus the custom one, distinguishable from each other

### Requirement: Custom macro distribution is out of scope for this package
The system SHALL NOT generate dbt macro files intended to be copied into a user's `macros/` directory. If custom macros are ever required, they SHALL be distributed as a separate, versioned dbt package installed via `packages.yml`/`dbt deps`.

#### Scenario: No macro-file generation command exists
- **WHEN** a user inspects the CLI's command list
- **THEN** there is no command that writes generated `.sql` macro files into their project's `macros/` directory

