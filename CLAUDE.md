# CLAUDE.md

A self-hosted finance tracker for one household: statement imports, categories with
suggestions and rules, budgets, net worth, transfers, a money schedule, vesting and a
retirement forecast. Runs on a Raspberry Pi; the repo is public. Read `docs/architecture.md`
before changing how parts fit together and `docs/threat-model.md` before touching sign-in,
roles, files, AI or linked accounts.

## Layout

- `api/`: Python, FastAPI. `main.py` (app and scheduler), `routers/` (one file per area),
  `models/`, `security/` (sessions, roles: `security/deps.py`), `ai/` (providers, pricing,
  suggestions), `category_rules.py`, `migrations/NNNN_name.sql`, `tests/`.
- `web/`: Vue 3 + Vuetify, built with Vite, served by nginx at `/finances/` with a strict CSP.
  `src/pages/`, `src/components/`, `src/composables/`, `src/api/requests.js`.
- `api/report_job.py`, `chart_renderer.py`: the monthly email report (headless Chromium).
- `deploy/`: Kubernetes manifests (kustomize).

## Rules that are easy to break

- **Every route declares one policy**: `PUBLIC`, `VIEWER`, `MEMBER` or `ADMIN`.
  `tests/test_access_matrix.py` checks every route for each role: add new routes to it.
  Viewers only read; members record and edit; admins also manage users, AI, backups.
- **Money is `NUMERIC(10,2)`** in the database. Keep sums and comparisons in SQL or `Decimal`;
  convert to float only when building a JSON response.
- **Imports are de-duplicated** on `(card_family, date, amount, vendor, line_id)`: the same
  statement imported twice must add nothing. Keep that true for any new import path.
- **Nothing is categorized without a person**, except by a rule the household made. Rules
  only fill an empty category. Suggestions wait for a click.
- **Migrations must let the previous release run.** A failed update goes back one version on
  the new database (`.github/older-version.sh`): add columns and tables, never rename or drop
  one the last release uses. Each migration runs in its own transaction.
- **No third-party scripts, fonts or calls from the browser** (CSP). The reports pod may
  reach only Postgres and SMTP.
- **The app is used on phones too.** Check that a page still works at 360px wide
  (`composables/useBreakpoints.js`).
- **Server checks must accept everything the app itself produces.** Errors say which field
  failed.
- No new dependencies unless the task needs one; Python dependencies are hash-locked
  (`requirements*.lock`), so say why in the PR.

## Checks (the same as CI)

- `api/`: the tests need Postgres in `TEST_DATABASE_URL` and **skip entirely without it**, so
  a green run without one has tested nothing. Say so in the PR; CI runs them on Postgres 17.
  Locally: `TEST_DATABASE_URL=postgresql://... python -m pytest -q tests`.
- `web/`: `npm ci`, `npm run build`. There are no frontend tests: say what you checked by
  hand and what you could not (how it looks on a phone). A PR that changes `web/`
  gets before/after screenshots of the demo in a comment (`.github/screenshots/`); a new view
  needs adding to `pages.json` there.

## Style

- Comments say why, in plain sentences. Small, focused changes: don't reformat or rename code
  the task doesn't touch.
- Never put real names, amounts, vendors or account details in code, tests or fixtures: use
  the demo household's made-up data (`demo.py`).
- PR descriptions: what changed, why, how it was tested, and anything you guessed.
