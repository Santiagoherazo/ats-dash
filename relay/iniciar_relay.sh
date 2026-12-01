#!/usr/bin/env bash
# Arranca el relay de ATS y (opcional) un túnel HTTPS gratuito,
# necesario porque la app en Vercel es HTTPS y el navegador bloquea HTTP de la LAN.
#
# Uso:   ./iniciar_relay.sh MI_CLAVE                 # relay + túnel HTTPS
#        ./iniciar_relay.sh MI_CLAVE --sin-tunel     # solo relay (LAN, HTTP)
#        ./iniciar_relay.sh MI_CLAVE --localhost-run # túnel por SSH (respaldo)
#
# Nota: la app de escritorio (desktop/) no necesita túnel en la misma red.
set -euo pipefail
cd "$(dirname "$0")"

TOKEN="${1:-}"
PORT="${PORT:-8765}"
if [[ -z "$TOKEN" ]]; then
  echo "⚠  Sin token: cualquiera con la URL del túnel podría pulsar teclas en tu PC."
  echo "   Usa:  ./iniciar_relay.sh MI_CLAVE_LARGA"
  read -r -p "¿Continuar sin token? [s/N] " ok
  [[ "$ok" == "s" || "$ok" == "S" ]] || exit 1
fi

ARGS=(--port "$PORT")
if [[ -n "$TOKEN" ]]; then
  ARGS+=(--token "$TOKEN")
else
  ARGS+=(--no-token)
fi
python3 telemetry_relay.py "${ARGS[@]}" &
RELAY_PID=$!
trap 'kill $RELAY_PID 2>/dev/null || true' EXIT
sleep 1

if [[ "${2:-}" == "--sin-tunel" ]]; then
  wait $RELAY_PID
  exit 0
fi

if ! command -v cloudflared >/dev/null 2>&1; then
  echo
  echo "No encuentro cloudflared. Instálalo (una vez):"
  echo "  Debian/Ubuntu: https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/"
  echo "  Arch:          sudo pacman -S cloudflared"
  echo "  Binario:       curl -L -o cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 && chmod +x cloudflared && sudo mv cloudflared /usr/local/bin/"
  echo "El relay sigue corriendo en la LAN (HTTP) en el puerto $PORT."
  wait $RELAY_PID
  exit 0
fi

tunel_ssh() {
  echo
  echo "Abriendo túnel HTTPS con localhost.run (SSH)…"
  echo "Copia la URL https://*.lhr.life que aparece abajo y pégala en Ajustes."
  echo
  # El relay tiene el token, así que la URL pública sigue pidiendo la clave.
  ssh -o StrictHostKeyChecking=no -o ServerAliveInterval=30 \
      -o ExitOnForwardFailure=yes \
      -R 80:localhost:"$PORT" nokey@localhost.run
}

if [[ "${2:-}" == "--localhost-run" ]]; then
  tunel_ssh || true
  wait $RELAY_PID
  exit 0
fi

echo
echo "Abriendo túnel HTTPS… copia la URL https://*.trycloudflare.com que aparece abajo"
echo "y pégala en la app (Ajustes) junto con tu clave."
echo
if ! cloudflared tunnel --url "http://localhost:$PORT" --no-autoupdate; then
  echo
  echo "cloudflared falló (a veces Cloudflare limita los quick tunnels con 429)."
  echo "Probando el respaldo por SSH…"
  tunel_ssh || true
fi
wait $RELAY_PID
