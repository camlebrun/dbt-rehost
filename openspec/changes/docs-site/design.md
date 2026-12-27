## Context

The domain `camillelebrun.fr` is on Cloudflare.

## Decisions

- **Generated pages** (`website/scripts/sync.mjs`), not a second copy of the text. The build fails if a README section it uses is gone.
- **Cloudflare builds from the repository** (Workers static assets): no token in GitHub, no workflow. Root `website`, build `npm run build`, deploy `npx wrangler deploy`. Cost: 0 €/month.
- **English**, as the repository.

## Risks / Trade-offs

- A renamed README section breaks the deployment, not CI → the previous site stays online.
