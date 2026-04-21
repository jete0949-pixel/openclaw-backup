const fs = require('fs');
const path = require('path');

function sanitizeName(input) {
  const raw = (input || 'image')
    .replace(/[<>:"/\\|?*\u0000-\u001F]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
  return raw || 'image';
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

const sourcePath = process.argv[2] || path.join(__dirname, 'screenshot.png');
const promptText = process.argv[3] || 'generated-image';
const outBaseDir = process.argv[4] || path.join(__dirname, 'kola_multi_agent', 'content', 'images');

if (!fs.existsSync(sourcePath)) {
  console.error(`ERROR: source file not found: ${sourcePath}`);
  process.exit(1);
}

const outDir = outBaseDir;
fs.mkdirSync(outDir, { recursive: true });

const ext = path.extname(sourcePath) || '.png';
const safePrompt = sanitizeName(promptText);
const fileName = `${ts()}-${safePrompt}${ext}`;
let outPath = path.join(outDir, fileName);

try {
  fs.copyFileSync(sourcePath, outPath);
} catch (err) {
  // Fallback when prompt is too long for filename limits
  if (err && err.code === 'ENAMETOOLONG') {
    const shortName = `${ts()}-${safePrompt.slice(0, 120).trim()}${ext}`;
    outPath = path.join(outDir, shortName);
    fs.copyFileSync(sourcePath, outPath);
    fs.writeFileSync(`${outPath}.prompt.txt`, promptText, 'utf8');
    console.log(`WARN: filename too long, saved full prompt at ${outPath}.prompt.txt`);
  } else {
    throw err;
  }
}

console.log(`OK: saved ${outPath}`);
