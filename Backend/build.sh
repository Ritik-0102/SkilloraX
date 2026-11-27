#!/usr/bin/env bash
# Portable production build script (used by Render Web Service or cloud runners).
# Note: Database migrations against Neon/production PostgreSQL are NOT run
# automatically here to prevent accidental schema changes; run
# `python manage.py migrate --noinput` explicitly when deploying new migrations.
set -o errexit

python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py collectstatic --noinput
