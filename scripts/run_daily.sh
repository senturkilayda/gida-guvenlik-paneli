#!/usr/bin/env bash
# Günlük iş: kaynakları topla ve raporları üret (cron için)
set -euo pipefail
cd "$(dirname "$0")/.."
source .venv/bin/activate
export GIDA_AGENT_HOME="$(pwd)"
gida-agent run
