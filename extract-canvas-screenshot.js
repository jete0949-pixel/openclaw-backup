/**
 * extract-canvas-screenshot.js
 * Use CDP to screenshot ONLY the canvas element inside #output-container
 * in the beautiful-people iframe. This bypasses canvas taint restrictions.
 *
 * Usage: node extract-canvas-screenshot.js [outputPath]
 */
const http = require('http');
const fs = require('fs');
const path = require('path');
const CDP_PORT = 18800;

const outputPath = process.argv[2] || path.join(__dirname, 'extracted-image.png');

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

function cdpSend(ws, method, params = {}) {
  return new Promise((resolve, reject) => {
    const id = Math.random() * 1e9 | 0;
    const timer = setTimeout(() => reject(new Error('CDP timeout: ' + method)), 30000);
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

function connectWS(wsUrl) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => { ws.close(); reject(new Error('WS timeout')); }, 10000);
    ws.addEventListener('open', () => { clearTimeout(timer); resolve(ws); });
    ws.addEventListener('error', (e) => { clearTimeout(timer); reject(e); });
  });
}

async function main() {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);

  // Find the main page (not iframe) for screenshot
  const pageTarget = targets.find(t => t.type === 'page');
  if (!pageTarget) {
    console.error('ERROR: No page target found');
    process.exit(1);
  }

  // Find beautiful-people iframe for DOM queries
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
    console.error('ERROR: No beautiful-people iframe found');
    process.exit(1);
  }

  // Step 1: Get the canvas bounding rect from the iframe context
  const iframeWs = await connectWS(iframeTarget.webSocketDebuggerUrl);
  const rectResult = await cdpSend(iframeWs, 'Runtime.evaluate', {
    expression: `
      (function() {
        const container = document.getElementById('output-container');
        if (!container) return JSON.stringify({ error: 'no #output-container' });
        const canvas = container.querySelector('canvas');
        if (!canvas) return JSON.stringify({ error: 'no canvas' });
        const rect = canvas.getBoundingClientRect();
        return JSON.stringify({
          x: rect.x, y: rect.y, width: rect.width, height: rect.height,
          canvasWidth: canvas.width, canvasHeight: canvas.height
        });
      })()
    `,
    returnByValue: true
  });
  iframeWs.close();

  const rectVal = rectResult && rectResult.result && rectResult.result.value;
  const rect = JSON.parse(rectVal);
  if (rect.error) {
    console.error('ERROR:', rect.error);
    process.exit(1);
  }

  console.log(`Canvas rect in iframe: x=${rect.x}, y=${rect.y}, w=${rect.width}, h=${rect.height}`);
  console.log(`Canvas internal size: ${rect.canvasWidth}x${rect.canvasHeight}`);

  // Step 2: Get the iframe element position in the main page
  const pageWs = await connectWS(pageTarget.webSocketDebuggerUrl);
  const iframeRectResult = await cdpSend(pageWs, 'Runtime.evaluate', {
    expression: `
      (function() {
        const iframe = document.getElementById('outputIframeEl');
        if (!iframe) return JSON.stringify({ error: 'no #outputIframeEl' });
        const rect = iframe.getBoundingClientRect();
        return JSON.stringify({ x: rect.x, y: rect.y, width: rect.width, height: rect.height });
      })()
    `,
    returnByValue: true
  });

  const iframeRectVal = iframeRectResult && iframeRectResult.result && iframeRectResult.result.value;
  const iframeRect = JSON.parse(iframeRectVal);
  if (iframeRect.error) {
    console.error('ERROR:', iframeRect.error);
    process.exit(1);
  }

  console.log(`Iframe rect in page: x=${iframeRect.x}, y=${iframeRect.y}, w=${iframeRect.width}, h=${iframeRect.height}`);

  // Step 3: Calculate absolute clip coordinates
  const clipX = iframeRect.x + rect.x;
  const clipY = iframeRect.y + rect.y;
  const clipW = rect.width;
  const clipH = rect.height;

  console.log(`Clip area: x=${clipX}, y=${clipY}, w=${clipW}, h=${clipH}`);

  // Step 4: Take a clipped screenshot of just the canvas area
  // Use devicePixelRatio for high-quality capture
  const dprResult = await cdpSend(pageWs, 'Runtime.evaluate', {
    expression: 'window.devicePixelRatio || 1',
    returnByValue: true
  });
  const dpr = dprResult.result.value;
  console.log(`Device pixel ratio: ${dpr}`);

  const screenshot = await cdpSend(pageWs, 'Page.captureScreenshot', {
    format: 'png',
    clip: {
      x: clipX,
      y: clipY,
      width: clipW,
      height: clipH,
      scale: 1
    }
  });
  pageWs.close();

  if (!screenshot || !screenshot.data) {
    console.error('ERROR: Screenshot capture failed');
    process.exit(1);
  }

  // Save the image
  const buffer = Buffer.from(screenshot.data, 'base64');
  const outDir = path.dirname(outputPath);
  if (!fs.existsSync(outDir)) {
    fs.mkdirSync(outDir, { recursive: true });
  }
  fs.writeFileSync(outputPath, buffer);
  const sizeKB = Math.round(buffer.length / 1024);
  console.log(`Saved: ${outputPath} (${sizeKB} KB, ${Math.round(clipW)}x${Math.round(clipH)})`);
}

main().catch(e => { console.error('FATAL:', e.message); process.exit(1); });
