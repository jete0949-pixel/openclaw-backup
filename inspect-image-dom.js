/**
 * inspect-image-dom.js
 * Inspect the beautiful-people iframe DOM to find the actual generated image element
 * (canvas, img with data/blob URL, etc.)
 */
const http = require('http');
const CDP_PORT = 18800;

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => { try { resolve(JSON.parse(data)); } catch(e) { reject(e); } });
      res.on('error', reject);
    });
  });
}

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => { ws.close(); reject(new Error('CDP timeout')); }, 15000);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression, returnByValue: true } }));
    });
    ws.addEventListener('message', (evt) => {
      clearTimeout(timer);
      ws.close();
      const msg = JSON.parse(evt.data);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
    });
    ws.addEventListener('error', (e) => { clearTimeout(timer); reject(e); });
  });
}

async function main() {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);

  // Find beautiful-people iframe
  let iframeTarget = targets.find(t =>
    t.url && t.url.includes('beautiful-people') && t.type === 'iframe'
  );
  if (!iframeTarget) {
    iframeTarget = targets.find(t =>
      t.url && t.url.includes('perchance.org') && t.type === 'iframe' &&
      !t.url.includes('ai-text-to-image-generator')
    );
  }

  if (!iframeTarget) {
    console.error('No beautiful-people iframe found');
    const allUrls = targets.map(t => `${t.type}: ${t.url}`).join('\n');
    console.log(allUrls);
    process.exit(1);
  }

  console.log('Found iframe:', iframeTarget.url.substring(0, 100));

  // Inspect all img and canvas elements
  const expr = `
    (function() {
      const results = [];

      // Check all <img> elements
      const imgs = document.querySelectorAll('img');
      imgs.forEach((img, i) => {
        if (img.naturalWidth > 100 || img.width > 100) {
          results.push({
            type: 'img',
            index: i,
            id: img.id || '',
            className: (img.className || '').substring(0, 80),
            src: (img.src || '').substring(0, 200),
            naturalWidth: img.naturalWidth,
            naturalHeight: img.naturalHeight,
            width: img.width,
            height: img.height,
            parentId: img.parentElement ? (img.parentElement.id || img.parentElement.tagName) : ''
          });
        }
      });

      // Check all <canvas> elements
      const canvases = document.querySelectorAll('canvas');
      canvases.forEach((c, i) => {
        results.push({
          type: 'canvas',
          index: i,
          id: c.id || '',
          className: (c.className || '').substring(0, 80),
          width: c.width,
          height: c.height,
          parentId: c.parentElement ? (c.parentElement.id || c.parentElement.tagName) : ''
        });
      });

      // Check for any blob URLs or data URLs in the page
      const allElements = document.querySelectorAll('[src*="blob:"], [src*="data:image"]');
      allElements.forEach((el, i) => {
        results.push({
          type: 'blob/data-src',
          tag: el.tagName,
          id: el.id || '',
          src: (el.src || '').substring(0, 200),
          width: el.width || el.naturalWidth || 0,
          height: el.height || el.naturalHeight || 0
        });
      });

      // Check for CSS background images with blob/data URLs
      const divs = document.querySelectorAll('div[style*="background-image"]');
      divs.forEach((d, i) => {
        const bg = d.style.backgroundImage;
        if (bg && (bg.includes('blob:') || bg.includes('data:image'))) {
          results.push({
            type: 'bg-image',
            id: d.id || '',
            className: (d.className || '').substring(0, 80),
            bg: bg.substring(0, 200),
            width: d.offsetWidth,
            height: d.offsetHeight
          });
        }
      });

      // Check for image-related global variables
      const globals = [];
      if (window.generatedImage) globals.push('generatedImage');
      if (window.outputImage) globals.push('outputImage');
      if (window.resultImage) globals.push('resultImage');
      if (window.imageUrl) globals.push('imageUrl');
      if (window.lastGeneratedImageUrl) globals.push('lastGeneratedImageUrl');
      if (window.currentImageUrl) globals.push('currentImageUrl');

      return JSON.stringify({ elements: results, globals, totalImgs: imgs.length, totalCanvas: canvases.length }, null, 2);
    })()
  `;

  const result = await cdpEval(iframeTarget.webSocketDebuggerUrl, expr);
  const val = result && result.result && result.result.value;
  console.log(val);
}

main().catch(e => { console.error(e.message); process.exit(1); });
