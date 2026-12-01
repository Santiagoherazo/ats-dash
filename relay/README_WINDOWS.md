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
- QR grande con las credenciales: al arrancar se abre en el navegador del PC
  (`/qr`) y también se dibuja en la consola. El celular entra directo, sin
  escribir la IP ni el token.
- Lector de QR dentro de la app (Ajustes → **📷 Escanear QR del servidor**):
  abre la cámara o toma una foto del QR y rellena URL y token solo.

## Cómo obtiene la telemetría

ATS ya trae el SDK de telemetría incorporado: **no hay que instalar ningún mod
ni activar nada en el juego**. La cadena es:

1. ATS carga `scs-telemetry.dll` desde `bin\win_x64\plugins\` al arrancar.
2. El plugin escribe el estado del camión (velocidad, RPM, marcha, luces,
   combustible, remolque…) en una memoria compartida de Windows llamada
   `Local\SCSTelemetry` (32 KB).
3. El servidor lee esa memoria y la convierte en JSON para la app.

El servidor sólo lee: no toca el guardado ni los archivos del juego. El orden
de arranque da igual. Si el DLL no está instalado, o instalaste el DLL con ATS
abierto, la app muestra «SIN TELEMETRÍA» hasta que reinicies el juego.

Para comprobarlo en el PC:

```
ats-dash-server.exe --check
```

Debe mostrar `Plugin instalado: sí`, `ATS en ejecución: sí` y
`Telemetría en vivo: sí · … km/h · … rpm`. Si dice `no`, abre ATS y vuelve a
ejecutar el comando.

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

Al arrancar se abre en el navegador del PC una página con el **QR grande** y
la URL con el token ya incluido. En la consola también verás:

```
Relay ATS en http://192.168.1.30:8765/?token=XXXXXXXX
Panel local: http://127.0.0.1:8765/?token=XXXXXXXX
QR grande: http://127.0.0.1:8765/qr?token=XXXXXXXX
```

- En el celular, escanea el QR de la pantalla o abre
  `http://192.168.1.30:8765/?token=XXXXXXXX`.
  Añádela a la pantalla de inicio si quieres (funciona como app).
- Si ya tienes la app abierta y cambiaste de red: Ajustes → **📷 Escanear QR
  del servidor**. Con HTTPS usa la cámara en vivo; por HTTP (la URL del relay)
  toma una foto del QR y la lee en el momento.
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
