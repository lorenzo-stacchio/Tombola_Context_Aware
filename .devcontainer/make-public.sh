#!/usr/bin/env bash
# Rende la porta 8000 raggiungibile anche da chi non ha un account GitHub (telefoni degli ospiti).
if [ -n "$CODESPACE_NAME" ] && command -v gh >/dev/null; then
  gh codespace ports visibility 8000:public -c "$CODESPACE_NAME" >/dev/null 2>&1 \
    && echo "Porta 8000 pubblica: https://${CODESPACE_NAME}-8000.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN}" \
    || echo "Rendi pubblica la porta 8000 dal pannello PORTS (tasto destro > Port Visibility > Public)."
fi
