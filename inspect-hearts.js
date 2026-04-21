const http = require('http');

const CDP_PORT = 18800;

function httpGet(url) {
  return new Promise((resolve, reject) => {
    http.get(url, (res) => {
      let data = '';
      res.on('data', (chunk) => (data += chunk));
      res.on('end', () => {
        try {
          resolve(JSON.parse(data));
        } catch (e) {
          reject(e);
        }
      });
      res.on('error', reject);
    }).on('error', reject);
  });
}

function cdpEval(wsUrl, expression) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    const timer = setTimeout(() => {
      ws.close();
      reject(new Error('CDP timeout'));
    }, 15000);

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
    console.error('no beautiful-people iframe target');
    process.exit(1);
  }

  const expr = `
    (function () {
      const allButtons = Array.from(document.querySelectorAll('button'));
      const heartButtons = allButtons.filter((b) => {
        const txt = (b.innerText || b.textContent || '').trim();
        const aria = (b.getAttribute('aria-label') || '').toLowerCase();
        return txt.includes('❤') || txt.includes('♥') || aria.includes('heart') || aria.includes('like') || aria.includes('save');
      });

      const imgs = Array.from(document.querySelectorAll('img')).map((img) => ({
        src: img.src,
        alt: img.alt || '',
        cls: img.className || '',
        w: img.naturalWidth || 0,
        h: img.naturalHeight || 0,
      })).filter((x) => x.src && !x.src.startsWith('data:image/gif'));

      const links = Array.from(document.querySelectorAll('a')).map((a) => ({
        href: a.href,
        download: a.getAttribute('download') || '',
        txt: (a.innerText || a.textContent || '').trim(),
      })).filter((x) => x.href && (x.download || /download|save|image|png|jpg|jpeg/i.test(x.txt)));

      return JSON.stringify({
        url: location.href,
        title: document.title,
        imgCount: imgs.length,
        buttonCount: allButtons.length,
        heartButtonCount: heartButtons.length,
        heartButtons: heartButtons.slice(0, 20).map((b) => ({
          txt: (b.innerText || b.textContent || '').trim(),
          aria: b.getAttribute('aria-label') || '',
          cls: b.className || '',
        })),
        sampleImgs: imgs.slice(0, 20),
        downloadishLinks: links.slice(0, 20),
      });
    })();
  `;

  const result = await cdpEval(iframe.webSocketDebuggerUrl, expr);
  console.log(result.result.value);
})();
