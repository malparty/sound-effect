#!/usr/bin/env python3
"""Render 20 variants of each explosion preset, then layer/chain them into combos.
Output ($SFX_OUT, default ~/sounds/output): <preset>/<preset>_NN.wav and combined/*.wav"""
import json, os, random, struct, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.expanduser(os.environ.get("SFX_OUT", "~/sounds/output"))
MACROS = ["size", "punch", "heat", "crunch", "debris", "rumble", "distance", "tail"]
BASE = dict(size=.5, punch=.7, heat=.5, crunch=.4, debris=.3, rumble=.4, distance=.1, tail=.4)
PRESETS = {
    "explosion":     {},
    "grenade_small": dict(size=.05, punch=.9, heat=.8, crunch=.5, debris=.1, rumble=0, tail=.1),
    "blast_huge":    dict(size=1, punch=1, heat=.6, crunch=.7, debris=.6, rumble=.9, tail=.7),
    "distant_boom":  dict(size=.7, distance=1, heat=.2, debris=0, rumble=.7, tail=.8),
    "crackly_burst": dict(size=.3, punch=.4, heat=1, crunch=1, debris=1, rumble=.1, tail=.2),
}
N, SR = 20, 48000
rng = random.Random(20261230)

def render(job):
    path, vals, note = job
    argv = [os.path.join(HERE, "explosion.py"), "--no-session", "--note", str(note), "-o", path]
    for m in MACROS: argv += [f"--{m}", f"{vals[m]:.3f}"]
    r = subprocess.run(argv, capture_output=True, text=True)
    return path, r.returncode, (r.stdout + r.stderr)[-300:]

def read(path):
    b = open(path, "rb").read(); i = b.index(b"data") + 8
    a = np.frombuffer(b[i:i + (len(b) - i) // 6 * 6], dtype=np.uint8).reshape(-1, 2, 3).astype(np.int32)
    x = a[..., 0] | (a[..., 1] << 8) | (a[..., 2] << 16)
    return np.where(x >= 1 << 23, x - (1 << 24), x) / float(1 << 23)

def write(path, x):
    x = x * (10 ** (-1 / 20) / max(1e-9, np.abs(x).max()))          # peak-normalise to -1 dBFS
    v = np.clip(np.round(x * (2 ** 23 - 1)), -2 ** 23, 2 ** 23 - 1).astype(np.int32)
    raw = np.stack([v & 255, (v >> 8) & 255, (v >> 16) & 255], -1).astype(np.uint8).tobytes()
    hdr = struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(raw), b"WAVE", b"fmt ", 16, 1, 2, SR, SR * 6, 6, 24, b"data", len(raw))
    open(path, "wb").write(hdr + raw)

def mix(layers):
    """layers: [(path, offset seconds, gain dB)]"""
    parts = [(read(p), int(o * SR), 10 ** (g / 20)) for p, o, g in layers]
    out = np.zeros((max(len(x) + o for x, o, _ in parts), 2))
    for x, o, g in parts: out[o:o + len(x)] += x * g
    return out

def main():
    manifest, jobs = {}, []
    for name, over in PRESETS.items():
        os.makedirs(os.path.join(OUT, name), exist_ok=True)
        centre = {**BASE, **over}
        for i in range(1, N + 1):
            if i == 1: vals, note = dict(centre), 36                 # 01 is the preset itself
            else:
                vals = {m: min(1.0, max(0.0, centre[m] + rng.gauss(0, .13))) for m in MACROS}
                note = 36 + rng.randint(-4, 4)
            path = os.path.join(OUT, name, f"{name}_{i:02d}.wav")
            manifest[os.path.relpath(path, OUT)] = {"note": note, **{m: round(v, 3) for m, v in vals.items()}}
            jobs.append((path, vals, note))
    with ThreadPoolExecutor(8) as ex:
        failed = [(p, msg) for p, rc, msg in ex.map(render, jobs) if rc]
    if failed: sys.exit(f"{len(failed)} renders failed: {failed[:3]}")

    v = lambda name: os.path.join(OUT, name, f"{name}_{rng.randint(1, N):02d}.wav")
    cdir = os.path.join(OUT, "combined"); os.makedirs(cdir, exist_ok=True)
    recipes = []
    for i in range(1, 6):    # transient + body + far tail
        recipes.append((f"layered_blast_{i:02d}", [(v("grenade_small"), 0, 0), (v("blast_huge"), .02, -2), (v("distant_boom"), .12, -8)]))
    for i in range(1, 6):    # crackle on top of a mid explosion
        recipes.append((f"crackle_boom_{i:02d}", [(v("crackly_burst"), 0, -3), (v("explosion"), .03, 0)]))
    for i in range(1, 6):    # 3-5 small/medium hits in quick succession
        t, layers = 0.0, []
        for _ in range(rng.randint(3, 5)):
            layers.append((v(rng.choice(["grenade_small", "explosion", "crackly_burst"])), t, rng.uniform(-6, 0)))
            t += rng.uniform(.12, .45)
        recipes.append((f"chain_{i:02d}", layers))
    for i in range(1, 6):    # a few pops, then the big one, then its echo far away
        t, layers = 0.0, []
        for _ in range(rng.randint(1, 3)):
            layers.append((v("grenade_small"), t, rng.uniform(-8, -3))); t += rng.uniform(.15, .4)
        layers += [(v("blast_huge"), t, 0), (v("distant_boom"), t + rng.uniform(.6, 1.2), -10)]
        recipes.append((f"buildup_blast_{i:02d}", layers))
    for name, layers in recipes:
        write(os.path.join(cdir, name + ".wav"), mix(layers))
        manifest[f"combined/{name}.wav"] = [{"file": os.path.relpath(p, OUT), "offset_s": round(o, 3), "gain_db": round(g, 1)} for p, o, g in layers]
    json.dump(manifest, open(os.path.join(OUT, "manifest.json"), "w"), indent=1)
    print(len(jobs), "variants,", len(recipes), "combos")

if __name__ == "__main__":
    main()
