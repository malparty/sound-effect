#!/usr/bin/env python3
"""Thunder-bass layer: a deep pulse-wave bass with a pulse-width sweep, a pulsing
filter and a rolling low noise bed, to sit under an explosion. Same engine as
explosion.py (Surge XT in SoundCraft); the 8 macros are below.

  ./thunder_bass.py -o bass.wav
  ./thunder_bass.py --under ~/sounds/output/explosion/explosion_04.wav -o layered.wav
"""
import argparse, base64, json, os, subprocess, sys, tempfile
import explosion as e
from explosion import log2s

MACROS = ["depth", "sweep", "pulse", "rate", "thunder", "electro", "length", "tail"]
DEFAULTS = dict(depth=.3, sweep=.6, pulse=.6, rate=.45, thunder=.6, electro=.65, length=.5, tail=.4)
HELP = dict(
    depth="lower the whole layer by up to an octave",
    sweep="depth of the downward pitch sweep at the start",
    pulse="how hard the filter pulses (the electro throb)",
    rate="speed of the throb and of the pulse-width sweep",
    thunder="level and roughness of the rolling low noise",
    electro="pulse-wave level, brightness and drive against the clean sub",
    length="how long the layer rings",
    tail="reverb decay and amount",
)
LFO1, LFO2, LFO3, LFO4 = 17, 18, 19, 20   # voice LFOs: pitch env, PWM, thunder roll, throb
F = {"type": "2"}                          # float-typed oscillator parameter

PARAMS = {
    "polylimit": 4, "a_polymode": 0, "a_pitch": 0.0, "a_fb_config": 0, "volume": 0.0,
    # osc 1: classic oscillator as a pulse wave, width swept by LFO 2
    "a_osc1_type": 0, "a_osc1_param0": (1.0, F), "a_osc1_param1": (0.5, F), "a_osc1_param2": (0.5, F),
    "a_osc1_param3": (0.0, {"type": "2", "deactivated": "0"}), "a_osc1_param4": (0.0, {"type": "2", "deactivated": "0"}),
    "a_osc1_pitch": (0.0, {"extend_range": "1"}), "a_level_o1": 0.45, "a_mute_o1": 0,
    # osc 2: clean sine sub, same pitch sweep
    "a_osc2_type": 1, "a_osc2_pitch": (0.0, {"extend_range": "1"}), "a_level_o2": 0.9, "a_mute_o2": 0,
    # noise: dark, level rolled by LFO 3 = thunder
    "a_mute_noise": 0, "a_level_noise": 0.0, "a_noisecol": -0.85,
    # low-pass 24 dB: opened by the filter envelope, throbbed by LFO 4
    "a_filter1_type": 2, "a_filter1_cutoff": -24.0, "a_filter1_resonance": 0.25,
    "a_filter1_envmod": 30.0, "a_filter1_keytrack": 0.0,
    "a_ws_type": 1, "a_ws_drive": 5.0,
    "a_env1_attack": log2s(0.004), "a_env1_decay": log2s(2.0), "a_env1_sustain": 0.0, "a_env1_release": log2s(0.8),
    "a_env2_attack": -8.0, "a_env2_decay": log2s(0.9), "a_env2_sustain": 0.0, "a_env2_release": log2s(0.5),
    # LFO 1: one-shot envelope for the pitch sweep
    "a_lfo0_shape": 6, "a_lfo0_unipolar": 1, "a_lfo0_trigmode": 1, "a_lfo0_magnitude": 0.15,
    "a_lfo0_delay": -8.0, "a_lfo0_attack": -8.0, "a_lfo0_hold": -8.0,
    "a_lfo0_decay": log2s(0.35), "a_lfo0_sustain": 0.0, "a_lfo0_release": log2s(0.35),
    # LFO 2: slow triangle on the pulse width
    "a_lfo1_shape": 1, "a_lfo1_rate": 0.0, "a_lfo1_trigmode": 1, "a_lfo1_magnitude": 1.0,
    # LFO 3: random noise, rolls the thunder
    "a_lfo2_shape": 4, "a_lfo2_rate": 3.3, "a_lfo2_unipolar": 1, "a_lfo2_magnitude": 1.0,
    # LFO 4: sine throb on the filter, fading in after the hit
    "a_lfo3_shape": 0, "a_lfo3_rate": 1.6, "a_lfo3_trigmode": 1, "a_lfo3_magnitude": 0.0,
    "a_lfo3_delay": -8.0, "a_lfo3_attack": log2s(0.25), "a_lfo3_hold": -8.0,
    "a_lfo3_decay": 5.0, "a_lfo3_sustain": 1.0, "a_lfo3_release": 5.0,
    # reverb
    "fx7_type": 2, "fx7_p0": -5.0, "fx7_p1": 1, "fx7_p2": 0.9, "fx7_p3": log2s(1.0), "fx7_p4": 0.6,
    "fx7_p5": (-50.0, {"deactivated": "1"}), "fx7_p6": 0.0, "fx7_p7": 0.0,
    "fx7_p8": (20.0, {"deactivated": "0"}), "fx7_p9": 0.08, "fx7_p10": 0.0, "fx7_p11": 0,
}
ROUTES = {
    "a_osc1_pitch":        [(LFO1, 2.0)],               # x12 semitones
    "a_osc2_pitch":        [(LFO1, 2.0)],
    "a_osc1_param1":       [(LFO2, 0.38)],              # pulse width sweep
    "a_filter1_cutoff":    [(LFO4, 16.0), ("electro", 30.0)],
    "a_level_noise":       [(LFO3, 1.0)],
    "a_pitch":             [("depth", -12.0)],
    "a_lfo0_magnitude":    [("sweep", 0.85)],
    "a_lfo3_magnitude":    [("pulse", 1.0)],
    "a_lfo3_rate":         [("rate", 2.4)],             # 3 Hz .. 16 Hz
    "a_lfo1_rate":         [("rate", 2.4)],             # 1 Hz .. 5 Hz
    "a_lfo2_magnitude":    [("thunder", 0.0)],          # placeholder, see below
    "a_level_o1":          [("electro", 0.6)],
    "a_ws_drive":          [("electro", 12.0)],
    "a_env1_decay":        [("length", 2.2)],
    "a_env1_release":      [("length", 2.2)],
    "a_env2_decay":        [("length", 1.5)],
    "fx7_p3":              [("tail", 2.0)],
    "fx7_p9":              [("tail", 0.25)],
}
# thunder scales the noise LFO from silent to full
PARAMS["a_lfo2_magnitude"] = 0.0
ROUTES["a_lfo2_magnitude"] = [("thunder", 1.0)]

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for m in MACROS:
        ap.add_argument(f"--{m}", type=float, default=DEFAULTS[m], metavar="0..1", help=f"{HELP[m]} (default {DEFAULTS[m]})")
    ap.add_argument("--note", type=int, default=31, help="MIDI note (default 31 = G1, 49 Hz)")
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--under", metavar="WAV", help="mix the layer under this explosion WAV instead of writing it alone")
    ap.add_argument("--gain", type=float, default=-8.0, help="layer gain in dB when mixing with --under (default -8)")
    ap.add_argument("--offset", type=float, default=0.0, help="layer start in seconds when mixing with --under")
    ap.add_argument("-o", "--out", default="thunder_bass.wav")
    a = ap.parse_args()
    vals = {m: min(1.0, max(0.0, getattr(a, m))) for m in MACROS}
    out = os.path.abspath(a.out); stem = os.path.splitext(out)[0]; name = os.path.basename(stem)

    e.MACROS, e.PARAMS, e.ROUTES = MACROS, PARAMS, ROUTES
    chunk = e.build_patch(vals, name)
    amp = 2.0 * 2 ** (2.2 * vals["length"])
    rev = 1.0 * 2 ** (2.0 * vals["tail"])
    secs = a.seconds or min(20.0, round(amp * 1.3 + rev + 0.4, 2))
    frames = int(secs * e.SR)
    layer = stem + ".layer.wav" if a.under else out
    cmds = [
        ("track.new", {"kind": "instrument", "format": "stereo", "name": "Bass", "instrument": e.SURGE}),
        ("mix.insert_state", {"track": "Bass", "slot": "instrument", "state": base64.b64encode(chunk).decode()}),
        ("mix.insert", {"track": "Bass", "slot": 0, "plugin": "maximizer", "params": {"threshold": -6.0, "ceiling": -1.0, "release": 120.0}}),
        ("midi.new_clip", {"track": "Bass", "start": 0, "length": frames}),
        ("midi.note_add", {"clip": 2, "pitch": a.note, "start_ticks": 0, "length_ticks": int(amp * 1.2 * 1920), "velocity": 127}),
        ("file.bounce_mix", {"path": layer, "start": 0, "end": frames, "bit_depth": 24, "dither": False}),
    ]
    with tempfile.NamedTemporaryFile("w", suffix=".scs", delete=False) as f:
        f.write("".join(f"{c} {json.dumps(p)}\n" for c, p in cmds))
    r = subprocess.run(["soundcraft-cli", "script", f.name], capture_output=True, text=True)
    os.unlink(f.name)
    if r.returncode: sys.exit(r.stdout[-2000:] + r.stderr[-2000:])
    open(stem + ".fxp", "wb").write(e.fxp(chunk, name))
    if a.under:
        import make_variants as mv
        mv.write(out, mv.mix([(os.path.expanduser(a.under), 0, 0), (layer, a.offset, a.gain)]))
    print(json.dumps({"macros": vals, "seconds": secs, "out": out, "layer": layer}))

if __name__ == "__main__":
    main()
