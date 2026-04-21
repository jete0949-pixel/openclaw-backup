/**
 * inspect-gallery.js — Find individual image URLs/blobs in beautiful-people gallery
 */
const http = require('http');
const CDP_PORT = 18800;

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, res => {
      let d = ''; res.on('data', c => d += c);
      res.on('end', () => { try { resolve(JSON.parse(d)); } catch (e) { reject(e); } });
    });
  });
}

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => { ws.close(); reject(new Error('timeout')); }, 15000);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression, returnByValue: true } }));
    });
    ws.addEventListener('message', (evt) => {
      clearTimeout(timer); ws.close();
      const msg = JSON.parse(evt.data);
      resolve(msg.result);
    });
    ws.addEventListener('error', e => { clearTimeout(timer); reject(e); });
  });
}

async function main() {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  const iframe = targets.find(t => t.url && t.url.includes('beautiful-people') && t.type === 'iframe');
  if (!iframe) { console.log('no iframe'); return; }

  const expr = `
    (function(){
      const info = {};

      // 1) blob: URLs in DOM
      const blobEls = [];
      document.querySelectorAll('[src]').forEach(el => {
        const src = el.getAttribute('src') || '';
        if (src.startsWith('blob:') || (src.startsWith('data:image') && src.length > 100)) {
          blobEls.push({ tag: el.tagName, id: el.id, cls: (el.className||'').substring(0,50), src: src.substring(0, 200), w: el.naturalWidth || el.width, h: el.naturalHeight || el.height });
        }
      });
      info.blobElements = blobEls;

      // 2) download links
      const dls = [];
      document.querySelectorAll('a[download], a[href*="blob:"]').forEach(a => {
        dls.push({ href: (a.href||'').substring(0,200), download: a.download, text: a.textContent.trim().substring(0,50) });
      });
      info.downloadLinks = dls;

      // 3) blob vars on window
      const blobVars = [];
      for (const key of Object.keys(window)) {
        try {
          const val = window[key];
          if (typeof val === 'string' && val.startsWith('blob:')) {
            blobVars.push({ key, val });
          }
          if (Array.isArray(val)) {
            for (let i = 0; i < Math.min(val.length, 10); i++) {
              const item = val[i];
              if (typeof item === 'string' && item.startsWith('blob:')) {
                blobVars.push({ key: key+'['+i+']', val: item });
              }
              if (item && typeof item === 'object') {
                for (const sk of Object.keys(item)) {
                  if (typeof item[sk] === 'string' && (item[sk].startsWith('blob:') || item[sk].startsWith('http'))) {
                    blobVars.push({ key: key+'['+i+'].'+sk, val: item[sk].substring(0,200) });
                  }
                }
              }
            }
          }
        } catch(e) {}
      }
      info.blobVars = blobVars;

      // 4) Check plugin data for gallery handlers
      const pluginKeys = Object.keys(window).filter(k => k.includes('textToImage') || k.includes('Plugin'));
      pluginKeys.forEach(k => {
        try {
          const v = window[k];
          if (typeof v === 'object' && v !== null) {
            const subkeys = Object.keys(v);
            info['plugin_'+k] = subkeys;
            subkeys.forEach(sk => {
              if (typeof v[sk] === 'object' && v[sk] !== null) {
                const innerKeys = Object.keys(v[sk]);
                if (innerKeys.length > 0) {
                  info['plugin_'+k+'.'+sk+'_keys'] = innerKeys.slice(0, 20);
                  // Check if values are functions or blob URLs
                  innerKeys.slice(0, 5).forEach(ik => {
                    const iv = v[sk][ik];
                    info['plugin_'+k+'.'+sk+'.'+ik] = typeof iv === 'function' ? 'function' : String(iv).substring(0,150);
                  });
                }
              }
            });
          }
        } catch(e) {}
      });

      // 5) localStorage keys related to images
      try {
        const lsKeys = Object.keys(localStorage).filter(k => /image|img|blob|gallery|output|generat/i.test(k));
        info.lsKeys = lsKeys.slice(0, 20);
        lsKeys.slice(0, 3).forEach(k => {
          const v = localStorage.getItem(k);
          info['ls_'+k] = v ? v.substring(0, 200) : 'null';
        });
      } catch(e) {}

      // 6) Check for image result URLs on any object
      for (const key of Object.keys(window)) {
        try {
          const val = window[key];
          if (typeof val === 'string' && val.length > 20 && (val.includes('generated-images') || val.includes('.png') || val.includes('.jpg') || val.includes('.webp')) && val.startsWith('http')) {
            info['url_'+key] = val.substring(0, 300);
          }
        } catch(e) {}
      }

      // 7) Check the media folder path from openclaw (if image was saved via browser download)
      // Check for any pending downloads or recent fetch URLs
      info.performanceEntries = performance.getEntriesByType('resource')
        .filter(e => /image|png|jpg|webp|blob/i.test(e.name))
        .slice(-10)
        .map(e => ({ name: e.name.substring(0, 200), type: e.initiatorType }));

      return JSON.stringify(info, null, 2);
    })()
  `;

  const r = await cdpEval(iframe.webSocketDebuggerUrl, expr);
  console.log(r.result.value);
}

main().catch(e => console.error(e.message));
