"""Run GPU vs CPU benchmark."""
import sys
import logging
import glob

sys.path.insert(0, "src")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)

from kola_multi_agent.engines.video_engine import benchmark

images = sorted(glob.glob("content/images/*.png"))[:3]
print(f"Images: {len(images)}")

results = benchmark(
    images=images,
    output_dir="content/videos/benchmark",
    options={"seconds_per_image": 8.0},
)

print()
print("=" * 70)
header = f"{'Mode':<6} {'Encoder':<14} {'Time(s)':<10} {'Size(KB)':<10} {'Realtime':<10}"
print(header)
print("-" * 70)
for r in results:
    line = f"{r.mode:<6} {r.encoder:<14} {r.render_time:<10} {r.file_size_kb:<10} {r.fps_throughput:<10}"
    print(line)
print("=" * 70)

if len(results) >= 2 and all(r.success for r in results):
    gpu_r, cpu_r = results[0], results[1]
    speedup = cpu_r.render_time / gpu_r.render_time if gpu_r.render_time > 0 else 0
    print(f"\nGPU is {speedup:.1f}x faster than CPU")
    print(f"GPU file: {gpu_r.file_size_kb} KB | CPU file: {cpu_r.file_size_kb} KB")
