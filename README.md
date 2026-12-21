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
  suggests one, and overnight a stronger model re-checks it. Every accept or
  correction is kept as a label.
- **Rules for the vendors you always categorize the same way.** "Starts with
  corner cafe → coffee", optionally only for an amount range or one card,
  categorizes matching transactions as they arrive. The app suggests rules
  from your own history (a vendor given the same category at least three
  times), shows what each would match before you save it, and flags a rule
  people keep correcting. Nothing else is categorized without a person.
- **The views a household uses**: spending by month and category against
  budget, 50/30/20, spending relative to income, net worth by account and its
  forecast, a 45-day money schedule, stock vesting, an annual balance sheet,
  and a coast-FIRE retirement calculator.
- **Several people, three roles**: viewers read, members record and edit,
  admins also manage users, AI settings, linked accounts and backups.

| | |
|---|---|
| ![Spending](docs/images/spending.png) | ![Net worth](docs/images/net-worth.png) |
| ![Budget](docs/images/budget.png) | ![AI settings](docs/images/ai-settings.png) |

## Try it

A demo on generated data (a two-person household, two years of history),
nothing to set up:

```bash
docker compose -f compose.demo.yaml up
# http://localhost:8080/finances/   (the sign-in page lists the demo accounts)
```

The whole app, with its own Postgres:

```bash
cp .env.example .env            # two database passwords, FIN_MASTER_KEYS
docker compose up -d            # add --build to run this checkout instead of a release
docker compose exec api python cli.py create-user --username you --role admin
# http://localhost:8080/finances/
```

Then add the others under Settings > Users, and (optionally) an AI provider
under Settings > AI.

### Update

Each [release](https://github.com/shane-lockhoof07/personal-finances/releases) comes as three
images for PCs and ARM boards: `finances-api`, `finances-web` and `finances-reports`, always
used at the same version.

Settings > Updates (admins) shows the version that runs. With an
[app-updater](https://github.com/shane-lockhoof07/updater) set up (Kubernetes), it also shows
whether there is a newer one, with a button to install it: it dumps the database first and puts
the old version back if the new one isn't healthy. The button needs `FINANCES_UPDATER_URL` and
`FINANCES_UPDATER_TOKEN` (Secret `finances-updater`).

By hand, save a backup first (Settings > Backup & Restore), then:

- Docker Compose: `git pull`, set `FINANCES_VERSION` in `.env`, `docker compose up -d`.
- Kubernetes: see [deploy/README.md](deploy/README.md#update).

The version before also runs on a database the new one has changed, so you can go back one
release.

### Linked cards (optional)

To have posted card transactions arrive daily instead of uploading
statements:

1. Sign up at the [SimpleFIN Bridge](https://beta-bridge.simplefin.org)
   (about $15 a year), connect your banks there, and create a setup token.
2. Paste the token in Settings > Linked accounts. It can be claimed only
   once; the app stores the resulting access URL encrypted with
   `FIN_MASTER_KEYS`.
3. For each account, choose the card it is in this app and a start date
   (suggested: the day after that card's latest statement), check the
   preview, and turn on Import. Cards a statement cannot tell apart (two Amex,
   two Capital One, two Citi) share one start date.
4. Press Sync now, or wait for the daily fetch (05:20 by default; set the
   time and the time zone under Settings > Linked accounts > Schedule). New
   rows wait to be categorized like uploaded ones.

From a card's start date on, statement uploads skip that card's rows, and
Settings > Linked accounts lists any likely duplicates. See
[Linked accounts](docs/architecture.md#linked-accounts-simplefin) for how.

### Phone notifications (optional)

Members and admins can get a daily notification through
[ntfy](https://ntfy.sh) when new transactions are waiting to be categorized:

1. Install the ntfy app on your phone.
2. In Settings > Account > Phone notifications, choose the hour and press
   Turn on. Subscribe to the topic it shows (once) in the ntfy app, then press
   Send a test.

At that hour each day (in the app's time zone), you get "3 new transactions
to categorize", with how many wait in all, if any arrived since your last
notification, and nothing otherwise. Notifications carry counts only, never
vendors or amounts. The topic is the secret: it is random, stored encrypted
with `FIN_MASTER_KEYS`, and a new one can be made at any time. `NTFY_URL`
points at a self-hosted ntfy server (default ntfy.sh), and `FINANCES_LINK`
(the app's address as your phone reaches it) makes a tapped notification
open Categorize. From the command line: `python cli.py ntfy-topic --username
you`, `ntfy-test` and `ntfy-off`.

## How it is built

| Part | Stack |
|---|---|
| [`api`](api) | Python, FastAPI, Postgres (psycopg2), pandas for statement parsing; sign-in, roles, AI settings, SimpleFIN, backups, the scheduler |
| [`web`](web) | Vue 3, Vuetify, ECharts, served by unprivileged nginx |
| [`deploy`](deploy) | Kustomize for k3s (Postgres StatefulSet, NetworkPolicies, Pod Security `restricted`), Docker Compose |

- [docs/architecture.md](docs/architecture.md): components, data, sign-in and
  roles, suggestions, linked accounts, backups, deployment.
- [docs/threat-model.md](docs/threat-model.md): what it defends against and
  how; [SECURITY.md](SECURITY.md) for reporting.
- [deploy/README.md](deploy/README.md): Kubernetes, secrets, backups, restore,
  key rotation.

### Security in brief

argon2id passwords and server-side sessions in an HttpOnly cookie scoped to
the app; every route declares a role policy, checked by a test generated from
the route table; a CSRF header on every change; login rate limits; an
append-only audit log. Restore takes only `pg_dump` custom-format files, from
an admin who re-enters their password, after a safety dump. AI keys and
SimpleFIN access URLs are encrypted with AES-GCM and never sent back to the
browser; provider and SimpleFIN URLs are checked against SSRF; monthly AI
spend limits and a daily SimpleFIN request budget. Non-root, read-only containers,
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
