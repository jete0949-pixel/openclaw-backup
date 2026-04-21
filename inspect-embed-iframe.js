/**
 * inspect-embed-iframe.js — Check what's inside the image-generation embed iframes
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
  const embedIframes = targets.filter(t =>
    t.url && t.url.includes('image-generation.perchance.org/embed') && t.type === 'iframe'
  );

  console.log(`Found ${embedIframes.length} embed iframes\n`);

  // Check first iframe in detail
  if (embedIframes.length === 0) return;

  const expr = `
    (function(){
      const info = {};

      // All images
      const imgs = document.querySelectorAll('img');
      info.imgs = Array.from(imgs).map((img, i) => ({
        i, tag: 'IMG', id: img.id, cls: (img.className||'').substring(0,60),
        src: (img.src||'').substring(0, 300),
        naturalW: img.naturalWidth, naturalH: img.naturalHeight,
        w: img.width, h: img.height,
        display: getComputedStyle(img).display
      }));

      // All canvases
      const canvases = document.querySelectorAll('canvas');
      info.canvases = Array.from(canvases).map((c, i) => ({
        i, id: c.id, cls: (c.className||'').substring(0,60),
        w: c.width, h: c.height
      }));

      // Blob URLs in window
      const blobs = [];
      for (const key of Object.keys(window)) {
        try {
          const val = window[key];
          if (typeof val === 'string' && (val.startsWith('blob:') || (val.startsWith('http') && /\\.png|\\.jpg|\\.webp/i.test(val)))) {
            blobs.push({ key, val: val.substring(0, 300) });
          }
        } catch(e) {}
      }
      info.urlVars = blobs;

      // Check body innerHTML snippet
      info.bodySnippet = document.body ? document.body.innerHTML.substring(0, 1000) : 'no body';

      return JSON.stringify(info, null, 2);
    })()
  `;

  for (let i = 0; i < Math.min(embedIframes.length, 2); i++) {
    console.log(`=== Embed iframe ${i} ===`);
    console.log('URL:', embedIframes[i].url.substring(0, 100));
    try {
      const r = await cdpEval(embedIframes[i].webSocketDebuggerUrl, expr);
      console.log(r.result.value);
    } catch (e) {
      console.log('Error:', e.message);
    }
    console.log();
  }
}

main().catch(e => console.error(e.message));
