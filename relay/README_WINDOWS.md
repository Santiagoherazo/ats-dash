# ATS Dash Server (Windows)

Servidor local que lee la telemetría real de **American Truck Simulator** y
sirve la app del tablero a tu PC y a tu celular en la misma red WiFi. No es la
app de escritorio Electron: este es el programa que habla con ATS.

## Qué incluye

- Relay HTTP con la API que ya usa la app (`/api/dash`, `/api/status`,
  `/api/press`, pintura, etc.).
- La app web completa servida desde el propio servidor, así el celular abre
  `http://IP-DEL-PC:8765/?token=...` sin túnel ni problemas de HTTPS.
- Descubrimiento automático UDP 49321 para la app de escritorio.
- Lector del plugin `scs-telemetry.dll` en Windows (`Local\SCSTelemetry`).
- Botones que envían las teclas reales configuradas en ATS (`SendInput`).
- Plugin de telemetría incluido en la carpeta.
- QR en la consola: escanéalo con el celular y entra directo, sin escribir la
  IP ni el token.

## Instalación (una sola vez)

### Opción A: instalador

Ejecuta **`ATS-Dash-Server-Setup.exe`** y sigue el asistente. El instalador:

- Copia el servidor a `C:\Program Files\ATS Dash Server`.
- Instala `scs-telemetry.dll` en la carpeta de ATS (si encuentra el juego).
- Abre TCP 8765 y UDP 49321 en el Firewall de Windows.
- Crea accesos directos en el menú Inicio y ofrece abrir el servidor al
  terminar.

### Opción B: ZIP portátil

1. Descomprime el ZIP en una carpeta fija, por ejemplo
   `C:\Users\TuUsuario\ATS-Dash-Server`.
2. Ejecuta **`instalar_plugin.bat`** como administrador. Copia
   `scs-telemetry.dll` a `...\American Truck Simulator\bin\win_x64\plugins\`.
   Si Steam está en `Program Files`, Windows pedirá permisos.
3. Ejecuta **`abrir_firewall.bat`** como administrador (sólo la primera vez).
   Abre TCP 8765 y UDP 49321.
4. Arranca **`run_server.bat`** o `ats-dash-server.exe`.
   La primera vez Windows puede preguntar si permites la red; elige **Red
   privada**.

## Uso

Al arrancar verás algo así:

```
Relay ATS en http://192.168.1.30:8765/?token=XXXXXXXX
Panel local: http://127.0.0.1:8765/?token=XXXXXXXX

Escanea este QR con el celular (misma WiFi):
███████████████████████████████
...
```

- En el PC se abre el panel solo.
- En el celular, escanea el QR o abre
  `http://192.168.1.30:8765/?token=XXXXXXXX`.
  Añádela a la pantalla de inicio si quieres (funciona como app).
- El token se guarda en `%LOCALAPPDATA%\ATS Dash Server\token.txt`; puedes
  cambiarlo con `--token TUCLAVE` o desactivarlo con `--no-token`.

## Si el celular no conecta

1. Comprueba que el celular está en la misma WiFi y que la red de Windows está
   marcada como **Privada** (Configuración → Red e Internet → WiFi →
   Propiedades).
2. Vuelve a ejecutar `abrir_firewall.bat` como administrador.
3. Prueba en el navegador del celular `http://IP-DEL-PC:8765/api/info?token=...`.
   Debe devolver un JSON con `"service": "ats-dash-relay"`.
4. Si el router tiene "aislamiento de clientes" o VLAN para invitados, apágalo
   o usa la red principal.

## Comandos útiles

```bat
ats-dash-server.exe --check
ats-dash-server.exe --install-plugin
ats-dash-server.exe --port 9000 --token miclave
ats-dash-server.exe --no-browser
ats-dash-server.exe --no-qr
ats-dash-server.exe --help
```

## Notas

- El ejecutable no está firmado. Si Windows SmartScreen muestra "Windows
  protegió tu PC", pulsa **Más información → Ejecutar de todas formas**.
- El plugin debe estar en `bin\win_x64\plugins\scs-telemetry.dll`. El juego
  carga plugins al arrancar: ciérralo y vuelve a abrirlo después de instalarlo.
- Si ATS está en pantalla completa exclusiva, los botones pueden no recibir las
  teclas. Usa **ventana sin bordes** o **ventana**.
- El servidor no modifica el guardado ni los archivos del juego; sólo lee la
  memoria compartida y, si se lo pides, copia el plugin.
- La app también puede desplegarse en Vercel y conectarse a este servidor por
  túnel, pero para la red local no hace falta.
