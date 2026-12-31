#!/usr/bin/env bash
# Safe GitHub -> SillyDev auto-update helper.
# NEVER overwrites .env or data/aljeberti.db*!
set -euo pipefail

if [ -d ".git" ]; then
  echo "[deploy] Pulling latest updates from GitHub..."
  git pull --ff-only origin main
else
  echo "[deploy] No .git directory found — skipping git pull."
fi

if [ -f "requirements.txt" ]; then
  echo "[deploy] Ensuring Python dependencies..."
  pip install -q --disable-pip-version-check --prefix .local -r requirements.txt || true
fi

echo "[deploy] Starting JEBERTI AI..."
exec /usr/local/bin/python main.py
