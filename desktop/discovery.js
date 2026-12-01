'use strict';

// Descubre relays ATS en la misma red local.
// El relay responde a un datagrama UDP con su puerto HTTP y su nombre; la
// dirección IP se toma del remitente, así que no hace falta configurarla.

const dgram = require('node:dgram');
const os = require('node:os');

const MAGIC = Buffer.from('ATS_DASH_DISCOVER_V1');
const DEFAULT_PORT = 49321;

function broadcastAddresses() {
  const out = new Set(['255.255.255.255']);
  for (const list of Object.values(os.networkInterfaces())) {
    for (const ni of list || []) {
      if (ni.family !== 'IPv4' || ni.internal) continue;
      const ip = ni.address.split('.').map(Number);
      const mask = String(ni.netmask || '255.255.255.0').split('.').map(Number);
      if (ip.length !== 4 || mask.length !== 4) continue;
      if (ip.some((v) => !Number.isInteger(v)) || mask.some((v) => !Number.isInteger(v))) continue;
      out.add(ip.map((v, i) => (v & mask[i]) | (~mask[i] & 255)).join('.'));
    }
  }
  return [...out];
}

function probe({ port = DEFAULT_PORT, timeoutMs = 1800 } = {}) {
  return new Promise((resolve) => {
    const socket = dgram.createSocket({ type: 'udp4', reuseAddr: true });
    const found = new Map();
    let finished = false;

    const finish = () => {
      if (finished) return;
      finished = true;
      clearTimeout(timer);
      try { socket.close(); } catch { /* ya cerrado */ }
      resolve([...found.values()]);
    };
    const timer = setTimeout(finish, timeoutMs);

    socket.on('error', finish);
    socket.on('message', (msg, rinfo) => {
      let data;
      try { data = JSON.parse(msg.toString('utf8')); } catch { return; }
      if (!data || data.service !== 'ats-dash-relay') return;
      const httpPort = Number(data.port);
      if (!Number.isInteger(httpPort) || httpPort < 1 || httpPort > 65535) return;
      const url = `http://${rinfo.address}:${httpPort}`;
      if (found.has(url)) return;
      found.set(url, {
        url,
        host: rinfo.address,
        port: httpPort,
        name: String(data.name || rinfo.address),
        tokenRequired: data.token_required === true,
        version: Number(data.version) || 1,
      });
    });

    socket.bind(() => {
      try { socket.setBroadcast(true); } catch { /* sin broadcast */ }
      for (const address of broadcastAddresses()) {
        try { socket.send(MAGIC, 0, MAGIC.length, port, address); } catch { /* interfaz sin salida */ }
      }
      // También sirve si el relay corre en este mismo equipo.
      try { socket.send(MAGIC, 0, MAGIC.length, port, '127.0.0.1'); } catch { /* sin loopback */ }
    });
  });
}

module.exports = { probe, DEFAULT_PORT, MAGIC };
