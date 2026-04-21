/**
 * extract-images-v2.js — Extract generated images from nested iframes via CDP
 * Each image lives in its own iframe: image-generation.perchance.org/embed
 * Usage: node extract-images-v2.js <outputDir>
 */
const http = require('http');
const fs = require('fs');
const path = require('path');
const CDP_PORT = 18800;

const outDir = process.argv[2] || path.join(__dirname, 'kola_multi_agent', 'content', 'images');
fs.mkdirSync(outDir, { recursive: true });

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, res => {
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
    const timer = setTimeout(() => reject(new Error('CDP timeout 30s')), 30000);
    const handler = evt => {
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

function connectWS(url) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(url);
    ws.addEventListener('open', () => resolve(ws));
    ws.addEventListener('error', e => reject(e));
    setTimeout(() => reject(new Error('WS timeout')), 10000);
  });
}

async function main() {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  
  // Find all image-generation embed iframes
  const embedIframes = targets.filter(t =>
    t.type === 'iframe' && t.url && t.url.includes('image-generation.perchance.org/embed')
  );
  
  console.log(`Found ${embedIframes.length} image embed iframes`);
  
  if (embedIframes.length === 0) {
    console.log('All targets:');
    targets.forEach(t => console.log(`  ${t.type}: ${t.url?.substring(0, 100)}`));
    process.exit(1);
  }
  
  const ts = new Date().toISOString().replace(/[-:]/g, '').replace('T', '-').substring(0, 15);
  let saved = 0;
  
  for (let i = 0; i < embedIframes.length; i++) {
    const target = embedIframes[i];
    console.log(`\n[${i+1}/${embedIframes.length}] Connecting to embed iframe...`);
    
    try {
      const ws = await connectWS(target.webSocketDebuggerUrl);
      
      // Find the image inside this embed iframe
      const result = await cdpSend(ws, 'Runtime.evaluate', {
        expression: `(async function() {
          // Look for img elements with substantial size
          const imgs = document.querySelectorAll('img');
          for (const img of imgs) {
            const w = img.naturalWidth || img.width || 0;
            const h = img.naturalHeight || img.height || 0;
            if (w >= 100 && h >= 100) {
              try {
                const canvas = document.createElement('canvas');
                canvas.width = img.naturalWidth || img.width;
                canvas.height = img.naturalHeight || img.height;
                canvas.getContext('2d').drawImage(img, 0, 0);
                return canvas.toDataURL('image/png');
              } catch(e) {
                // CORS — try fetch
                try {
                  const resp = await fetch(img.src);
                  const blob = await resp.blob();
                  return await new Promise(res => {
                    const reader = new FileReader();
                    reader.onload = () => res(reader.result);
                    reader.onerror = () => res('ERR_READ');
                    reader.readAsDataURL(blob);
                  });
                } catch(e2) {
                  return 'ERR_CORS:' + e.message;
                }
              }
            }
          }
          // Also check for canvas elements
          const canvases = document.querySelectorAll('canvas');
          for (const c of canvases) {
            if (c.width >= 100 && c.height >= 100) {
              try { return c.toDataURL('image/png'); } catch(e) {}
            }
          }
          // Check background images on divs
          const divs = document.querySelectorAll('div[style*="background"]');
          for (const d of divs) {
            const bg = d.style.backgroundImage;
            if (bg && bg.startsWith('url(')) {
              const url = bg.slice(4, -1).replace(/['"]/g, '');
              if (url.startsWith('blob:') || url.startsWith('data:')) {
                try {
                  const resp = await fetch(url);
                  const blob = await resp.blob();
                  return await new Promise(res => {
                    const reader = new FileReader();
                    reader.onload = () => res(reader.result);
                    reader.readAsDataURL(blob);
                  });
                } catch(e) {}
              }
            }
          }
          // Return debug info
          const imgCount = document.querySelectorAll('img').length;
          const canvasCount = document.querySelectorAll('canvas').length;
          const allCount = document.querySelectorAll('*').length;
          const bodySnippet = (document.body?.innerHTML || '').substring(0, 500);
          return 'NO_IMAGE:imgs=' + imgCount + ',canvas=' + canvasCount + ',total=' + allCount + ',body=' + bodySnippet;
        })()`,
        returnByValue: true,
        awaitPromise: true
      });
      
      const dataUrl = result.result.value || '';
      
      if (dataUrl.startsWith('data:image')) {
        const base64 = dataUrl.replace(/^data:image\/\w+;base64,/, '');
        const ext = dataUrl.includes('jpeg') ? '.jpg' : '.png';
        const fileName = `${ts}-car-${String(i + 1).padStart(2, '0')}${ext}`;
        const filePath = path.join(outDir, fileName);
        fs.writeFileSync(filePath, Buffer.from(base64, 'base64'));
        const sizeKB = Math.round(fs.statSync(filePath).size / 1024);
        console.log(`  SAVED: ${fileName} (${sizeKB} KB)`);
        saved++;
      } else {
        console.log(`  ${dataUrl.substring(0, 200)}`);
      }
      
      ws.close();
    } catch (e) {
      console.log(`  ERROR: ${e.message}`);
    }
  }
  
  console.log(`\n=== Done: ${saved}/${embedIframes.length} images saved to ${outDir} ===`);
}

main().catch(e => { console.error('Fatal:', e.message); process.exit(1); });
