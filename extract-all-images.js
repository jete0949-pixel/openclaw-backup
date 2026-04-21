/**
 * extract-all-images.js
 * Extract all 6 AI-generated images from beautiful-people canvas.
 * Strategy: Take clipped screenshot of the canvas, then use the grid layout
 * to crop individual images via a second CDP canvas operation on the main page.
 *
 * Usage: node extract-all-images.js [outputDir]
 *   outputDir defaults to content/images/
 */
const http = require('http');
const fs = require('fs');
const path = require('path');
const CDP_PORT = 18800;

const outputDir = process.argv[2] ||
  path.join(__dirname, '..', 'workspace', 'kola_multi_agent', 'content', 'images');

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, res => {
      let d = ''; res.on('data', c => d += c);
      res.on('end', () => { try { resolve(JSON.parse(d)); } catch (e) { reject(e); } });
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
  const pageTarget = targets.find(t => t.type === 'page');
  let iframeTarget = targets.find(t =>
    t.url && t.url.includes('beautiful-people') && t.type === 'iframe'
  );
  if (!iframeTarget) {
    iframeTarget = targets.find(t =>
      t.url && t.url.includes('perchance.org') && t.type === 'iframe' &&
      !t.url.includes('ai-text-to-image-generator')
    );
  }
  if (!pageTarget || !iframeTarget) {
    console.error('ERROR: page or iframe not found');
    process.exit(1);
  }

  // Step 1: Get grid layout info from the iframe
  const iframeWs = await connectWS(iframeTarget.webSocketDebuggerUrl);
  const layoutResult = await cdpSend(iframeWs, 'Runtime.evaluate', {
    expression: `
      (function() {
        const container = document.getElementById('output-container');
        if (!container) return JSON.stringify({ error: 'no output-container' });
        const canvas = container.querySelector('canvas');
        if (!canvas) return JSON.stringify({ error: 'no canvas' });

        // Find all clickable image areas / gallery items
        // beautiful-people draws images on canvas in a grid
        // Check for galleryCustomButtonClickHandlers or image click areas
        const numImages = window.amountofimages || 6;

        // Get canvas position relative to viewport
        const canvasRect = canvas.getBoundingClientRect();

        return JSON.stringify({
          canvasRect: { x: canvasRect.x, y: canvasRect.y, w: canvasRect.width, h: canvasRect.height },
          canvasSize: { w: canvas.width, h: canvas.height },
          numImages: numImages
        });
      })()
    `,
    returnByValue: true
  });
  iframeWs.close();

  const layout = JSON.parse(layoutResult.result.value);
  if (layout.error) { console.error('ERROR:', layout.error); process.exit(1); }
  console.log('Layout:', JSON.stringify(layout, null, 2));

  // Step 2: Get iframe position in main page
  const pageWs = await connectWS(pageTarget.webSocketDebuggerUrl);
  const iframeRectResult = await cdpSend(pageWs, 'Runtime.evaluate', {
    expression: `
      (function() {
        const iframe = document.getElementById('outputIframeEl');
        if (!iframe) return JSON.stringify({ error: 'no outputIframeEl' });
        const rect = iframe.getBoundingClientRect();
        return JSON.stringify({ x: rect.x, y: rect.y, w: rect.width, h: rect.height });
      })()
    `,
    returnByValue: true
  });
  const iframeRect = JSON.parse(iframeRectResult.result.value);
  if (iframeRect.error) { console.error('ERROR:', iframeRect.error); process.exit(1); }
  console.log('Iframe rect:', JSON.stringify(iframeRect));

  // Step 3: Calculate grid positions
  // beautiful-people uses a 3-column x 2-row grid for 6 images
  const numImages = layout.numImages;
  const cols = 3;
  const rows = Math.ceil(numImages / cols);

  const canvasViewW = layout.canvasRect.w;
  const canvasViewH = layout.canvasRect.h;

  // Each cell size in viewport coords
  const cellW = canvasViewW / cols;
  const cellH = canvasViewH / rows;

  // Small padding/gap between images (estimate ~2px gap)
  const gap = 2;

  // Base position (iframe offset + canvas offset)
  const baseX = iframeRect.x + layout.canvasRect.x;
  const baseY = iframeRect.y + layout.canvasRect.y;

  // Ensure output dir exists
  if (!fs.existsSync(outputDir)) {
    fs.mkdirSync(outputDir, { recursive: true });
  }

  console.log(`\nExtracting ${numImages} images (${cols}x${rows} grid)...`);
  console.log(`Cell size: ${Math.round(cellW)}x${Math.round(cellH)} px`);
  console.log(`Output: ${outputDir}\n`);

  const savedFiles = [];

  for (let i = 0; i < numImages; i++) {
    const col = i % cols;
    const row = Math.floor(i / cols);

    const clipX = baseX + (col * cellW) + gap;
    const clipY = baseY + (row * cellH) + gap;
    const clipW = cellW - (gap * 2);
    const clipH = cellH - (gap * 2);

    console.log(`Image ${i + 1}/${numImages}: col=${col} row=${row} clip=(${Math.round(clipX)},${Math.round(clipY)},${Math.round(clipW)},${Math.round(clipH)})`);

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

    if (!screenshot || !screenshot.data) {
      console.error(`  FAILED to capture image ${i + 1}`);
      continue;
    }

    const buffer = Buffer.from(screenshot.data, 'base64');
    const filename = `ai-image-${String(i + 1).padStart(2, '0')}.png`;
    const filepath = path.join(outputDir, filename);
    fs.writeFileSync(filepath, buffer);
    const sizeKB = Math.round(buffer.length / 1024);
    console.log(`  Saved: ${filename} (${sizeKB} KB)`);
    savedFiles.push(filepath);
  }

  pageWs.close();

  console.log(`\nDone! ${savedFiles.length}/${numImages} images saved to ${outputDir}`);
  // Output file list as JSON for pipeline consumption
  console.log(JSON.stringify({ saved: savedFiles, count: savedFiles.length }));
}

main().catch(e => { console.error('FATAL:', e.message); process.exit(1); });
