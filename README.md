# Personal Finances

A self-hosted finance tracker for a household: import card statements,
categorize every transaction (with suggestions from your own history and,
optionally, a model), and see spending against budget, income, rent, net
worth by account, transfers, a cash-flow schedule, stock vesting and a
retirement forecast. A monthly report can arrive by email.

Built to run on a Raspberry Pi 5 under k3s, for a household that shares one
ledger.

![Categorize](docs/images/categorize.png)

- **Statements in, categories out.** Upload a CSV from Discover, Amex, Capital
  One, Citi, Wells Fargo or Bilt (the card is detected from the file), or drop
  files in the imports folder. Rows are de-duplicated, so overlapping exports
  are safe. Optionally, link cards through
  [SimpleFIN](https://www.simplefin.org) (about $15 a year) and posted
  transactions arrive daily on their own.
- **Suggestions you accept with one click.** The category a vendor had last
  time, free and usually right. For vendors history does not know, a fast
  model (Anthropic, or a local model through an OpenAI-compatible API)
  suggests one, and overnight a stronger model re-checks it. Nothing is
  categorized without a person; every accept or correction is kept as a label.
- **The views a household uses**: spending by month and category against
  budget, 50/30/20, spending relative to income, net worth by account and its
  forecast, a 45-day money schedule, stock vesting, an annual balance sheet,
  and a coast-FIRE retirement calculator.
- **Several people, three roles**: viewers read, members record and edit,
  admins also manage users, AI settings and backups.

| | |
|---|---|
| ![Spending](docs/images/spending.png) | ![Net worth](docs/images/net-worth.png) |
| ![Budget](docs/images/budget.png) | ![AI settings](docs/images/ai-settings.png) |

## Try it

A demo on generated data (a two-person household, two years of history),
nothing to set up:

```bash
docker compose -f compose.demo.yaml up --build
# http://localhost:8080/finances/   (the sign-in page lists the demo accounts)
```

The whole app, with its own Postgres:

```bash
cp .env.example .env            # two database passwords, FIN_MASTER_KEYS
docker compose up --build
docker compose exec api python cli.py create-user --username you --role admin
# http://localhost:8080/finances/
```

Then add the others under Settings > Users, and (optionally) an AI provider
under Settings > AI.

## How it is built

| Part | Stack |
|---|---|
| [`api`](api) | Python, FastAPI, Postgres (psycopg2), pandas for statement parsing; sign-in, roles, AI settings, backups, the scheduler |
| [`web`](web) | Vue 3, Vuetify, ECharts, served by unprivileged nginx |
| [`deploy`](deploy) | Kustomize for k3s (Postgres StatefulSet, NetworkPolicies, Pod Security `restricted`), Docker Compose |

- [docs/architecture.md](docs/architecture.md): components, data, sign-in and
  roles, suggestions, backups, deployment.
- [docs/threat-model.md](docs/threat-model.md): what it defends against and
  how; [SECURITY.md](SECURITY.md) for reporting.
- [deploy/README.md](deploy/README.md): Kubernetes, secrets, backups, restore,
  key rotation.

### Security in brief

argon2id passwords and server-side sessions in an HttpOnly cookie scoped to
the app; every route declares a role policy, checked by a test generated from
the route table; a CSRF header on every change; login rate limits; an
append-only audit log. Restore takes only `pg_dump` custom-format files, from
an admin who re-enters their password, after a safety dump. AI keys are
encrypted with AES-GCM and never sent back to the browser; provider URLs are
checked against SSRF; monthly AI spend limits. Non-root, read-only containers,
digest-pinned images, hash-locked Python dependencies, and NetworkPolicies
that let the API reach only its database and HTTPS.

## Development

```bash
# API tests need a throwaway Postgres
docker run -d --name fin-test-pg -e POSTGRES_PASSWORD=test -e POSTGRES_USER=dev \
  -e POSTGRES_DB=finances -p 55433:5432 postgres:17-alpine
cd api && pip install -r requirements-dev.lock
TEST_DATABASE_URL=postgresql://dev:test@localhost:55433/finances pytest -q

# The app with hot reload, on demo data
cd api && DATABASE_URL=postgresql://dev:test@localhost:55433/finances DEMO=true \
  DEMO_PASSWORD=try-the-demo COOKIE_SECURE=false uvicorn main:app --port 8000
cd web && npm ci && npm run dev    # http://localhost:5173/finances/
```

## License

[MIT](LICENSE)
