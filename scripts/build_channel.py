"""Build with Zig 0.13.0 (zig cc). No compiler needed to run the demo."""
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
cache = root / "build" / "zig"
cache.mkdir(parents=True, exist_ok=True)
zig = sys.argv[1] if len(sys.argv) > 1 else "zig"
env = dict(os.environ, ZIG_GLOBAL_CACHE_DIR=str(cache), ZIG_LOCAL_CACHE_DIR=str(cache / "local"))
obj = str(cache / "channel.o")
subprocess.run([zig, "cc", "-target", "wasm32-freestanding", "-msimd128", "-O3",
                "-ffp-contract=off", "-c", "scripts/channel.c", "-o", obj],
               cwd=root, env=env, check=True)
subprocess.run([zig, "wasm-ld", "--no-entry", "--export-memory", "--strip-all",
                obj, "-o", "docs/try/channel.wasm"], cwd=root, env=env, check=True)
