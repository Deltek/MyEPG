#!/usr/bin/env bash
# Vérifie que le bot a bien démarré après un redémarrage (#114).
# Usage : healthcheck.sh <horodatage du redémarrage, format journalctl>
#
# Les logs du workflow sont PUBLICS : ce script n'affiche jamais de ligne
# du journal, seulement un verdict.
set -u
SINCE="$1"
SERVICE=myepg
STARTUP_TIMEOUT=60   # délai max pour voir « Application started » (PTB connecté à Telegram)
STABLE_FOR=20        # le processus doit ensuite tenir ce temps sans redémarrer

started=""
for _ in $(seq "$STARTUP_TIMEOUT"); do
  if journalctl -u "$SERVICE" --since "$SINCE" --no-pager -o cat 2>/dev/null \
       | grep -q "Application started"; then
    started=1
    break
  fi
  sleep 1
done
if [ -z "$started" ]; then
  echo "❌ Le bot n'a pas démarré en ${STARTUP_TIMEOUT}s."
  exit 1
fi

pid=$(systemctl show -p MainPID --value "$SERVICE")
sleep "$STABLE_FOR"
if ! systemctl is-active --quiet "$SERVICE"; then
  echo "❌ Le service n'est plus actif ${STABLE_FOR}s après le démarrage."
  exit 1
fi
if [ "$(systemctl show -p MainPID --value "$SERVICE")" != "$pid" ]; then
  echo "❌ Le bot a redémarré pendant la vérification (plantage)."
  exit 1
fi
echo "✅ Bot démarré et stable (PID inchangé pendant ${STABLE_FOR}s)."
