const http = require('http');

const CDP_PORT = 18800;

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http
      .get(url, (res) => {
        let data = '';
        res.on('data', (chunk) => (data += chunk));
        res.on('end', () => {
          try {
            resolve(JSON.parse(data));
          } catch (e) {
            reject(e);
          }
        });
      })
      .on('error', reject);
  });
}

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => {
      ws.close();
      reject(new Error('CDP timeout'));
    }, 20000);

    ws.addEventListener('open', () => {
      ws.send(
        JSON.stringify({
          id: 1,
          method: 'Runtime.evaluate',
          params: { expression, returnByValue: true },
        })
      );
    });

    ws.addEventListener('message', (evt) => {
      clearTimeout(timer);
      ws.close();
      const msg = JSON.parse(evt.data);
      if (msg.error) reject(new Error(msg.error.message));
      else resolve(msg.result);
    });

    ws.addEventListener('error', (e) => {
      clearTimeout(timer);
      reject(e);
    });
  });
}

(async () => {
  const targets = await httpGet(`http://127.0.0.1:${CDP_PORT}/json/list`);
  const iframe = targets.find((t) => t.type === 'iframe' && t.url.includes('beautiful-people'));
  if (!iframe) {
    console.error('no beautiful iframe');
    process.exit(1);
  }

  const expr = `
    (function () {
      const urls = new Set();

      const addUrl = (u) => {
        if (!u) return;
        try {
          const x = String(u).trim();
          if (!x) return;
          if (/^(https?:|blob:|data:image)/i.test(x)) urls.add(x);
        } catch (e) {}
      };

      // direct image-like attributes
      document.querySelectorAll('img,source,video,a').forEach((el) => {
        addUrl(el.src);
        addUrl(el.href);
        addUrl(el.getAttribute('src'));
        addUrl(el.getAttribute('href'));
      });

      // CSS background images
      document.querySelectorAll('*').forEach((el) => {
        const bg = getComputedStyle(el).backgroundImage || '';
        const m = bg.match(/url\\((['\"]?)(.*?)\\1\\)/i);
        if (m && m[2]) addUrl(m[2]);
      });

      // Canvases
      const canvases = Array.from(document.querySelectorAll('canvas'));
      const canvasInfo = canvases.map((c, idx) => ({ idx, w: c.width, h: c.height }));

      // Heart-like elements by text or aria
      const heartEls = [];
      document.querySelectorAll('*').forEach((el) => {
        const txt = (el.innerText || el.textContent || '').trim();
        const aria = (el.getAttribute('aria-label') || '').trim();
        if (/❤|♥|heart|like|save/i.test((txt + ' ' + aria))) {
          heartEls.push({
            tag: el.tagName,
            txt: txt.slice(0, 80),
            aria: aria.slice(0, 80),
            cls: (el.className || '').toString().slice(0, 120),
          });
        }
      });

      return JSON.stringify({
        url: location.href,
        imgCount: document.querySelectorAll('img').length,
        canvasCount: canvases.length,
        canvasInfo: canvasInfo.slice(0, 30),
        heartCount: heartEls.length,
        heartEls: heartEls.slice(0, 30),
        urlCount: urls.size,
        urls: Array.from(urls).slice(0, 200),
      });
    })();
  `;

  const result = await cdpEval(iframe.webSocketDebuggerUrl, expr);
  console.log(result.result.value);
})();
