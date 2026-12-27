## Context

`pip install git+...` with its dependencies was never run. The history holds values of a private project.
`governance-ci` 1.7 (branch protection) is refused on a private repository with the current plan.

## Goals / Non-Goals

**Goals:** a stranger can install, convert the example and know what isn't covered.
**Non-Goals:** PyPI; a real Snowflake account; lifting the undetected cases.

## Decisions

- **Publish a new repository with a filtered history**, and keep the current one private: decided on 2026-12-26. Nothing
  is destroyed. It needs a go-ahead of its own.
- **Branch protection is turned on once the repository is public**, which closes `governance-ci`.

## Risks / Trade-offs

- [Something private is still published] → scan the filtered history before the first push.
