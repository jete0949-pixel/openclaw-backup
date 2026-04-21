/**
 * download-all-images.js
 * Download all 6 AI-generated images from beautiful-people embed iframes.
 * Each embed iframe has <img id="resultImgEl"> with data:image/jpeg;base64,... src.
 *
 * Usage: node download-all-images.js [outputDir]
 *   outputDir defaults to kola_multi_agent/content/images/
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
      clearTimeout(timer); ws.close();
      const msg = JSON.parse(evt.data);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
    });
    ws.addEventListener('error', (e) => { clearTimeout(timer); reject(e); });
  });
}

async function main() {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);

  // Find all image-generation embed iframes
  const embedIframes = targets.filter(t =>
    t.url && t.url.includes('image-generation.perchance.org/embed') && t.type === 'iframe'
  );

  if (embedIframes.length === 0) {
    console.error('ERROR: No image-generation embed iframes found');
    process.exit(1);
  }

  console.log(`Found ${embedIframes.length} image embed iframes`);

  // Ensure output directory exists
  if (!fs.existsSync(outputDir)) {
    fs.mkdirSync(outputDir, { recursive: true });
  }

  const savedFiles = [];
  const MAX_RETRIES = 6;       // retry up to 6 times per iframe
  const RETRY_DELAY_MS = 5000; // 5s between retries

  for (let i = 0; i < embedIframes.length; i++) {
    console.log(`\nImage ${i + 1}/${embedIframes.length}:`);

    let parsed = null;

    for (let attempt = 1; attempt <= MAX_RETRIES; attempt++) {
      try {
        // Extract the data URL from resultImgEl (or any large <img>)
        const result = await cdpEval(embedIframes[i].webSocketDebuggerUrl, `
          (function() {
            // Primary: check #resultImgEl
            let img = document.getElementById('resultImgEl');
            // Fallback: find any <img> with a large data: or blob: src
            if (!img || !img.src || img.src.length < 100) {
              const allImgs = Array.from(document.querySelectorAll('img'));
              img = allImgs.find(el => el.src && el.src.length > 1000 && (el.src.startsWith('data:') || el.src.startsWith('blob:')));
            }
            if (!img) return JSON.stringify({ error: 'no resultImgEl', attempt: ${attempt} });
            if (!img.src || img.src.length < 100) return JSON.stringify({ error: 'no image data, src length: ' + (img.src||'').length, attempt: ${attempt} });
            return JSON.stringify({
              ok: true,
              src: img.src,
              naturalWidth: img.naturalWidth,
              naturalHeight: img.naturalHeight
            });
          })()
        `);

        const val = result && result.result && result.result.value;
        if (!val) { console.log(`  Attempt ${attempt}/${MAX_RETRIES}: No response`); } 
        else {
          parsed = JSON.parse(val);
          if (parsed.ok) break; // success
          console.log(`  Attempt ${attempt}/${MAX_RETRIES}: ${parsed.error}`);
          parsed = null;
        }
      } catch (e) {
        console.log(`  Attempt ${attempt}/${MAX_RETRIES}: Error: ${e.message}`);
      }

      // Wait before retry (except last attempt)
      if (attempt < MAX_RETRIES) {
        await new Promise(r => setTimeout(r, RETRY_DELAY_MS));
      }
    }

    if (!parsed || !parsed.ok) { console.log('  FAILED after all retries'); continue; }

    try {
      console.log(`  Size: ${parsed.naturalWidth}x${parsed.naturalHeight}`);

      // Parse the data URL
      const dataUrl = parsed.src;
      const match = dataUrl.match(/^data:image\/(jpeg|png|webp);base64,(.+)$/);
      if (!match) {
        console.log('  Error: not a valid data URL');
        continue;
      }

      const ext = match[1] === 'jpeg' ? 'jpg' : match[1];
      const base64Data = match[2];
      const buffer = Buffer.from(base64Data, 'base64');

      const filename = `ai-image-${String(i + 1).padStart(2, '0')}.${ext}`;
      const filepath = path.join(outputDir, filename);
      fs.writeFileSync(filepath, buffer);

      const sizeKB = Math.round(buffer.length / 1024);
      console.log(`  Saved: ${filename} (${sizeKB} KB, ${parsed.naturalWidth}x${parsed.naturalHeight})`);
      savedFiles.push(filepath);

    } catch (e) {
      console.error(`  Error: ${e.message}`);
    }
  }

  console.log(`\nDone! ${savedFiles.length}/${embedIframes.length} images saved to ${outputDir}`);
  console.log(JSON.stringify({ saved: savedFiles, count: savedFiles.length }));
}

main().catch(e => { console.error('FATAL:', e.message); process.exit(1); });
