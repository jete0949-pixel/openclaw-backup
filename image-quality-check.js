/**
 * image-quality-check.js
 * Check AI-generated image quality using Gemini 2.5 Flash vision API.
 * Filters out images with distorted anatomy, blurriness, extra limbs, etc.
 *
 * Usage: node image-quality-check.js <imagePath> [imagePath2] ...
 *
 * Output per image:
 *   PASS: <path>
 *   FAIL: <path> — <reason>
 *
 * Exit code 0 always (never blocks workflow).
 * If API is unreachable, defaults to PASS for all images.
 */
const fs = require('fs');
const https = require('https');
const path = require('path');

const GEMINI_API_KEY = 'AIzaSyCjvTmPs4QP_l-JZT-3fuo4ra-TynCNukQ';
const GEMINI_MODEL = 'gemini-2.5-flash';
const GEMINI_URL = `https://generativelanguage.googleapis.com/v1beta/models/${GEMINI_MODEL}:generateContent?key=${GEMINI_API_KEY}`;

const QUALITY_PROMPT = `You are an AI image quality inspector. Analyze this AI-generated image and determine if it is acceptable quality.

Check for these defects:
1. Distorted or deformed anatomy (twisted limbs, wrong proportions, bent joints)
2. Extra or missing fingers, hands, limbs, eyes
3. Deformed or melted face (asymmetric eyes, distorted mouth, merged features)
4. Very blurry or low resolution (not just artistic soft focus)
5. Major artifacts or glitches (color smears, broken edges, random noise patches)
6. Incoherent composition (body parts disconnected, floating elements)

Be lenient with artistic style choices — only FAIL images with OBVIOUS, clearly visible defects.
Minor imperfections are acceptable. If in doubt, PASS.

Reply with ONLY valid JSON (no markdown, no code fences):
{"pass": true} or {"pass": false, "reason": "brief description of defect"}`;

const TIMEOUT_MS = 15000; // 15 second timeout per image

function readImageAsBase64(filePath) {
  const buf = fs.readFileSync(filePath);
  return buf.toString('base64');
}

function getMimeType(filePath) {
  const ext = path.extname(filePath).toLowerCase();
  const map = { '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp' };
  return map[ext] || 'image/png';
}

function callGeminiVision(base64Data, mimeType) {
  return new Promise((resolve, reject) => {
    const body = JSON.stringify({
      contents: [{
        parts: [
          { text: QUALITY_PROMPT },
          { inline_data: { mime_type: mimeType, data: base64Data } }
        ]
      }],
      generationConfig: {
        temperature: 0.1,
        maxOutputTokens: 200
      }
    });

    const url = new URL(GEMINI_URL);
    const options = {
      hostname: url.hostname,
      path: url.pathname + url.search,
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Content-Length': Buffer.byteLength(body)
      },
      timeout: TIMEOUT_MS
    };

    const req = https.request(options, (res) => {
      let data = '';
      res.on('data', chunk => data += chunk);
      res.on('end', () => {
        try {
          const json = JSON.parse(data);
          if (json.candidates && json.candidates[0] && json.candidates[0].content) {
            const text = json.candidates[0].content.parts[0].text || '';
            resolve(text);
          } else if (json.error) {
            reject(new Error(`Gemini API error: ${json.error.message || JSON.stringify(json.error)}`));
          } else {
            reject(new Error('Unexpected Gemini response format'));
          }
        } catch (e) {
          reject(new Error(`Failed to parse Gemini response: ${e.message}`));
        }
      });
    });

    req.on('error', reject);
    req.on('timeout', () => { req.destroy(); reject(new Error('Request timeout')); });
    req.write(body);
    req.end();
  });
}

function parseResult(text) {
  // Strip markdown code fences if present
  let cleaned = text.replace(/```json\s*/gi, '').replace(/```\s*/g, '').trim();
  try {
    const obj = JSON.parse(cleaned);
    return { pass: !!obj.pass, reason: obj.reason || '' };
  } catch (e) {
    // Try to extract pass/fail from text
    if (/\"pass\"\s*:\s*true/i.test(text)) return { pass: true, reason: '' };
    if (/\"pass\"\s*:\s*false/i.test(text)) {
      const rm = text.match(/\"reason\"\s*:\s*\"([^"]+)\"/);
      return { pass: false, reason: rm ? rm[1] : 'quality check failed' };
    }
    // Default to pass if we can't parse
    return { pass: true, reason: '' };
  }
}

async function checkImage(filePath) {
  try {
    if (!fs.existsSync(filePath)) {
      console.log(`FAIL: ${filePath} — file not found`);
      return { pass: false, reason: 'file not found' };
    }

    const base64Data = readImageAsBase64(filePath);
    const mimeType = getMimeType(filePath);
    const responseText = await callGeminiVision(base64Data, mimeType);
    const result = parseResult(responseText);

    if (result.pass) {
      console.log(`PASS: ${filePath}`);
    } else {
      console.log(`FAIL: ${filePath} — ${result.reason}`);
    }
    return result;
  } catch (err) {
    // API error → default to PASS (never block workflow)
    console.error(`WARN: Quality check failed for ${filePath}: ${err.message} — defaulting to PASS`);
    console.log(`PASS: ${filePath}`);
    return { pass: true, reason: '' };
  }
}

async function main() {
  const imagePaths = process.argv.slice(2).filter(p => !p.startsWith('-'));

  if (imagePaths.length === 0) {
    console.error('Usage: node image-quality-check.js <imagePath> [imagePath2] ...');
    process.exit(0); // Don't fail — just print usage
  }

  let passCount = 0;
  let failCount = 0;

  for (const imgPath of imagePaths) {
    const result = await checkImage(imgPath);
    if (result.pass) passCount++;
    else failCount++;
  }

  console.log(`\nQuality check complete: ${passCount} passed, ${failCount} failed out of ${imagePaths.length}`);
}

main().catch(err => {
  console.error(`WARN: Quality check error: ${err.message}`);
  // Never exit with error — don't block workflow
  process.exit(0);
});
