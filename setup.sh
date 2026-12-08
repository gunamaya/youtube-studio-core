#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
python3 tools/studio.py verify
python3 tools/studio.py doctor
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
if [[ ! -e config/channel.json ]]; then
  cp -n config/channel.example.json config/channel.json
  echo 'Created config/channel.json. Fill owner-confirmed values before creating a pilot.'
else
  echo 'Existing channel config preserved.'
fi
printf '%s\n' 'Read SETUP_PROMPT.md. Register skills using actual Muse skill mechanism; no external actions performed.'
