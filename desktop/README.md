# ATS Dash Desktop (Windows)

Cliente de escritorio de ATS Dash. Incluye la misma app web y descubre solo el
relay en la red local, así que no hace falta pegar la IP ni usar el túnel HTTPS.

## Cómo encuentra el relay

1. `telemetry_relay.py` escucha en **UDP 49321** (se puede cambiar con
   `--discovery-port` o desactivar con `--no-discovery`).
2. La app manda `ATS_DASH_DISCOVER_V1` a la dirección de broadcast de cada
   interfaz y a `127.0.0.1`.
3. El relay responde con su **puerto HTTP**, nombre del equipo y si pide token.
   No envía el token.
4. La app arma `http://<IP-del-remitente>:<puerto>` y lo prueba.

Si el firewall de Windows o Linux bloquea UDP 49321, permite ese puerto en la
red privada o escribe la URL a mano en Ajustes.

## Desarrollo

```bash
cd desktop
npm install
npm start
```

La app sirve `../public` desde un servidor local en `127.0.0.1` con puerto
aleatorio; eso evita el bloqueo de contenido mixto y permite usar el relay HTTP
de la LAN sin túnel.

## Compilar para Windows

En Windows (o en GitHub Actions, ver `.github/workflows/windows.yml`):

```bash
npm ci
npm run dist:win
```

Genera en `desktop/dist/`:

- `ats-dash-1.0.0-x64.exe` — instalador NSIS (permite elegir carpeta).
- `ats-dash-1.0.0-x64.msi` — instalador MSI.

No hay certificado de firma, así que Windows SmartScreen puede mostrar un aviso
la primera vez ("Más información" → "Ejecutar de todas formas").

## Seguridad

- El descubrimiento solo revela el nombre del equipo y el puerto; el token se
  sigue escribiendo en Ajustes y no se difunde por la red.
- El relay mantiene su token obligatorio; sin token, `/api/paint` y el resto
  responden `401`.
