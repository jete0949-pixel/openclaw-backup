/**
 * extract-canvas-image.js
 * Extract the actual AI-generated image from the beautiful-people canvas element
 * via CDP, then save as a high-quality PNG file.
 *
 * Usage: node extract-canvas-image.js [outputPath]
 *   outputPath defaults to workspace/extracted-image.png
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

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => { ws.close(); reject(new Error('CDP timeout')); }, 30000);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({
        id: 1,
        method: 'Runtime.evaluate',
        params: { expression, returnByValue: true }
      }));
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
    console.error('ERROR: No beautiful-people iframe found');
    process.exit(1);
  }

  // Extract canvas content as base64 PNG data URL
  const expr = `
    (function() {
      const container = document.getElementById('output-container');
      if (!container) return JSON.stringify({ error: 'no #output-container' });

      const canvas = container.querySelector('canvas');
      if (!canvas) return JSON.stringify({ error: 'no canvas in #output-container' });

      if (canvas.width < 100 || canvas.height < 100) {
        return JSON.stringify({ error: 'canvas too small: ' + canvas.width + 'x' + canvas.height });
      }

      // Get the canvas content as PNG data URL
      const dataUrl = canvas.toDataURL('image/png');
      return JSON.stringify({
        ok: true,
        width: canvas.width,
        height: canvas.height,
        dataLength: dataUrl.length,
        data: dataUrl
      });
    })()
  `;

  console.log('Extracting canvas image from #output-container...');
  const result = await cdpEval(iframeTarget.webSocketDebuggerUrl, expr);
  const val = result && result.result && result.result.value;

  if (!val) {
    console.error('ERROR: No response from CDP');
    process.exit(1);
  }

  const parsed = JSON.parse(val);
  if (parsed.error) {
    console.error('ERROR:', parsed.error);
    process.exit(1);
  }

  console.log(`Canvas size: ${parsed.width}x${parsed.height}`);
  console.log(`Data URL length: ${parsed.dataLength}`);

  // Strip data:image/png;base64, prefix and decode
  const base64Data = parsed.data.replace(/^data:image\/png;base64,/, '');
  const buffer = Buffer.from(base64Data, 'base64');

  // Ensure output directory exists
  const outDir = path.dirname(outputPath);
  if (!fs.existsSync(outDir)) {
    fs.mkdirSync(outDir, { recursive: true });
  }

  fs.writeFileSync(outputPath, buffer);
  const sizeKB = Math.round(buffer.length / 1024);
  console.log(`Saved: ${outputPath} (${sizeKB} KB)`);
}

main().catch(e => { console.error('FATAL:', e.message); process.exit(1); });
