#!/bin/sh
# Runs the API tests inside the API image (it has pg_dump/pg_restore).
set -eu
pip install -q --require-hashes -r requirements-dev.lock
exec python -m pytest -q -p no:cacheprovider tests "$@"
