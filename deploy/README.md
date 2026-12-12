# Deploying

## Kubernetes (k3s)

The base in `k8s/base` is complete except for your hostname, storage and
secrets. Keep those in an overlay outside this repository:

```yaml
# my-overlay/kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../path/to/personal-finances/deploy/k8s/base
patches:
  - target: { kind: Ingress, name: finances }
    patch: |-
      - { op: replace, path: /spec/rules/0/host, value: pi.example.lan }
  - target: { kind: Deployment, name: api }
    patch: |-
      - { op: replace, path: /spec/template/spec/containers/0/env/4/value, value: Europe/Berlin }  # TIMEZONE
```

1. Create the Secrets: copy `k8s/secrets.example.yaml`, fill it in, apply it.
   (Encrypt it if you keep it in git, e.g. with sops.)
2. Build, push and apply, on the node, with a local registry at
   `localhost:32000`:
   ```bash
   deploy/k8s-update.sh --overlay ../my-overlay
   ```
3. Create the first admin:
   ```bash
   kubectl exec -it -n finances-app deploy/api -- python cli.py create-user --username you --role admin
   ```

Later deploys: the same `k8s-update.sh` command; `--only api` to rebuild one
part, `--skip-build` to apply manifests only.

### Storage

- `finances-files` (1 Gi): `imports/` (statements) and `backups/` (dumps).
  Bind it to a path on mirrored disks in your overlay; the API writes as uid
  65532.
- The Postgres StatefulSet's `data` volume (2 Gi) on the default class.

### Time zone

`TIMEZONE` on the API places the backup hour, the overnight AI window and
the daily SimpleFIN fetch (at `SIMPLEFIN_SYNC_HOUR`:20, default 5);
`timeZone` on the `monthly-report` CronJob places the report. Both default to
UTC. An admin can override the API's time zone and the fetch time in the app
(Settings > Linked accounts > Schedule); these variables are then only the
defaults. The report's `timeZone` stays in the overlay.

### A local model

To use an OpenAI-compatible server on your LAN (Ollama), add its host to
`OUTBOUND_ALLOW_HOSTS` and an egress rule to the `api` NetworkPolicy for its
address and port.

## Backups

Settings > Backup & Restore schedules dumps into `backups/` and keeps the
newest N. Independently of the app, the `db-backup` CronJob dumps nightly
into `_db/` (03:40 UTC unless an overlay sets `timeZone`) and keeps 14, so
there is a backup even when the API is down or the in-app schedule is off.
A dump is `pg_dump -Fc`; restore it in the app (Settings > Backup &
Restore > Restore), or by hand:

```bash
kubectl exec -i -n finances-app postgres-0 -- \
  pg_restore -U finances -d finances --clean --if-exists --no-owner --no-privileges < finances.dump
kubectl rollout restart deployment/api -n finances-app   # runs any newer migrations
```

Restore a dump older than the running version in the app. `--clean` drops
only what the dump contains, so tables a newer migration added (such as the
SimpleFIN ones) would stay behind, and the API would fail re-running that
migration. The app empties the schema first.

Restoring a dump from before SimpleFIN was set up removes the linked
connection with everything else; a new setup token from the SimpleFIN Bridge
links it again.

## Accounts

```bash
kubectl exec -it -n finances-app deploy/api -- python cli.py list-users
kubectl exec -it -n finances-app deploy/api -- python cli.py set-password --username someone
```

`set-password` asks twice without echo and ends that person's sessions.

## Rotating the master key

1. Make a new key: `python cli.py new-master-key`.
2. Set `master-keys` to `1:<old>,2:<new>` and restart the API.
3. `kubectl exec -n finances-app deploy/api -- python cli.py reencrypt`
4. Set `master-keys` to `2:<new>` and restart.

## Docker Compose

`compose.yaml` runs Postgres, the API and the web app on port 8080;
`compose.demo.yaml` runs the demo. See the top of each file.
