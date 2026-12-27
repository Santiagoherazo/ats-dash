# ATS Dash — tablero y mandos para American Truck Simulator

![Python](https://img.shields.io/badge/Python-3.11-3776ab?logo=python&logoColor=white)
![Electron](https://img.shields.io/badge/Electron-desktop-47848f?logo=electron&logoColor=white)
![JavaScript](https://img.shields.io/badge/JavaScript-web%20app-f7df1e?logo=javascript&logoColor=black)
![Windows](https://img.shields.io/badge/Windows-installer-0078d6?logo=windows&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)

Dos piezas:

1. **Servidor ATS Dash** (Windows/Linux): lee la telemetría real del juego,
   sirve la app web en la red local y envía las teclas de los botones a ATS.
   Es lo que hay que ejecutar en la PC donde corre el juego.
2. **App web** (`public/`): el tablero que se abre en el celular o en el
   navegador. El servidor la sirve directamente, así que no hace falta túnel ni
   configurar nada.

## Servidor en Windows (recomendado)

El paquete incluye `ats-dash-server.exe`, la app web, el editor de pintura y
el plugin de telemetría `scs-telemetry.dll`.

```bat
:: una sola vez, como administrador
instalar_plugin.bat
abrir_firewall.bat

:: cada vez que juegues
run_server.bat
```

Al arrancar imprime dos URLs y un QR:

```
Relay ATS en http://192.168.1.30:8765/?token=XXXXXXXX
Panel local: http://127.0.0.1:8765/?token=XXXXXXXX
```

Abre la primera en el celular (misma WiFi) o escanea el QR de la consola. La app se sirve desde el propio
servidor, usa la API en el mismo origen y no necesita HTTPS ni túnel.

Instrucciones completas en [`relay/README_WINDOWS.md`](relay/README_WINDOWS.md).

### Compilar el servidor

En Windows:

```bat
cd relay
pip install -r requirements-server.txt
:: descarga scs-telemetry.dll (Win64) desde RenCloud/scs-sdk-plugin y cópialo aquí
pyinstaller --noconfirm --clean ats_dash_server.spec
```

El workflow [`.github/workflows/server-windows.yml`](.github/workflows/server-windows.yml)
hace todo eso en GitHub Actions y deja dos artefactos:

- `ATS-Dash-Server-Setup.exe`: instalador (copia el servidor, instala el
  plugin en ATS, abre el firewall y crea accesos directos).
- `ATS-Dash-Server-Windows.zip`: versión portátil con los `.bat`.

En Linux, para desarrollo:

```bash
cd relay
python3 telemetry_relay.py --port 8765 --web-dir ../public
```

## App web en Vercel (opcional)

```bash
npm i -g vercel
vercel --prod        # framework: Other, output: public (ya está en vercel.json)
```

La app desplegada también puede conectarse al servidor por un túnel HTTPS
(Cloudflare o SSH) si quieres usarla fuera de casa. Para la red local, usa la
URL que imprime el servidor.

## App de escritorio Electron (opcional)

La carpeta `desktop/` empaqueta la app web con Electron y descubre relays por
UDP. **No lee telemetría por sí sola**: sigue necesitando el servidor de
`relay/`. Para la PC con ATS, usa el servidor directamente.

```bash
cd desktop
npm install
npm start
npm run dist:win
```

## Notas

- Si ATS está en pausa, ignora las teclas (la app lo avisa).
- Los botones usan los bindings reales de `controls_windows.sii` /
  `controls_linux.sii`; si cambias una tecla en ATS, se respeta.
- El token protege la telemetría y los mandos. Se guarda en
  `%LOCALAPPDATA%\ATS Dash Server\token.txt` en Windows.
- La app no tiene modo demo: sin servidor muestra `SIN CONEXIÓN`.
