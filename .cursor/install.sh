#!/usr/bin/env bash
# =============================================================================
# Cloud Agent install script — Prior Authorization Multi-Agent Accelerator
#
# Idempotent repository bootstrap run after checkout:
#   - creates an isolated Python virtualenv for the FastAPI orchestrator
#   - installs pinned backend dependencies
#   - installs the Next.js frontend dependencies
#
# The four MAF agent containers (clinical/coverage/compliance/synthesis) and
# the full multi-agent review additionally require Azure AI Foundry credentials
# at runtime; they are not needed to install deps or run the backend/frontend.
# =============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

# The default base image ships Python 3.12 but not the venv/ensurepip support
# package, and system pip is PEP-668 externally-managed. Install venv support so
# we can build an isolated interpreter (idempotent; a no-op once present).
sudo apt-get update -qq
sudo apt-get install -y -qq python3.12-venv

# ── Backend: isolated virtualenv + pinned deps (idempotent) ──────────────────
python3 -m venv .venv
# shellcheck disable=SC1091
. .venv/bin/activate
python -m pip install --upgrade pip
pip install -r backend/requirements.txt

# ── Frontend: Node deps (idempotent) ─────────────────────────────────────────
cd frontend
npm install

echo "Install complete: backend venv (.venv) + frontend node_modules ready."
