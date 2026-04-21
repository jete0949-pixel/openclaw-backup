/**
 * beautiful-download.js
 * Download the ACTUAL generated image(s) from beautiful-people via CDP.
 * Instead of screenshotting the page, this extracts the real image data
 * from the canvas/img elements inside the Perchance iframe.
 * Includes quality check via Gemini vision — rejects distorted/blurry images.
 *
 * Usage: node beautiful-download.js [outputDir] [promptText]
 *   outputDir  - where to save (default: media\generated\YYYY-MM-DD)
 *   promptText - used for filename (default: "generated-image")
 *
 * Output: prints "OK: <path>" for each saved image, "SKIP: <path>" for rejected, or "ERROR: ..." on failure.
 */
const http = require('http');
const fs = require('fs');
const path = require('path');
const { spawnSync } = require('child_process');

const CDP_PORT = 18800;

const promptText = process.argv[3] || process.argv[2] || 'generated-image';
const outBaseDir = process.argv[4] || path.join(__dirname, 'kola_multi_agent', 'content', 'images');

function sanitizeName(input) {
  return (input || 'image')
    .replace(/[<>:"/\\|?*\u0000-\u001F]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 120) || 'image';
}

function ts() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
}

function dayFolder() {
  const d = new Date();
  const p = (n) => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`;
}

/**
 * Run image-quality-check.js on a saved file.
 * Returns true if image passes quality check (or if check fails/unavailable).
 */
function qualityCheck(filePath) {
  const checkScript = path.join(__dirname, 'image-quality-check.js');
  if (!fs.existsSync(checkScript)) {
    console.log('WARN: image-quality-check.js not found, skipping quality check');
    return true; // No checker → pass by default
  }
  try {
    const res = spawnSync(process.execPath, [checkScript, filePath], {
      encoding: 'utf8',
      timeout: 20000, // 20s max per image
      cwd: __dirname
    });
    const output = `${res.stdout || ''}\n${res.stderr || ''}`;
    // Check if FAIL was printed for this file
    if (output.includes(`FAIL: ${filePath}`)) {
      const failMatch = output.match(new RegExp(`FAIL: .+? — (.+)`));
      const reason = failMatch ? failMatch[1].trim() : 'quality check failed';
      return reason; // Return string = failure reason
    }
    return true; // PASS or any error → accept image
  } catch (e) {
    console.log(`WARN: quality check error: ${e.message}, defaulting to PASS`);
    return true;
  }
}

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
    const id = Math.random() * 1e9 | 0;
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

  // Find ALL image-generation embed iframes (the real AI image is #resultImgEl in one of them)
  const embedTargets = targets.filter(t =>
    t.url && t.url.includes('image-generation.perchance.org/embed') && t.type === 'iframe'
  );

  // Fallback: beautiful-people iframe (has canvas, lower quality)
  let bpTarget = targets.find(t =>
    t.url && t.url.includes('beautiful-people') && t.type === 'iframe'
  );

  if (embedTargets.length === 0 && !bpTarget) {
    console.error('ERROR: No Perchance iframe found. Navigate to beautiful-people first.');
    process.exit(1);
  }

  // Try each embed iframe to find the one with #resultImgEl
  const allTargets = [...embedTargets, ...(bpTarget ? [bpTarget] : [])];

  // Extract expression — searches for #resultImgEl first (the real AI image)
  const extractExpr = `
    (async function() {
      const images = [];

      // Priority 1: #resultImgEl — the REAL AI-generated image
      const resultImg = document.getElementById('resultImgEl');
      if (resultImg && resultImg.src && resultImg.src.startsWith('data:image') && resultImg.src.length > 1000) {
        images.push({ data: resultImg.src, w: resultImg.naturalWidth, h: resultImg.naturalHeight });
      }

      // Priority 2: Any img inside #outputEl
      if (images.length === 0) {
        const outputEl = document.getElementById('outputEl');
        if (outputEl) {
          outputEl.querySelectorAll('img').forEach(img => {
            if (img.src && img.naturalWidth > 100) {
              if (img.src.startsWith('data:image') && img.src.length > 1000) {
                images.push({ data: img.src, w: img.naturalWidth, h: img.naturalHeight });
              } else if (img.src.startsWith('blob:')) {
                // Will handle blob below
              }
            }
          });
        }
      }

      // Priority 3: Any data URL img or blob img on page
      if (images.length === 0) {
        const allImgs = document.querySelectorAll('img');
        for (const img of allImgs) {
          if (img.naturalWidth >= 256 && img.naturalHeight >= 256) {
            if (img.src.startsWith('data:image') && img.src.length > 5000) {
              images.push({ data: img.src, w: img.naturalWidth, h: img.naturalHeight });
            } else if (img.src.startsWith('blob:')) {
              try {
                const resp = await fetch(img.src);
                const blob = await resp.blob();
                const dataUrl = await new Promise((res, rej) => {
                  const r = new FileReader();
                  r.onload = () => res(r.result);
                  r.onerror = rej;
                  r.readAsDataURL(blob);
                });
                if (dataUrl.length > 5000) {
                  images.push({ data: dataUrl, w: img.naturalWidth, h: img.naturalHeight });
                }
              } catch(e) {}
            }
          }
        }
      }

      if (images.length === 0) return JSON.stringify({ error: 'no generated images found' });

      // Return ALL found images (not just one)
      return JSON.stringify({ count: images.length, images: images });
    })()
  `;

  // Collect images from ALL iframes (Perchance generates multiple images in separate embed iframes)
  const allImages = [];

  for (const target of allTargets) {
    try {
      const ws = new WebSocket(target.webSocketDebuggerUrl);
      await new Promise((resolve, reject) => {
        ws.addEventListener('open', resolve);
        ws.addEventListener('error', () => reject(new Error('WS error')));
        setTimeout(() => reject(new Error('WS timeout')), 5000);
      });

      const result = await cdpSend(ws, 'Runtime.evaluate', {
        expression: extractExpr,
        returnByValue: true,
        awaitPromise: true,
      });
      ws.close();

      const val = result && result.result && result.result.value;
      if (!val) continue;

      let candidate;
      try { candidate = JSON.parse(val); } catch(e) { continue; }

      if (candidate.error) continue;
      if (candidate.images && candidate.images.length > 0) {
        for (const img of candidate.images) {
          allImages.push(img);
        }
        console.log(`Found ${candidate.images.length} image(s) in: ${target.url.substring(0, 80)}`);
        // Do NOT break — continue scanning other iframes
      }
    } catch(e) {
      // Try next iframe
      continue;
    }
  }

  if (allImages.length === 0) {
    console.error('ERROR: no generated images found in any iframe');
    process.exit(1);
  }

  console.log(`Total images found: ${allImages.length}`);
  const parsed = { count: allImages.length, images: allImages };

  // Save images to disk (flat — no date subfolder, so Python agents can find them)
  const outDir = outBaseDir;
  fs.mkdirSync(outDir, { recursive: true });

  const safeName = sanitizeName(promptText);
  const savedPaths = [];

  for (let i = 0; i < parsed.images.length; i++) {
    const img = parsed.images[i];

    if (img.data) {
      // data URL → binary file
      const match = img.data.match(/^data:image\/(png|jpeg|jpg|webp);base64,(.+)$/);
      if (!match) {
        console.error('ERROR: unrecognized data URL format');
        continue;
      }
      const ext = match[1] === 'jpeg' ? 'jpg' : match[1];
      const buf = Buffer.from(match[2], 'base64');
      const suffix = parsed.images.length > 1 ? `-${i + 1}` : '';
      const fileName = `${ts()}${suffix}-${safeName}.${ext}`;
      const outPath = path.join(outDir, fileName);
      fs.writeFileSync(outPath, buf);

      // Quality check — reject bad images
      const qc = qualityCheck(outPath);
      if (qc !== true) {
        console.log(`SKIP: ${outPath} — ${qc}`);
        try { fs.unlinkSync(outPath); } catch(e) {}
        continue;
      }

      savedPaths.push(outPath);
      console.log(`OK: ${outPath} (${img.w}x${img.h}, ${(buf.length / 1024).toFixed(0)}KB)`);
    } else if (img.url) {
      // External URL — download via http/https
      const https = img.url.startsWith('https') ? require('https') : http;
      const buf = await new Promise((resolve, reject) => {
        https.get(img.url, (res) => {
          const chunks = [];
          res.on('data', c => chunks.push(c));
          res.on('end', () => resolve(Buffer.concat(chunks)));
          res.on('error', reject);
        }).on('error', reject);
      });
      const ext = img.url.match(/\.(png|jpg|jpeg|webp)/)?.[1] || 'png';
      const suffix = parsed.images.length > 1 ? `-${i + 1}` : '';
      const fileName = `${ts()}${suffix}-${safeName}.${ext}`;
      const outPath = path.join(outDir, fileName);
      fs.writeFileSync(outPath, buf);

      // Quality check — reject bad images
      const qc = qualityCheck(outPath);
      if (qc !== true) {
        console.log(`SKIP: ${outPath} — ${qc}`);
        try { fs.unlinkSync(outPath); } catch(e) {}
        continue;
      }

      savedPaths.push(outPath);
      console.log(`OK: ${outPath} (${img.w}x${img.h}, ${(buf.length / 1024).toFixed(0)}KB)`);
    }
  }

  if (savedPaths.length === 0) {
    console.error('ERROR: no images saved');
    process.exit(1);
  }
}

main().catch(err => { console.error('FATAL:', err.message); process.exit(1); });
