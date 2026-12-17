#!/bin/sh
# Runs the API tests inside the API image's "test" target (the API image
# plus requirements-dev.lock; it has pg_dump/pg_restore).
set -eu
exec python -m pytest -q -p no:cacheprovider tests "$@"
