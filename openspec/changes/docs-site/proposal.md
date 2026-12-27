## Why

The documentation is a long README and files under `docs/`: it can't be searched or browsed.

## What Changes

- A Starlight site in `website/`, at `dbt-rehost.camillelebrun.fr`.
- Its pages are written at build time from `README.md` and `docs/`, which stay the only source.
- Hosted as static files by Cloudflare, built from `main`.

## Capabilities

### New Capabilities
<!-- none -->

### Modified Capabilities
- `docs`: a documentation site

## Impact

`website/` only. The Python package doesn't change.
