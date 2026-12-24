#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -f config.json ] && [ -f config.example.json ]; then
  cp config.example.json config.json
fi
python3 -m welithub.server
