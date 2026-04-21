const path = require('path');
const { spawnSync } = require('child_process');

const prompt = process.argv[2] || '';
const style = process.argv[3] || 'Bright';
const telegramMessage = process.argv[4] || `Generated image: ${prompt}`;
const telegramTarget = process.argv[5] || '7418073962';
const waitSec = Number(process.argv[6] || 90);

if (!prompt) {
  console.error('Usage: node create-image-save-send.js "PROMPT" "STYLE" [TELEGRAM_MESSAGE] [TELEGRAM_TARGET] [WAIT_SECONDS]');
  process.exit(1);
}

const root = __dirname;
const screenshotPath = path.join(root, 'screenshot.png');
const appData = process.env.APPDATA || 'C:\\Users\\Windows11\\AppData\\Roaming';
const openclawCliEntry = path.join(appData, 'npm', 'node_modules', 'openclaw', 'dist', 'index.js');

function run(command, args, label, optional = false) {
  const useShell = false;
  let exe = command;
  if (process.platform === 'win32' && command === 'npx') exe = 'npx.cmd';
  console.log(`\n=== ${label} ===`);
  const res = spawnSync(exe, args, {
    cwd: path.dirname(root),
    encoding: 'utf8',
    shell: useShell,
    timeout: label === 'Send Telegram' ? 120000 : 0
  });

  if (res.stdout) process.stdout.write(res.stdout);
  if (res.stderr) process.stderr.write(res.stderr);

  if (res.error && !optional) {
    console.error(`ERROR: ${label} failed: ${res.error.message}`);
    process.exit(1);
  }

  if (res.status !== 0 && !optional) {
    console.error(`ERROR: ${label} failed (exit ${res.status})`);
    process.exit(res.status || 1);
  }

  return res;
}

function parseSavedPath(output) {
  const match = output.match(/OK: saved\s+(.+)$/m);
  return match ? match[1].trim() : '';
}

(async () => {
  // Best effort: reload page before generation
  run('node', [path.join(root, 'reload-page.js')], 'Reload Beautiful People', true);

  run('node', [path.join(root, 'beautiful-generate.js'), prompt, style], 'Generate Image');

  // Wait for generation to complete
  console.log(`\n=== Waiting ${waitSec}s for generation ===`);
  spawnSync('node', ['-e', `setTimeout(()=>console.log('Wait complete'),${waitSec * 1000})`], {
    cwd: root, encoding: 'utf8', timeout: (waitSec + 5) * 1000
  });

  // Download actual image data from iframe (not screenshot!)
  const dlRes = run(
    'node',
    [path.join(root, 'beautiful-download.js'), '', prompt],
    'Download Real Image',
    true // optional — fallback below if this fails
  );

  const savedPaths = [];

  // Parse ALL paths from beautiful-download.js output: "OK: <path> (WxH, NKB)"
  const dlOut = `${dlRes.stdout || ''}\n${dlRes.stderr || ''}`;
  const dlMatches = [...dlOut.matchAll(/OK:\s+(.+?)\s+\(/gm)];
  if (dlMatches.length > 0 && dlRes.status === 0) {
    for (const m of dlMatches) {
      savedPaths.push(m[1].trim());
    }
    console.log(`Downloaded ${savedPaths.length} real image(s)`);
  } else {
    // Fallback: screenshot approach
    console.log('WARN: beautiful-download.js failed, falling back to screenshot');
    run('node', [path.join(root, 'wait-screenshot.js'), '5'], 'Fallback Screenshot');

    const saveRes = run(
      'node',
      [path.join(root, 'save-local-image.js'), screenshotPath, prompt],
      'Save Screenshot Image'
    );
    const fallbackPath = parseSavedPath(`${saveRes.stdout || ''}\n${saveRes.stderr || ''}`);
    if (fallbackPath) savedPaths.push(fallbackPath);
  }
  if (savedPaths.length === 0) {
    console.error('ERROR: could not parse saved image path from output');
    process.exit(1);
  }

  // Send each image to Telegram
  for (let i = 0; i < savedPaths.length; i++) {
    const msg = i === 0 ? telegramMessage : `(${i + 1}/${savedPaths.length})`;
    run(
      process.execPath,
      [
        openclawCliEntry,
        'message',
        'send',
        '--channel',
        'telegram',
        '--target',
        telegramTarget,
        '--message',
        msg,
        '--media',
        savedPaths[i]
      ],
      `Send Telegram [${i + 1}/${savedPaths.length}]`
    );
  }

  console.log('\nDONE');
  console.log(`Saved ${savedPaths.length} file(s): ${savedPaths.join(', ')}`);
  console.log(`Telegram target: ${telegramTarget}`);
})();
