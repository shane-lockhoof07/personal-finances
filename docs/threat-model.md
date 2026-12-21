# Threat model

## What's worth protecting

| Asset | Why it matters |
|---|---|
| The ledger | Every card transaction, income, rent, balances by account, a retirement plan: a detailed picture of a household's money. |
| Statement files | Raw exports from the card issuers. |
| Backups | A dump holds everything above, plus the users table. |
| AI keys saved in the app | They cost money. |
| SimpleFIN Access URLs | Read access to every linked account's transactions and balances, until revoked on the SimpleFIN Bridge. |
| AI spend | A stolen session or a loop could run up a bill. |
| The network the app runs on | The API makes outbound calls; it must not become a way into the LAN. |

## Who we defend against

1. **Someone on the network or, once exposed, the internet**: password
   guessing, session theft, CSRF.
2. **A signed-in person going beyond their role**: a viewer changing data, a
   member reaching users, AI settings or backups.
3. **A hostile upload**: a "statement" that is not a CSV, a "backup" that is
   a script.
4. **A malicious or mistaken setting**: a provider URL pointing at the LAN or
   a metadata service (SSRF).
5. **Leaks through logs, errors, model calls, backups or the repository.**

Out of scope: root on the host; someone holding both the master key and a
copy of the database. Model output is untrusted data: it can only choose
among existing categories, and it never changes a transaction by itself.

## Controls

### Getting in
- argon2id passwords (at least 10 characters); an unknown user costs the same
  time to check as a wrong password.
- Server-side sessions: a random token in an HttpOnly, Secure, SameSite=Lax
  cookie limited to `/finances/`; the database stores only its SHA-256.
  14 days idle, 30 in total; ended by sign-out, a password change (other
  sessions), an admin's reset, disabling or demotion.
- Login limits: 5 failures per username and 20 attempts per address per 15
  minutes. The client address is counted from the trusted proxies
  (`FORWARDED_HOPS`), so a spoofed `X-Forwarded-For` does not help.
- Every state-changing request must send `X-Requested-With`; a cross-site
  page cannot, and the API grants no CORS outside local development.
- No self sign-up; the last active admin cannot be removed, demoted or
  disabled.

### Staying in your role
- Every route declares one policy in its decorator; a route with none fails
  the generated access-matrix test, which also checks every route as a
  signed-out visitor and as each role.
- The backup schedule is admin-only even though other presets are members'.

### Files
- Statements: `.csv`/`.txt` only, at most 10 MB, refused if they contain NUL
  bytes, saved under a name the server chooses (never the uploaded one).
- Restore: only `pg_dump` custom-format files (checked by their magic bytes),
  restored with `pg_restore`. Plain SQL is refused: `psql` would run any
  `\!` meta-command in it as a shell command. The admin must re-enter their
  password; a safety dump is taken first and put back on failure. Disabled in
  the demo.
- Backup file names are checked against a strict pattern and must resolve
  inside the backup folder.

### AI
- Keys are encrypted with AES-256-GCM under `FIN_MASTER_KEYS` (never in the
  database), bound to their row, never returned to the browser or written to
  the audit log; a log filter scrubs key-shaped strings.
- Provider URLs must be HTTPS to public addresses, checked when saved and
  again before each call; private or plain-HTTP hosts need
  `OUTBOUND_ALLOW_HOSTS` and a NetworkPolicy rule.
- What a model sees: vendor text, amount, date, card family and category
  names. No names, accounts, balances or income.
- Monthly spend limits, per person and for the overnight pass, checked
  before every call.

### Linked accounts (SimpleFIN)
- The Access URL carries its own credentials. It is encrypted like AI keys
  (bound to its row), never returned to the browser or written to the audit
  log, and covered by `cli.py reencrypt`; the log filter scrubs credentials in
  URLs and Basic auth headers.
- Both the claim URL inside a setup token and the Access URL it yields go
  through netguard: https to public addresses only, checked before every
  request, so a crafted token cannot point the API inside the network.
- Admin only, refused in the demo. A token is claimed only when the master
  key is set, so a one-time token is not spent on a connection that cannot
  be stored. Adding, removing and account changes are audited.
- Requests are counted per connection and stop at 20 a day, below
  SimpleFIN's expected 24, past which it may disable the Access URL.
- Nothing is imported until an admin maps the account to a card, chooses a
  first date and confirms the amount sign against a preview.

### Phone notifications (ntfy)
- An ntfy topic has no password: whoever knows its name can read it. Each
  person's is random (about 124 bits), shown once, encrypted like AI keys
  (bound to the user), covered by `cli.py reencrypt`, and scrubbed from logs;
  send errors never carry the URL.
- A notification says only how many transactions wait, never vendors,
  amounts or categories, so a leaked topic or ntfy.sh itself learns little.
- Members and admins only, for themselves; refused in the demo. Turning
  them on or off is audited. `NTFY_URL` is set by the deployment, not typed
  in the app, so it is not a server-side request path for users.

### Errors, logs, audit
- Errors carry a generic message; details go to the API log. Validation
  errors name the field, not the submitted value.
- An append-only audit log: sign-ins (and failures), user changes, AI
  settings, backups, restores, uploads.

### Containers and network
- Non-root, read-only root filesystem, no capabilities, seccomp
  RuntimeDefault, Pod Security `restricted` enforced; images pinned by digest;
  Python dependencies installed from a hash-locked file.
- NetworkPolicies: deny all, then `web -> api -> postgres`, the API's HTTPS
  to public addresses, the report job's Postgres and SMTP. Nothing is a
  NodePort.
- The API connects as a role that owns only its database; the superuser
  password is used only by `initdb`.

### The repository
- Fresh history; gitleaks and a provider-key grep run in CI over every commit.
- The demo is generated; no real statement, name or amount is in the repo.

## Known gaps

- DNS rebinding between the SSRF check and the connection is not closed
  (the check repeats at call time; pinning the address would close it).
- The login limits are in memory: restarting the API resets them.
- Backups on disk are not encrypted; put them on storage you trust, and
  encrypt anything you copy off the machine.
- The monthly report email is only as private as the mailbox it goes to.
- Removing a connection here does not revoke its Access URL; that is done
  on the SimpleFIN Bridge (the page says so when removing).
