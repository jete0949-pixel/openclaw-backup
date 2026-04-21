/**
 * beautiful-generate.js
 * Inject prompt + click style button atomically via CDP (no race condition)
 * Usage: node beautiful-generate.js "your prompt" "StyleName"
 *
 * Available styles:
 *   Bright, Pony, Anime, Swag, PostApoc, Magic, Action, HD, Steam, Place,
 *   Fey, Novel, Pokemon, Tech, Warrior, Psych, Item, Cafe, Anthro,
 *   Dreamlike, Haunted, Kawaii, History, Best, Schematic, Music, Model, Icon
 *   (avoid NSFW, NSFWAnime, NSFWAnthro)
 */
const http = require('http');
const CDP_PORT = 18800;
const BEAUTIFUL_URL = 'https://perchance.org/beautiful-people';
const userPrompt = process.argv[2] || '';
const styleName  = process.argv[3] || 'Bright';

if (!userPrompt) {
  console.error('Usage: node beautiful-generate.js "your prompt" "StyleName"');
  process.exit(1);
}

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

function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

function findBeautifulIframe(targets) {
  // Filter specifically for beautiful-people iframe (not ai-text-to-image-generator)
  let iframeTarget = targets.find(t =>
    t.url && t.url.includes('beautiful-people') && t.type === 'iframe'
  );

  // Fallback: any perchance iframe if beautiful-people not found by name
  if (!iframeTarget) {
    iframeTarget = targets.find(t =>
      t.url && t.url.includes('perchance.org') && t.type === 'iframe' &&
      !t.url.includes('ai-text-to-image-generator')
    );
  }

  return iframeTarget || null;
}

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    let settled = false;
    const safeClose = () => {
      try {
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
          ws.close();
        }
      } catch (e) {
        // Ignore close errors.
      }
    };
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      safeClose();
      reject(new Error('CDP timeout'));
    }, 10000);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id: 1, method: 'Runtime.evaluate', params: { expression, returnByValue: true } }));
    });
    ws.addEventListener('message', (evt) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      safeClose();
      const msg = JSON.parse(evt.data);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
    });
    ws.addEventListener('error', (e) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      safeClose();
      reject(e);
    });
  });
}

function cdpSend(wsUrl, method, params = {}, timeoutMs = 15000) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const id = 1;
    let settled = false;
    const safeClose = () => {
      try {
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
          ws.close();
        }
      } catch (e) {
        // Ignore close errors.
      }
    };
    const timer = setTimeout(() => {
      if (settled) return;
      settled = true;
      safeClose();
      reject(new Error('CDP timeout'));
    }, timeoutMs);
    ws.addEventListener('open', () => {
      ws.send(JSON.stringify({ id, method, params }));
    });
    ws.addEventListener('message', (evt) => {
      const msg = JSON.parse(evt.data);
      if (msg.id !== id) return;
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      safeClose();
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result || {});
    });
    ws.addEventListener('error', (e) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      safeClose();
      reject(e);
    });
  });
}

async function ensureBeautifulIframe() {
  let targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  let iframeTarget = findBeautifulIframe(targets);
  if (iframeTarget) return iframeTarget;

  // First try opening a dedicated target directly to beautiful-people.
  try {
    await httpGet(`http://127.0.0.1:${CDP_PORT}/json/new?${encodeURIComponent(BEAUTIFUL_URL)}`);
  } catch (e) {
    // Some Chrome builds may reject /json/new; fallback below handles navigation via CDP.
  }

  for (let i = 0; i < 8; i++) {
    await sleep(800);
    targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
    iframeTarget = findBeautifulIframe(targets);
    if (iframeTarget) return iframeTarget;
  }

  // Fallback: navigate an existing page target to beautiful-people.
  const pageTarget = targets.find(t => t.type === 'page' && t.webSocketDebuggerUrl);
  if (pageTarget) {
    try {
      await cdpSend(pageTarget.webSocketDebuggerUrl, 'Page.enable', {});
      await cdpSend(pageTarget.webSocketDebuggerUrl, 'Page.navigate', { url: BEAUTIFUL_URL });
    } catch (e) {
      // Ignore and continue to final scan/error report.
    }
  }

  for (let i = 0; i < 12; i++) {
    await sleep(1000);
    targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
    iframeTarget = findBeautifulIframe(targets);
    if (iframeTarget) return iframeTarget;
  }

  return null;
}

async function main() {
  const iframeTarget = await ensureBeautifulIframe();

  if (!iframeTarget) {
    const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
    const allUrls = targets.map(t => `${t.type}: ${t.url}`).join('\n');
    console.error('ERROR: No beautiful-people iframe found after auto-navigation.\nTargets:\n' + allUrls);
    process.exit(1);
  }

  const expr = `
    (function() {
      const userPrompt = ${JSON.stringify(userPrompt)};
      const nativeSetter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;

      // 1. Set prompt on the CORRECT textarea: #promptControllerTextarea
      //    This is the one the generate function actually reads
      const promptTA = document.getElementById('promptControllerTextarea');
      if (!promptTA) return 'ERROR: no #promptControllerTextarea found';
      nativeSetter.call(promptTA, userPrompt);
      promptTA.dispatchEvent(new Event('input', { bubbles: true }));
      promptTA.dispatchEvent(new Event('change', { bubbles: true }));

      // 1.1 Also set the storyprompt textarea (display)
      const storyTA = document.getElementById('storypromptControllerTextarea');
      if (storyTA) {
        nativeSetter.call(storyTA, userPrompt);
        storyTA.dispatchEvent(new Event('input', { bubbles: true }));
        storyTA.dispatchEvent(new Event('change', { bubbles: true }));
      }

      // 1.2 Override the global 'prompt' variable that the generate function reads
      try { window.prompt = userPrompt; } catch(e) {}

      // 2. Find and click the style button to trigger generation
      const styleName = ${JSON.stringify(styleName)};
      const allBtns = Array.from(document.querySelectorAll('button'));
      const styleBtn = allBtns.find(b => b.textContent.trim() === styleName);
      if (!styleBtn) {
        const available = allBtns.map(b => b.textContent.trim()).filter(t => t && !t.startsWith('Library') && !t.startsWith('Custom') && !t.startsWith('Customize')).join(', ');
        return 'ERROR: style "' + styleName + '" not found. Available: ' + available;
      }
      styleBtn.click();

      return 'OK: prompt="' + ${JSON.stringify(userPrompt)}.substring(0,60) + '" style="' + styleName + '"';
    })()
  `;

  const result = await cdpEval(iframeTarget.webSocketDebuggerUrl, expr);
  const val = result && result.result && result.result.value;
  console.log(val);
  if (val && val.startsWith('OK')) {
    process.exit(0);
  } else {
    process.exit(1);
  }
}

main().catch(err => { console.error('FATAL:', err.message); process.exit(1); });
