#!/usr/bin/env bash
# Avvia il server della tombola in background (sopravvive alla chiusura del terminale).
cd "$(dirname "$0")/.."
if ! pgrep -f "python3 server.py" >/dev/null; then
  setsid nohup python3 server.py --port 8000 > /tmp/tombola.log 2>&1 < /dev/null &
fi
echo "Tombola avviata sulla porta 8000 (log: /tmp/tombola.log)"
