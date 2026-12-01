# ATS Dash — tablero y mandos para American Truck Simulator

App web estática (sin build) para desplegar en **Vercel** y app de escritorio
para **Windows**. Lee la telemetría real de ATS y envía las teclas a través de tu
`telemetry_relay.py`.

## App de Windows (recomendada en la PC)

La carpeta `desktop/` empaqueta la misma app con Electron y **detecta sola el
relay en la red local** (UDP 49321), sin túnel ni IP manual. Genera instaladores
`.exe` (NSIS) y `.msi`; mira `desktop/README.md` y
`.github/workflows/windows.yml`.

```bash
cd desktop
npm install
npm start          # desarrollo
npm run dist:win   # ejecutar en Windows o GitHub Actions
```

## 1) Desplegar en Vercel
```bash
npm i -g vercel
cd ats-dash
vercel --prod        # framework: Other, output: public (ya está en vercel.json)
```
(o sube la carpeta a GitHub e impórtala en vercel.com).

## 2) En la PC con ATS
Copia `relay/*` junto a tus scripts (reemplaza `telemetry_relay.py`; añade `/api/dash` con todos los
instrumentos y no rompe nada de lo anterior) y ejecuta:
```bash
./iniciar_relay.sh MI_CLAVE_LARGA
```
Esto arranca el relay y un túnel HTTPS gratuito (`cloudflared`). Copia la URL `https://….trycloudflare.com`.

> **¿Por qué el túnel?** Vercel sirve HTTPS y el navegador bloquea llamadas a `http://192.168…` (contenido mixto).
> La URL del túnel cambia cada vez que lo reinicias (para una fija usa un túnel Cloudflare con nombre o Tailscale Funnel).
> Pon siempre token: cualquiera con la URL del túnel podría pulsar teclas en tu PC.

## 3) En el celular
Abre tu app de Vercel → Ajustes → pega URL + clave → *Guardar y conectar*.
También funciona `https://tu-app.vercel.app/?relay=URL&token=CLAVE` (se guarda y se limpia de la barra).
"Añadir a pantalla de inicio" la instala a pantalla completa. **No hay modo demo ni simulación**: sin configurar el relay, la app muestra `SIN CONEXIÓN`.

## Notas
- Si el juego está en pausa, ATS ignora las teclas (la app lo avisa).
- Funciona también con el relay antiguo (usa `/api/status`), pero sin manómetros extra.
- Toca el velocímetro digital para cambiar mph/km/h.
