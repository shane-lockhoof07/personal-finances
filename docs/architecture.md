# Architecture

```
browser ── ingress ── web (nginx, /finances/) ── api (FastAPI, :8000) ── postgres (17)
                                                    │
                                                    ├── AI provider (HTTPS, optional)
                                                    └── /data/imports, /data/backups
reports CronJob (Chromium) ── postgres; SMTP
```

One origin: the web container serves the app at `/finances/` and proxies
`/finances/_api/` to the API with the prefix stripped, so routes are at the
API's root (`/budget`, `/transactions`, `/auth/login`). The session cookie
never leaves the app's path.

## Components

| Component | What it does |
|---|---|
| `api` | Every read and write, sign-in and roles, statement parsing, category suggestions, backups and restore, and a scheduler (backups, the overnight AI pass, session pruning, the SimpleFIN fetch, ntfy notifications). One replica: the scheduler and the login limits assume they are alone. |
| `web` | The Vue app, built at image build time and served by nginx as uid 101 on a read-only root, with a strict CSP (no third-party scripts or fonts). |
| `postgres` | The app's own Postgres 17. The API connects as the `finances` role, which owns its database; the superuser password is used only by `initdb`. |
| `reports` | A CronJob: every Friday it checks whether it is the first Friday of the month and, if so, renders the previous month's charts with headless Chromium and emails the report. The image carries its chart library, so rendering needs no network; the pod may reach only Postgres and SMTP. |

## Data

The schema is versioned (`api/migrations/`), applied at API start under an
advisory lock, each migration in its own transaction.

- **0001** is the schema script from before versioning. It is idempotent and
  upgrades a database from any earlier version of the app, which is what lets
  an old backup be restored and brought forward.
- **0002** adds sign-in: users get roles, an active flag and argon2id
  passwords; sessions and the audit log appear. Old bcrypt hashes are
  emptied: each person sets a new password (`cli.py set-password`).
- **0003** adds AI: providers, the per-task model policy, calls with their
  cost, per-user limits, suggestions and labels.

Money is `NUMERIC(10,2)`. Transactions are de-duplicated on
`(card_family, date, amount, vendor, line_id)`, where `line_id` is a
transaction's position among identical rows in the same export, so the same
statement imported twice adds nothing, and a Venture vs Venture X relabel is
the same row.

## Sign-in and roles

- Accounts are created by an admin (Settings > Users) or with
  `python cli.py create-user`; there is no self sign-up.
- A session is a random token in an HttpOnly, SameSite=Lax cookie (Secure
  outside local development), scoped to `COOKIE_PATH`. The database holds
  only its SHA-256. Sessions end after 14 idle days or 30 in total, on
  sign-out, on a password change (other sessions), and at once when an admin
  disables or demotes the user.
- Every route declares one policy in its decorator: `PUBLIC`, `VIEWER`,
  `MEMBER` or `ADMIN` (`api/security/deps.py`).
  `tests/test_access_matrix.py` walks the route table and checks every route
  for a signed-out visitor and each role.

| Role | May |
|---|---|
| viewer | read everything |
| member | also categorize, write category rules, upload and scan statements, edit budgets, income, rent, transfers, the schedule, net worth, vesting, the balance sheet and presets |
| admin | also users, AI settings, backups and restore, the backup schedule, the email report |

## Statements

`POST /transactions/upload` saves the file under its card's canonical name in
`IMPORTS_DIR` (the newest upload of a card replaces the older one) and parses
just that file. `POST /transactions/scan` parses anything new or changed in
the folder (files are tracked by content hash). Reading never parses. Parsers
are configured in `api/scripts/parser_config.yaml`; the card is detected from
the CSV's header. Rows that do not parse land in "misformatted" for a person
to enter by hand.

## Linked accounts (SimpleFIN)

Optional. An admin creates a setup token on the SimpleFIN Bridge and pastes
it in Settings > Linked accounts. The API claims it once (the token holds a
claim URL; the answer is an Access URL with its own credentials), stores the
Access URL encrypted (`simplefin_connections`) and lists its accounts
(`simplefin_accounts`). One Access URL can cover several bank logins. Each
account is imported only after it is mapped to one of the app's cards, given
a first date (so it does not overlap that card's CSV statements) and its
amount sign is confirmed against a preview (SimpleFIN reports money into the
account as positive, so card purchases are negative and "Flip sign" defaults
to on).

A daily job (05:20 local by default, `SIMPLEFIN_SYNC_HOUR`; an admin can move
it and the app's time zone under Settings > Linked accounts > Schedule, which
reschedules the jobs live; also "Sync now") makes one request per
connection for all its enabled accounts, from the later of each first date and
ten days before that account's last good sync, in pieces of at most 45 days.
An answer is good for an account when it holds the account and no error about
it or its bank login. While a login is broken the account's position stays
where it was, so the first sync after the repair fetches the whole outage (up
to a year back). Banks keep different amounts of history: when the answer does
not reach back to the last good sync, the page names the days that may be
missing. An account last synced by a version without this check is read again
from its first date (up to a year back) once. The sync imports
only posted transactions, dated by when they happened, with the bank's own
text (`memo`) as the vendor where the server passes it on, and de-duplicates
on `transactions.external_id` (`simplefin:<account>:<id>`). SimpleFIN expects
at most 24 requests a day per Access URL and may disable one that keeps going
past that, so every request (previews and refreshes too) is counted and the
app stops at 20. The server's `errlist` (for example a bank login that needs
signing in again on the Bridge) is shown on the page.

Keeping statements and SimpleFIN from counting a purchase twice (the two
never match row for row: the vendor text differs):
- **Cutover, SimpleFIN side.** An account cannot be enabled from a date on or
  before its card family's newest statement row, and the enabled cards of one
  family share one first date (statements skip the family's rows from its
  earliest date, so a card starting later would lose the days between).
  Moving a first date earlier resets the account's sync position, so the next
  sync fetches the days it adds.
- **Cutover, statement side.** An upload or scan skips statement rows dated on
  or after the cutover of a family with an enabled SimpleFIN account, and says
  how many. Per family, because statements cannot tell variants apart (Amex
  Blue and Delta, for one).
- **Re-issued ids.** Some banks re-issue SimpleFIN ids for whole blocks of
  days (Capital One, September 2026). A new id that matches a row of the same
  account by date, amount and vendor, whose old id the server no longer
  returns, re-keys that row instead of adding one; matches are one to one.
- **Duplicate check.** Settings > Linked accounts lists likely pairs (same
  family and amount within 3 days, statement against SimpleFIN; or two
  identical SimpleFIN rows). Deleting a SimpleFIN row records its id so the
  next sync does not bring it back; a pair can be marked "not a duplicate".

## Category rules

A rule (`api/category_rules.py`, table `category_rules`) gives a category to
transactions whose vendor text contains, starts with, or is exactly a
pattern, optionally only within an amount range or on one card family. Both
texts are compared lower-cased with punctuation as spaces; "starts with"
matches whole words. When several rules match, the most specific wins: exact
before prefix before contains, then the longer pattern, then the rule with
more conditions.

Rules only fill in an empty category. They run when transactions arrive
(upload, folder scan, SimpleFIN sync), before suggestions, on the
"Suggest categories" button, and when a rule is created or turned on (its
waiting matches; changing already-categorized ones needs an explicit
choice). `transactions.category_rule_id` records which rule set a category;
when a person changes it, the rule's `times_corrected` goes up and the
category becomes theirs.

Suggested rules are learned on request from categories people set by hand
(rules' own work is left out). For each vendor text without its trailing
store number, the shortest "starts with" pattern of at least two telling
words (articles and card-processor prefixes such as `SQ` don't count) is
proposed when the transactions it matches were given one category at least
3 times, in at least 90% of cases, including the most recent. A pattern an
existing rule already covers, or one a person dismissed
(`category_rule_dismissals`), is not proposed. No model is involved.

## Category suggestions

Three sources, cheapest first (`api/ai/suggestions.py`):

1. **history**: the category the same vendor (or one whose first two words
   match) had most recently. Always on, free.
2. **fast**: when statements arrive, a fast model suggests categories for the
   transactions history could not place, in batches of 40.
3. **strong**: inside the overnight window (local time, `TIMEZONE`), a
   stronger model re-checks the fast model's suggestions.

The model sees, per transaction, the vendor text, amount, date and card
family, plus the list of categories; its answer is constrained to that list
and anything else is dropped. Suggestions never change a transaction. When a
person sets the category of a suggested transaction, the suggestions and the
choice are saved as a label (`accepted` or `corrected`);
`python cli.py export-labels` writes them as JSON lines for evaluation or
fine-tuning.

Providers are Anthropic (through its SDK) or anything OpenAI-compatible
(Ollama, vLLM, LM Studio). Keys are sealed with AES-256-GCM under
`FIN_MASTER_KEYS`, bound to their row, and only the last four characters are
ever shown. Every call is recorded with its estimated cost; on-demand calls
count against the person's monthly limit, the overnight pass against a
household one.

## Backups

- The API takes scheduled dumps (Settings > Backup & Restore: daily or weekly,
  how many to keep) into `BACKUP_DIR`, in `pg_dump`'s custom format.
- Admins can create, download, export and delete dumps in the app.
- **Restore** accepts only custom-format dumps. It needs an admin and their
  current password. A safety dump is taken first, the schema is emptied, the
  dump is restored in one transaction, and the migrations bring it forward;
  if anything fails, the safety dump is put back. An admin who restores a
  dump that does not know them (or knows them without a password) keeps
  their account.

## Deployment

See [deploy/README.md](../deploy/README.md). In short: Kustomize base with a
placeholder hostname; an overlay sets the host, the storage, the time zone
and the Secrets. Every pod runs as non-root on a read-only root filesystem
under Pod Security `restricted`. The namespace denies all traffic except
`web -> api -> postgres`, the API's HTTPS to public addresses, and the report
job's database and SMTP.
