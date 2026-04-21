// Wait N seconds then take CDP screenshot
const http = require('http');
const fs = require('fs');
const path = require('path');
const waitSec = parseInt(process.argv[2]) || 90;

console.log(`Waiting ${waitSec} seconds for generation...`);

setTimeout(async () => {
  try {
    const targets = await new Promise((resolve, reject) => {
      http.get('http://127.0.0.1:18800/json/list', res => {
        let d = ''; res.on('data', c => d += c);
        res.on('end', () => resolve(JSON.parse(d)));
      });
    });
    const page = targets.find(t => t.type === 'page');
    if (!page) { console.log('no page'); return; }

    const ws = new WebSocket(page.webSocketDebuggerUrl);
    ws.addEventListener('error', e => { console.error('WS error:', e.message); process.exit(1); });
    await new Promise((resolve, reject) => {
      ws.addEventListener('open', resolve);
      setTimeout(() => reject(new Error('WS timeout')), 5000);
    });

    const send = (method, params = {}) => new Promise((resolve, reject) => {
      const id = Math.random() * 1e9 | 0;
      const timer = setTimeout(() => reject(new Error('CDP timeout')), 30000);
      const handler = (evt) => {
        const msg = JSON.parse(evt.data);
        if (msg.id === id) { clearTimeout(timer); ws.removeEventListener('message', handler); resolve(msg.result); }
      };
      ws.addEventListener('message', handler);
      ws.send(JSON.stringify({ id, method, params }));
    });

    let result = null;
    let lastErr = null;
    for (let i = 1; i <= 3; i++) {
      try {
        result = await send('Page.captureScreenshot', { format: 'png' });
        break;
      } catch (e) {
        lastErr = e;
        console.log(`Screenshot attempt ${i}/3 failed: ${e.message}`);
      }
    }
    if (!result) throw lastErr || new Error('capture failed');

    const outFile = path.join(__dirname, 'screenshot.png');
    fs.writeFileSync(outFile, Buffer.from(result.data, 'base64'));
    console.log('Screenshot saved to', outFile);
    ws.close();
  } catch (e) {
    console.error('Error:', e.message);
    process.exit(1);
  }
}, waitSec * 1000);
