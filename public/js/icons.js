// Iconos de testigos y botones (viewBox 24x24). Se pintan con currentColor.
const S = 'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"';

export const ICONS = {
  low: `<g ${S}><path d="M11 5c4.5 0 8 3 8 7s-3.500 7-8 7c-1.500 0-2-1-2-2V7c0-1 .5-2 2-2z" fill="currentColor"/><path d="M6.500 7.500L2 9.500M6.500 12L2 14M6.500 16.500L2 18.500"/></g>`,
  high: `<g ${S}><path d="M11 5c4.5 0 8 3 8 7s-3.500 7-8 7c-1.500 0-2-1-2-2V7c0-1 .5-2 2-2z" fill="currentColor"/><path d="M6.500 8H2M6.500 12H2M6.500 16H2"/></g>`,
  park: `<g ${S}><path d="M9 7.500h6v9H9z" fill="currentColor"/><path d="M5.500 9v6M18.500 9v6M2.500 10.500v3M21.500 10.500v3"/></g>`,
  left: `<path d="M2.500 12l8.500-8v5h10v6H11v5z" fill="currentColor"/>`,
  right: `<path d="M21.500 12L13 4v5H3v6h10v5z" fill="currentColor"/>`,
  hazard: `<g ${S}><path d="M12 3L2 20h20z"/><path d="M12 9.500L6.800 18h10.400z" fill="currentColor"/></g>`,
  pbrake: `<g ${S}><circle cx="12" cy="12" r="6"/><path d="M4.200 7a9 9 0 0 0 0 10M19.800 7a9 9 0 0 1 0 10"/><text x="12" y="15.500" text-anchor="middle" font-size="9" font-weight="800" fill="currentColor" stroke="none" font-family="system-ui,sans-serif">P</text></g>`,
  battery: `<g ${S}><rect x="3" y="7.500" width="18" height="11" rx="1.500"/><path d="M7 7.500v-2.500h3v2.500M14 7.500v-2.500h3v2.500M7 13h4M16 11v4M14 13h4"/></g>`,
  oil: `<g ${S}><path d="M3.500 11.500L7 8h7l2 2 5.500-2.500V11L17 13l-1 4.500H7L5.500 14z"/><path d="M3 9l-1-2.500"/><path d="M20.500 15.500c1 1.400 1 2.500 0 3.500-1-1-1-2.100 0-3.500z" fill="currentColor"/></g>`,
  water: `<g ${S}><path d="M8 3a2 2 0 0 1 2 2v8.200a4 4 0 1 1-4 0V5a2 2 0 0 1 2-2z"/><path d="M14 6c1.500-1 3 1 4.500 0S21.500 5.500 21.500 5.500M14 10c1.500-1 3 1 4.500 0M14 14c1.500-1 3 1 4.500 0"/></g>`,
  fuel: `<g ${S}><path d="M4 20V5a1 1 0 0 1 1-1h7a1 1 0 0 1 1 1v15M3 20h11"/><rect x="6" y="6.500" width="5" height="4"/><path d="M13 9.500h2.200a1.800 1.800 0 0 1 1.800 1.800V16a1.600 1.600 0 0 0 3.200 0V8l-2.200-2"/></g>`,
  adblue: `<g ${S}><path d="M12 3c4 5 6.500 8 6.500 11a6.500 6.500 0 0 1-13 0C5.500 11 8 8 12 3z"/><text x="12" y="17" text-anchor="middle" font-size="7" font-weight="800" fill="currentColor" stroke="none" font-family="system-ui,sans-serif">Ad</text></g>`,
  air: `<g ${S}><circle cx="12" cy="12" r="5.500"/><path d="M3.500 6.500a9.500 9.500 0 0 0 0 11M20.500 6.500a9.500 9.500 0 0 1 0 11"/><path d="M12 9v3.500M12 15v.1" stroke-width="2.200"/></g>`,
  wipers: `<g ${S}><path d="M2.500 19a9.500 9.500 0 0 1 19 0"/><path d="M12 18L5.500 9M12 18l7-9"/></g>`,
  beacon: `<g ${S}><path d="M6 17a6 6 0 0 1 12 0z" fill="currentColor"/><path d="M4 20h16M12 3v3M4.500 6.500l2 2M19.500 6.500l-2 2M2 12.500h3M19 12.500h3"/></g>`,
  cruise: `<g ${S}><path d="M3.500 17a8.500 8.500 0 1 1 17 0"/><path d="M12 17l4-6"/><circle cx="12" cy="17" r="1.400" fill="currentColor"/></g>`,
  engine: `<g ${S}><path d="M5 9h3l1-2h6l1 2h3v8H5zM2.500 12v3.500M21.500 11v5"/></g>`,
  trailer: `<g ${S}><rect x="9" y="7" width="13" height="9" rx="1"/><path d="M2 14h7M5.500 14v3"/><circle cx="14" cy="18.500" r="1.400"/><circle cx="19" cy="18.500" r="1.400"/></g>`,
  diff: `<g ${S}><circle cx="12" cy="12" r="8"/><text x="12" y="15" text-anchor="middle" font-size="7.500" font-weight="800" fill="currentColor" stroke="none" font-family="system-ui,sans-serif">LOCK</text></g>`,
  lift: `<g ${S}><circle cx="12" cy="15" r="4"/><path d="M12 3v6M9 6l3-3 3 3"/></g>`,
  reverse: `<g ${S}><rect x="3.500" y="5" width="17" height="14" rx="3"/><text x="12" y="16" text-anchor="middle" font-size="10" font-weight="800" fill="currentColor" stroke="none" font-family="system-ui,sans-serif">R</text></g>`,
  brake: `<g ${S}><circle cx="12" cy="12" r="6"/><path d="M4.200 7a9 9 0 0 0 0 10M19.800 7a9 9 0 0 1 0 10M12 9v3.500M12 15v.1" stroke-width="2"/></g>`,
  horn: `<g ${S}><path d="M3 9.500h4l7-4.500v14l-7-4.500H3z" fill="currentColor"/><path d="M17 9a4.500 4.500 0 0 1 0 6M19.500 6.500a8 8 0 0 1 0 11"/></g>`,
  airhorn: `<g ${S}><path d="M3 9h3l8-5v16l-8-5H3z" fill="currentColor"/><path d="M16.500 8.500a5 5 0 0 1 0 7M19 5.500a9 9 0 0 1 0 13M21.500 3.500a12 12 0 0 1 0 17" /></g>`,
  lighthorn: `<g ${S}><path d="M9 5c3.500 0 6 3 6 7s-2.500 7-6 7c-1.200 0-1.600-1-1.600-2V7c0-1 .4-2 1.600-2z" fill="currentColor"/><path d="M5 8L1.500 9.500M5 12H1.500M5 16l-3.500 1.500"/><path d="M18 9a3.500 3.500 0 0 1 0 6M20.500 6.500a7 7 0 0 1 0 11"/></g>`,
  attach: `<g ${S}><circle cx="7" cy="12" r="3.200"/><path d="M10.200 12H14"/><rect x="14" y="8.500" width="7.500" height="7" rx="1"/></g>`,
  power: `<g ${S}><path d="M12 3v8.500"/><path d="M6.300 6.800a8 8 0 1 0 11.400 0"/></g>`,
  sun: `<g ${S}><circle cx="12" cy="12" r="4"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.900 4.900l2.100 2.100M17 17l2.100 2.100M4.900 19.100L7 17M17 7l2.100-2.100"/></g>`,
  fullscreen: `<g ${S}><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></g>`,
  gear: `<g ${S}><circle cx="12" cy="12" r="3"/><path d="M19.400 15a1.700 1.700 0 0 0 .3 1.800l.1.100a2 2 0 1 1-2.800 2.800l-.1-.1a1.700 1.700 0 0 0-1.800-.3 1.700 1.700 0 0 0-1 1.500V21a2 2 0 1 1-4 0v-.1a1.700 1.700 0 0 0-1.100-1.500 1.700 1.700 0 0 0-1.800.3l-.1.100a2 2 0 1 1-2.800-2.800l.1-.1a1.700 1.700 0 0 0 .3-1.800 1.700 1.700 0 0 0-1.500-1H3a2 2 0 1 1 0-4h.1a1.700 1.700 0 0 0 1.500-1.100 1.700 1.700 0 0 0-.3-1.800l-.1-.1a2 2 0 1 1 2.800-2.800l.1.100a1.700 1.700 0 0 0 1.800.3h.1a1.700 1.700 0 0 0 1-1.500V3a2 2 0 1 1 4 0v.1a1.700 1.700 0 0 0 1 1.500 1.700 1.700 0 0 0 1.800-.3l.1-.1a2 2 0 1 1 2.800 2.800l-.1.100a1.700 1.700 0 0 0-.3 1.800v.1a1.700 1.700 0 0 0 1.500 1H21a2 2 0 1 1 0 4h-.1a1.700 1.700 0 0 0-1.500 1z"/></g>`,
};

export function icon(name, cls = '') {
  return `<svg class="ico ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ''}</svg>`;
}
