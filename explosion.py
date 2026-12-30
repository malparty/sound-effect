#!/usr/bin/env python3
"""Explosion SFX generator: Surge XT (CLAP) hosted headless in SoundCraft.

Builds a Surge XT patch whose 8 macro knobs shape the explosion, pushes it into
a SoundCraft instrument track as plugin state, plays one note and bounces a WAV.
Also writes the .fxp preset (open it in Surge's own editor to turn the macros by
hand) and the .scraft session.

  ./explosion.py                       # default explosion -> explosion.wav
  ./explosion.py --size 1 --tail .8 -o big.wav
  ./explosion.py --distance .9 --heat .1 -o far.wav
"""
import argparse, base64, json, math, os, re, struct, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SURGE = "clap:org.surge-synth-team.surge-xt"
SR = 48000

# Surge modulation source ids: macros 1-8 are 7-14, voice LFO 1 is 17.
MACROS = ["size", "punch", "heat", "crunch", "debris", "rumble", "distance", "tail"]
DEFAULTS = dict(size=.5, punch=.7, heat=.5, crunch=.4, debris=.3, rumble=.4, distance=.1, tail=.4)
HELP = dict(
    size="small pop (0) to huge blast (1): longer decay, lower pitch",
    punch="level and pitch-drop depth of the initial thump",
    heat="brightness of the blast (filter opening, noise colour)",
    crunch="waveshaper drive and filter resonance",
    debris="crackling sample-and-hold noise layer",
    rumble="sub-octave sine layer",
    distance="far away: duller, less transient, more reverb",
    tail="reverb decay time and amount",
)
LFO1 = 17
def macro(name): return 7 + MACROS.index(name)
def log2s(seconds): return math.log2(seconds)   # Surge stores times as log2(seconds)

# name -> value (or (value, {extra attrs}))
PARAMS = {
    "polylimit": 4, "a_polymode": 0, "a_pitch": 0.0, "a_fb_config": 0, "volume": 0.0,
    # osc 1: sine thump, pitch dropped by the LFO 1 envelope
    "a_osc1_type": 1, "a_osc1_pitch": (0.0, {"extend_range": "1"}),
    "a_level_o1": 0.3, "a_mute_o1": 0,
    # osc 2: sample & hold noise = debris crackle (level comes from the macro)
    "a_osc2_type": 3, "a_osc2_octave": -1, "a_osc2_param0": 0.0, "a_osc2_param1": 0.0,
    "a_level_o2": 0.0, "a_mute_o2": 0, "a_osc2_keytrack": 0,
    # osc 3: sub sine one octave down (level comes from the macro)
    "a_osc3_type": 1, "a_osc3_octave": -1, "a_level_o3": 0.0, "a_mute_o3": 0,
    # noise: the body of the blast
    "a_mute_noise": 0, "a_level_noise": 0.9, "a_noisecol": -0.45,
    # low-pass 24 dB swept down by the filter envelope, then the waveshaper
    "a_filter1_type": 2, "a_filter1_cutoff": -28.0, "a_filter1_resonance": 0.08,
    "a_filter1_envmod": 62.0, "a_filter1_keytrack": 0.0,
    "a_ws_type": 1, "a_ws_drive": 4.0,
    # amp envelope
    "a_env1_attack": -8.0, "a_env1_decay": log2s(0.45), "a_env1_sustain": 0.0, "a_env1_release": log2s(0.45),
    # filter envelope
    "a_env2_attack": -8.0, "a_env2_decay": log2s(0.32), "a_env2_sustain": 0.0, "a_env2_release": log2s(0.32),
    # LFO 1 as a one-shot decay envelope (pitch drop)
    "a_lfo0_shape": 6, "a_lfo0_unipolar": 1, "a_lfo0_trigmode": 1, "a_lfo0_magnitude": 0.3,
    "a_lfo0_delay": -8.0, "a_lfo0_attack": -8.0, "a_lfo0_hold": -8.0,
    "a_lfo0_decay": log2s(0.07), "a_lfo0_sustain": 0.0, "a_lfo0_release": log2s(0.07),
    # global FX 1: Reverb 1
    "fx7_type": 2, "fx7_p0": -5.5, "fx7_p1": 1, "fx7_p2": 0.8, "fx7_p3": log2s(0.5), "fx7_p4": 0.35,
    "fx7_p5": (-50.0, {"deactivated": "1"}), "fx7_p6": 0.0, "fx7_p7": 0.0,
    "fx7_p8": (40.0, {"deactivated": "0"}), "fx7_p9": 0.12, "fx7_p10": 0.0, "fx7_p11": 0,
}
INT_PARAMS = {"fx7_type", "fx7_p1", "fx7_p11"}

# param -> [(macro, depth in the parameter's own unit at macro = 1)]
ROUTES = {
    "a_osc1_pitch":        [(LFO1, 2.5)],                      # x12 semitones (extended range)
    "a_env1_decay":        [("size", 2.6)],
    "a_env1_release":      [("size", 2.6)],
    "a_env2_decay":        [("size", 2.0)],
    "a_env2_release":      [("size", 2.0)],
    "a_lfo0_decay":        [("size", 1.6)],
    "a_pitch":             [("size", -12.0)],
    "a_level_o1":          [("punch", 0.5)],
    "a_lfo0_magnitude":    [("punch", 0.7)],
    "a_filter1_cutoff":    [("heat", 46.0), ("distance", -14.0)],
    "a_noisecol":          [("heat", 0.7)],
    "a_ws_drive":          [("crunch", 20.0)],
    "a_filter1_resonance": [("crunch", 0.35)],
    "a_level_o2":          [("debris", 1.0)],
    "a_level_o3":          [("rumble", 1.0)],
    "a_filter1_envmod":    [("distance", -45.0)],
    "fx7_p9":              [("distance", 0.4), ("tail", 0.22)],
    "fx7_p0":              [("distance", 2.0)],
    "fx7_p3":              [("tail", 2.4), ("size", 1.2)],
}

def build_patch(values, name="Explosion"):
    x = open(os.path.join(HERE, "surge-init-template.xml")).read()
    x = re.sub(r'<meta name="[^"]*" category="[^"]*"', f'<meta name="{name}" category="FX"', x, count=1)
    for pname, v in PARAMS.items():
        v, attrs = v if isinstance(v, tuple) else (v, {})
        is_int = isinstance(v, int) and not isinstance(v, bool)
        val = str(v) if is_int else f"{v:.14f}"
        kids = "".join(
            f'<modrouting source="{s if isinstance(s, int) else macro(s)}" depth="{d:.6f}" muted="0" source_index="0" />'
            for s, d in ROUTES.get(pname, []))
        m = re.search(rf"<{pname} ([^>]*?) ?/>", x)
        if m:
            a = dict(re.findall(r'(\w+)="([^"]*)"', m.group(1)))
            a["value"] = val
            a.update(attrs)
            tag = f"<{pname} " + " ".join(f'{k}="{w}"' for k, w in a.items())
            x = x[:m.start()] + (f"{tag}>{kids}</{pname}>" if kids else f"{tag} />") + x[m.end():]
        else:  # FX slot parameters are absent from the template
            a = {"type": "0" if is_int else "2", "value": val, **attrs}
            tag = f"<{pname} " + " ".join(f'{k}="{w}"' for k, w in a.items())
            x = x.replace("</parameters>", (f"{tag}>{kids}</{pname}>" if kids else f"{tag} />") + "</parameters>", 1)
    missing = set(ROUTES) - set(PARAMS)
    assert not missing, missing
    for i, mname in enumerate(MACROS):
        x = re.sub(rf'<entry i="{i}" bipolar="0" v="[^"]*" label="[^"]*" />',
                   f'<entry i="{i}" bipolar="0" v="{values[mname]:.14f}" label="{mname.capitalize()}" />', x, count=1)
    xml = x.encode()
    return b"sub3" + struct.pack("<I", len(xml)) + bytes(24) + xml   # Surge patch chunk

def fxp(chunk, name):
    head = b"FPCh" + struct.pack(">I", 1) + b"cjs3" + struct.pack(">II", 1, 1) + name.encode()[:27].ljust(28, b"\0") + struct.pack(">I", len(chunk))
    return b"CcnK" + bytes(4) + head + chunk   # Surge writes 0 as the byte size

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for m in MACROS:
        ap.add_argument(f"--{m}", type=float, default=DEFAULTS[m], metavar="0..1", help=f"{HELP[m]} (default {DEFAULTS[m]})")
    ap.add_argument("--note", type=int, default=36, help="MIDI note played (default 36 = C2)")
    ap.add_argument("--velocity", type=int, default=127)
    ap.add_argument("--seconds", type=float, help="length of the WAV (default: from size and tail)")
    ap.add_argument("-o", "--out", default="explosion.wav")
    ap.add_argument("--no-session", action="store_true", help="only write the WAV")
    a = ap.parse_args()
    vals = {m: min(1.0, max(0.0, getattr(a, m))) for m in MACROS}

    out = os.path.abspath(a.out)
    stem = os.path.splitext(out)[0]
    name = os.path.basename(stem)
    chunk = build_patch(vals, name)

    amp = 0.45 * 2 ** (2.6 * vals["size"])
    rev = 0.5 * 2 ** (2.4 * vals["tail"] + 1.2 * vals["size"])
    secs = a.seconds or min(20.0, round(amp * 1.6 + rev * 1.1 + 0.4, 2))
    note_s = max(0.2, amp * 2.0)                       # held past the amp decay (sustain is 0)
    frames = int(secs * SR)
    cmds = [
        ("track.new", {"kind": "instrument", "format": "stereo", "name": "Explosion", "instrument": SURGE}),
        ("mix.insert_state", {"track": "Explosion", "slot": "instrument", "state": base64.b64encode(chunk).decode()}),
        ("mix.insert", {"track": "Explosion", "slot": 0, "plugin": "maximizer", "params": {"threshold": -9.0, "ceiling": -1.0, "release": 80.0}}),
        ("midi.new_clip", {"track": "Explosion", "start": 0, "length": frames}),
        ("midi.note_add", {"clip": 2, "pitch": a.note, "start_ticks": 0, "length_ticks": int(note_s * 1920), "velocity": a.velocity}),
        ("file.bounce_mix", {"path": out, "start": 0, "end": frames, "bit_depth": 24, "dither": False}),
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".scs", delete=False) as f:
        f.write("".join(f"{c} {json.dumps(p)}\n" for c, p in cmds))
    argv = ["soundcraft-cli", "script", f.name]
    if not a.no_session:
        open(stem + ".fxp", "wb").write(fxp(chunk, name))
        argv += ["--save", stem + ".scraft"]
    r = subprocess.run(argv, capture_output=True, text=True)
    os.unlink(f.name)
    if r.returncode:
        sys.exit(r.stdout[-2000:] + r.stderr[-2000:])
    stats = [l for l in r.stdout.splitlines() if l.startswith("file.bounce_mix")]
    print(json.dumps({"macros": vals, "bounce": json.loads(stats[-1].split(": ", 1)[1])}))

if __name__ == "__main__":
    main()
