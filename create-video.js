#!/usr/bin/env node
/**
 * create-video.js — สร้างวีดีโอ slideshow จากรูปล่าสุด + เพลง
 *
 * Usage:
 *   node create-video.js "ลาก่อน"            → ใช้เพลง "ลาก่อน" + รูปล่าสุด 10 รูป
 *   node create-video.js "ลาก่อน" 6          → ใช้เพลง "ลาก่อน" + รูปล่าสุด 6 รูป
 *   node create-video.js                      → สุ่มเพลง + รูปล่าสุด 10 รูป
 *   node create-video.js --no-audio           → ไม่ใส่เพลง
 *   node create-video.js --no-audio 6         → ไม่ใส่เพลง + 6 รูป
 *
 * Output: content/videos/YYYYMMDD-HHMMSS-slideshow.mp4
 * Prints: OK: <path> (<size> KB, <duration>s, <count> images)
 */

'use strict';

const { spawnSync, execSync } = require('child_process');
const path = require('path');
const fs = require('fs');
const os = require('os');

// ── Directories ─────────────────────────────────────────────────────
const contentDir = path.join(__dirname, 'kola_multi_agent', 'content');
const imagesDir  = path.join(contentDir, 'images');
const musicDir   = path.join(contentDir, 'music');
const videosDir  = path.join(contentDir, 'videos');

// ── Settings (loaded from single source of truth: video_defaults.json) ──
const _configPath = path.join(__dirname, 'kola_multi_agent', 'src', 'kola_multi_agent', 'config', 'video_defaults.json');
const _cfg = JSON.parse(fs.readFileSync(_configPath, 'utf8'));

const SPI       = _cfg.seconds_per_image;   // seconds per image
const FPS       = _cfg.fps;
const WIDTH     = _cfg.width;
const HEIGHT    = _cfg.height;
const ZOOM_MAX  = _cfg.image_zoom_max;
const CRF       = _cfg.crf;
const PRESET    = _cfg.preset;
const FADE_D    = _cfg.image_fade;           // image fade in/out

// ── Find ffmpeg ─────────────────────────────────────────────────────
function findFfmpeg() {
  const bundled = String.raw`E:\AI_System\apps\XVideoEditor\X.ตัดต่อวีดีโอ\tools\ffmpeg\ffmpeg.exe`;
  if (fs.existsSync(bundled)) return bundled;
  try {
    const sys = execSync('where ffmpeg', { encoding: 'utf8' }).trim().split('\n')[0].trim();
    if (sys) return sys;
  } catch { /* ignore */ }
  throw new Error('ERROR: ffmpeg not found');
}

function findFfprobe() {
  const bundled = String.raw`E:\AI_System\apps\XVideoEditor\X.ตัดต่อวีดีโอ\tools\ffmpeg\ffprobe.exe`;
  if (fs.existsSync(bundled)) return bundled;
  try {
    const sys = execSync('where ffprobe', { encoding: 'utf8' }).trim().split('\n')[0].trim();
    if (sys) return sys;
  } catch { /* ignore */ }
  return null;
}

// ── Find latest images ──────────────────────────────────────────────
function findLatestImages(count) {
  const exts = new Set(['.jpg', '.jpeg', '.png', '.webp']);
  if (!fs.existsSync(imagesDir)) {
    console.error('ERROR: images directory not found:', imagesDir);
    process.exit(1);
  }
  const files = fs.readdirSync(imagesDir)
    .filter(f => exts.has(path.extname(f).toLowerCase()))
    .map(f => {
      const fp = path.join(imagesDir, f);
      return { name: f, path: fp, mtime: fs.statSync(fp).mtimeMs };
    })
    .sort((a, b) => b.mtime - a.mtime)
    .slice(0, count);
  return files;
}

// ── Match music by hint ─────────────────────────────────────────────
function findMusic(hint) {
  if (!hint || hint === '--no-audio') return null;
  if (!fs.existsSync(musicDir)) return null;

  const files = fs.readdirSync(musicDir).filter(f =>
    ['.mp3', '.wav', '.aac', '.ogg', '.flac', '.m4a'].includes(path.extname(f).toLowerCase())
  );

  // Match by name
  for (const f of files) {
    const stem = path.basename(f, path.extname(f));
    if (stem === hint || hint.includes(stem) || stem.includes(hint)) {
      return path.join(musicDir, f);
    }
  }

  // No match → random pick
  if (files.length > 0) {
    const pick = files[Math.floor(Math.random() * files.length)];
    console.log(`  (no exact match for "${hint}", using: ${pick})`);
    return path.join(musicDir, pick);
  }

  return null;
}

// ── Probe audio duration ────────────────────────────────────────────
function probeAudioDuration(ffprobe, audioPath) {
  if (!ffprobe) return 0;
  try {
    const r = spawnSync(ffprobe, [
      '-v', 'error', '-show_entries', 'format=duration',
      '-of', 'default=noprint_wrappers=1:nokey=1', audioPath
    ], { encoding: 'utf8', timeout: 10000 });
    const dur = parseFloat(r.stdout.trim());
    return isNaN(dur) ? 0 : dur;
  } catch { return 0; }
}

// ── Main ────────────────────────────────────────────────────────────
function main() {
  const args = process.argv.slice(2);
  let audioHint = '';
  let imageCount = 10;

  // Parse args
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === '--no-audio') {
      audioHint = '--no-audio';
    } else if (/^\d+$/.test(a)) {
      imageCount = parseInt(a, 10);
    } else {
      audioHint = a;
    }
  }

  const ffmpeg  = findFfmpeg();
  const ffprobe = findFfprobe();

  // Find images
  const images = findLatestImages(imageCount);
  if (images.length === 0) {
    console.error('ERROR: no images found in', imagesDir);
    process.exit(1);
  }
  console.log(`Found ${images.length} images`);

  // Find audio
  const audio = audioHint === '--no-audio' ? null : findMusic(audioHint || '');
  if (audio) {
    console.log(`Using audio: ${path.basename(audio)}`);
  } else {
    console.log('No audio');
  }

  // Ensure output dir
  fs.mkdirSync(videosDir, { recursive: true });

  // Output file name
  const now = new Date();
  const ts = now.getFullYear().toString()
    + String(now.getMonth() + 1).padStart(2, '0')
    + String(now.getDate()).padStart(2, '0')
    + '-'
    + String(now.getHours()).padStart(2, '0')
    + String(now.getMinutes()).padStart(2, '0')
    + String(now.getSeconds()).padStart(2, '0');
  const outName = `${ts}-slideshow.mp4`;
  const outPath = path.join(videosDir, outName);

  // Temp dir
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'kola-video-'));

  try {
    // ── Step 1: Create individual clips with Ken Burns zoom ──────────
    const frames = SPI * FPS;
    const zoomStep = ((ZOOM_MAX - 1.0) / frames).toFixed(6);
    const fadeOutStart = Math.max(0, SPI - FADE_D).toFixed(3);
    const clipPaths = [];

    for (let i = 0; i < images.length; i++) {
      const img = images[i];
      const clipOut = path.join(tmpDir, `clip_${String(i).padStart(3, '0')}.mp4`);

      const vf = [
        `scale=${WIDTH * 4}:${HEIGHT * 4}:force_original_aspect_ratio=decrease`,
        `pad=${WIDTH * 4}:${HEIGHT * 4}:(ow-iw)/2:(oh-ih)/2:black`,
        `zoompan=z='min(zoom+${zoomStep},${ZOOM_MAX})':d=${frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=${WIDTH}x${HEIGHT}:fps=${FPS}`,
        `fade=t=in:st=0:d=${FADE_D}`,
        `fade=t=out:st=${fadeOutStart}:d=${FADE_D}`,
        'format=yuv420p',
      ].join(',');

      const r = spawnSync(ffmpeg, [
        '-y', '-loop', '1', '-i', img.path,
        '-t', String(SPI),
        '-vf', vf,
        '-an', '-c:v', 'libx264', '-preset', PRESET, '-crf', String(CRF),
        '-pix_fmt', 'yuv420p', clipOut,
      ], { timeout: 120000 });

      if (fs.existsSync(clipOut) && fs.statSync(clipOut).size > 1000) {
        clipPaths.push(clipOut);
        console.log(`  clip ${i + 1}/${images.length}: OK (${img.name})`);
      } else {
        console.error(`  clip ${i + 1}/${images.length}: FAILED (${img.name})`);
        if (r.stderr) console.error('    ', r.stderr.toString().slice(-200));
      }
    }

    if (clipPaths.length === 0) {
      console.error('ERROR: no clips created');
      process.exit(1);
    }

    // ── Step 2: Concat + audio ──────────────────────────────────────
    const totalClipDur = clipPaths.length * SPI;

    // Determine final duration — audio length is the master when present
    let audioDur = 0;
    if (audio) {
      audioDur = probeAudioDuration(ffprobe, audio);
    }
    let finalDuration = totalClipDur;
    let loopedClipPaths = [...clipPaths];

    if (audio && audioDur > 0) {
      finalDuration = audioDur;
      // Loop clips to fill audio duration (smart shuffle — matches _loop_clips_to_duration)
      if (totalClipDur < audioDur) {
        let needed = Math.ceil(audioDur / SPI);
        // +1 to never fall short (same as video_engine)
        if (needed * SPI < audioDur) needed += 1;
        let roundNum = 0;
        while (loopedClipPaths.length < needed) {
          let batch;
          if (roundNum === 0) {
            // Round 1: original order
            batch = [...clipPaths];
          } else {
            // Subsequent rounds: shuffle to avoid obvious repetition
            batch = [...clipPaths];
            for (let si = batch.length - 1; si > 0; si--) {
              const sj = Math.floor(Math.random() * (si + 1));
              [batch[si], batch[sj]] = [batch[sj], batch[si]];
            }
          }
          const remaining = needed - loopedClipPaths.length;
          loopedClipPaths.push(...batch.slice(0, remaining));
          roundNum++;
        }
        console.log(`  audio: ${audioDur.toFixed(1)}s, base clips: ${totalClipDur}s → looped to ${loopedClipPaths.length} clips (~${(loopedClipPaths.length * SPI).toFixed(0)}s) [${roundNum} rounds]`);
      } else {
        console.log(`  audio: ${audioDur.toFixed(1)}s, clips: ${totalClipDur}s`);
      }
    }

    const concatFile = path.join(tmpDir, 'concat.txt');
    const concatLines = loopedClipPaths.map(p => `file '${p.replace(/\\/g, '/')}'`).join('\n');
    fs.writeFileSync(concatFile, concatLines, 'utf8');

    const cmd = ['-y', '-f', 'concat', '-safe', '0', '-i', concatFile];
    if (audio) {
      cmd.push('-i', audio, '-map', '0:v', '-map', '1:a', '-c:a', 'aac', '-b:a', '192k');
    } else {
      cmd.push('-map', '0:v', '-an');
    }

    // Video fade in/out for the whole video
    const videoFade = _cfg.video_fade;
    const videoFadeOutStart = Math.max(0, finalDuration - videoFade).toFixed(3);
    cmd.push(
      '-vf', `fade=t=in:st=0:d=${videoFade},fade=t=out:st=${videoFadeOutStart}:d=${videoFade}`,
    );

    cmd.push(
      '-c:v', 'libx264', '-preset', PRESET, '-crf', String(CRF),
      '-pix_fmt', 'yuv420p',
    );

    cmd.push('-t', String(finalDuration), outPath);

    console.log('Rendering final video...');
    const result = spawnSync(ffmpeg, cmd, { timeout: 300000 });

    if (fs.existsSync(outPath) && fs.statSync(outPath).size > 1024) {
      const sizeKB = Math.round(fs.statSync(outPath).size / 1024);
      const durationStr = finalDuration.toFixed(1);
      const audioName = audio ? path.basename(audio) : 'none';
      console.log(`OK: ${outPath} (${sizeKB} KB, ${durationStr}s, ${clipPaths.length} images, audio: ${audioName})`);
    } else {
      console.error('ERROR: video creation failed');
      if (result.stderr) console.error(result.stderr.toString().slice(-500));
      process.exit(1);
    }
  } finally {
    // Cleanup temp
    try { fs.rmSync(tmpDir, { recursive: true, force: true }); } catch { /* ignore */ }
  }
}

main();
