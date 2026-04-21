/**
 * extract-images.js — Extract all generated images from beautiful-people iframe via CDP
 * Finds all <img> elements in the output area and saves them as individual files.
 * Usage: node extract-images.js <outputDir>
 */
const http = require('http');
const fs = require('fs');
const path = require('path');
const CDP_PORT = 18800;

const outDir = process.argv[2] || path.join(__dirname, 'kola_multi_agent', 'content', 'images');
fs.mkdirSync(outDir, { recursive: true });

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => { try { resolve(JSON.parse(data)); } catch(e) { reject(e); } });
      res.on('error', reject);
    }).on('error', reject);
  });
}

function cdpSend(ws, method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = Math.floor(Math.random() * 1e9);
    const timer = setTimeout(() => reject(new Error('CDP timeout')), 30000);
    const handler = (evt) => {
      const msg = JSON.parse(evt.data);
      if (msg.id === id) {
        clearTimeout(timer);
        ws.removeEventListener('message', handler);
        if (msg.error) reject(new Error(msg.error.message));
        else resolve(msg.result);
      }
    };
    ws.addEventListener('message', handler);
    ws.send(JSON.stringify({ id, method, params }));
  });
}

async function main() {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  
  // Find the beautiful-people iframe
  let iframe = targets.find(t => 
    t.type === 'iframe' && t.url && t.url.includes('beautiful-people')
  );
  
  if (!iframe) {
    console.log('Available targets:');
    targets.forEach(t => console.log(`  ${t.type}: ${t.url?.substring(0, 100)}`));
    console.error('ERROR: beautiful-people iframe not found');
    process.exit(1);
  }
  
  console.log('Found iframe:', iframe.url.substring(0, 80));
  
  const ws = new WebSocket(iframe.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.addEventListener('open', resolve);
    setTimeout(() => reject(new Error('WS open timeout')), 10000);
  });
  
  // Find all image elements in the output/result area
  // beautiful-people stores generated images as <img> with blob: or data: src
  const evalResult = await cdpSend(ws, 'Runtime.evaluate', {
    expression: `
      (function() {
        // Look for generated image elements
        const imgs = document.querySelectorAll('img');
        const results = [];
        for (const img of imgs) {
          const src = img.src || '';
          const w = img.naturalWidth || img.width || 0;
          const h = img.naturalHeight || img.height || 0;
          // Only large images (generated ones, not icons)
          if (w >= 200 && h >= 200) {
            results.push({ src: src.substring(0, 200), w, h, alt: (img.alt || '').substring(0, 50) });
          }
        }
        return JSON.stringify(results);
      })()
    `,
    returnByValue: true
  });
  
  const imgInfo = JSON.parse(evalResult.result.value);
  console.log(`Found ${imgInfo.length} generated images`);
  
  if (imgInfo.length === 0) {
    // Try getting images via canvas/blob conversion
    console.log('Trying canvas extraction...');
  }
  
  // Extract each image by drawing to canvas and getting dataURL
  const extractResult = await cdpSend(ws, 'Runtime.evaluate', {
    expression: `
      (async function() {
        const imgs = document.querySelectorAll('img');
        const results = [];
        for (const img of imgs) {
          const w = img.naturalWidth || img.width || 0;
          const h = img.naturalHeight || img.height || 0;
          if (w >= 200 && h >= 200) {
            try {
              const canvas = document.createElement('canvas');
              canvas.width = w;
              canvas.height = h;
              const ctx = canvas.getContext('2d');
              ctx.drawImage(img, 0, 0);
              const dataUrl = canvas.toDataURL('image/png');
              results.push(dataUrl);
            } catch(e) {
              // CORS - try fetch
              try {
                const resp = await fetch(img.src);
                const blob = await resp.blob();
                const reader = new FileReader();
                const dataUrl = await new Promise((res, rej) => {
                  reader.onload = () => res(reader.result);
                  reader.onerror = rej;
                  reader.readAsDataURL(blob);
                });
                results.push(dataUrl);
              } catch(e2) {
                results.push('ERROR:' + e.message + '|' + e2.message);
              }
            }
          }
        }
        return JSON.stringify(results.length);
      })()
    `,
    returnByValue: true,
    awaitPromise: true
  });
  
  const imgCount = parseInt(extractResult.result.value);
  console.log(`Extractable images: ${imgCount}`);
  
  // Extract one at a time to avoid message size limits
  const ts = new Date().toISOString().replace(/[-:T]/g, '').substring(0, 15);
  let saved = 0;
  
  for (let i = 0; i < imgCount; i++) {
    try {
      const r = await cdpSend(ws, 'Runtime.evaluate', {
        expression: `
          (async function() {
            const imgs = document.querySelectorAll('img');
            const bigImgs = [];
            for (const img of imgs) {
              const w = img.naturalWidth || img.width || 0;
              const h = img.naturalHeight || img.height || 0;
              if (w >= 200 && h >= 200) bigImgs.push(img);
            }
            const img = bigImgs[${i}];
            if (!img) return '';
            try {
              const canvas = document.createElement('canvas');
              canvas.width = img.naturalWidth;
              canvas.height = img.naturalHeight;
              canvas.getContext('2d').drawImage(img, 0, 0);
              return canvas.toDataURL('image/png');
            } catch(e) {
              const resp = await fetch(img.src);
              const blob = await resp.blob();
              const reader = new FileReader();
              return await new Promise((res) => {
                reader.onload = () => res(reader.result);
                reader.onerror = () => res('');
                reader.readAsDataURL(blob);
              });
            }
          })()
        `,
        returnByValue: true,
        awaitPromise: true
      });
      
      const dataUrl = r.result.value;
      if (!dataUrl || dataUrl.startsWith('ERROR') || dataUrl.length < 100) {
        console.log(`  [${i+1}] skip — no data`);
        continue;
      }
      
      const base64 = dataUrl.replace(/^data:image\/\w+;base64,/, '');
      const ext = dataUrl.includes('image/jpeg') ? '.jpg' : '.png';
      const fileName = `${ts}-car-${String(i+1).padStart(2,'0')}${ext}`;
      const filePath = path.join(outDir, fileName);
      fs.writeFileSync(filePath, Buffer.from(base64, 'base64'));
      console.log(`  [${i+1}] saved: ${fileName} (${Math.round(base64.length * 0.75 / 1024)} KB)`);
      saved++;
    } catch(e) {
      console.log(`  [${i+1}] error: ${e.message}`);
    }
  }
  
  console.log(`\nDone: ${saved}/${imgCount} images saved to ${outDir}`);
  ws.close();
}

main().catch(e => { console.error('Fatal:', e.message); process.exit(1); });
