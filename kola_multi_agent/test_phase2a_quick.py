"""Quick Phase 2A pipeline + publish validation."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from kola_multi_agent.core.chief import KolaChief
from kola_multi_agent.memory.store import MemoryStore

mem = MemoryStore(Path(tempfile.mktemp(suffix=".sqlite")))
chief = KolaChief(memory=mem, phase=2)

# Step 1: Full pipeline
print("=" * 50)
print("STEP 1: Pipeline (create → video → caption)")
print("=" * 50)
r1 = chief.execute("สร้างภาพแมว 1 รูป ครบชุด")
print(f"  status={r1['status']}")
for r in r1["results"]:
    print(f"  {r['task_type']}: success={r['success']}")

# Step 2: Publish with context from step 1
print()
print("=" * 50)
print("STEP 2: Publish to Facebook, TikTok, YouTube")
print("=" * 50)
r2 = chief.execute(
    "โพสต์ลง Facebook TikTok YouTube",
    runtime_context=r1["context"],
)
print(f"  status={r2['status']}")
for r in r2["results"]:
    print(f"  {r['task_type']}: success={r['success']} | {r['message']}")

pub = [r for r in r2["results"] if r["task_type"] == "publish"]
if pub:
    pr = pub[0]["data"].get("platform_results", {})
    for p, info in pr.items():
        print(f"    [{p}] success={info['success']} mode={info['mode']} | {info['message']}")

# Step 3: Verify memory
print()
print("=" * 50)
print("STEP 3: Memory verification")
print("=" * 50)
for asset_type in ["image", "video", "publish"]:
    assets = mem.latest_assets(asset_type, limit=10)
    print(f"  {asset_type}: {len(assets)} records")
    for a in assets:
        print(f"    - {a['path'][:80]}")

