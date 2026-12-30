#!/usr/bin/env python3
"""Build a session in the RUNNING SoundCraft app with one Surge XT track per preset,
so the macros can be tweaked by ear while a track loops.

Start the app first:  soundcraft --control 7801
Then:                 tools/live_session.py [preset ...]      (default: every presets/*.fxp)

Why the detour: in SoundCraft 0.21 a patch pushed with mix.insert_state reaches
offline bounces only; the live plugin instance keeps Surge's initial patch. So each
preset is copied to Surge's user patch folder and made Surge's *default patch* just
before its track is created. This REPLACES the session open in the app and leaves
Surge's default patch set to the first preset (delete SurgeXTUserDefaults.xml to undo).
"""
import base64, glob, json, os, shutil, subprocess, sys, time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PORT = os.environ.get("SOUNDCRAFT_CONTROL_PORT", "7801")
SURGE_USER = os.path.expanduser("~/Documents/Surge XT")
CATEGORY = "Explosions"
SR, SECONDS, NOTE_SECONDS = 48000, 10, 6

def app(method, params=None):
    r = subprocess.run(["soundcraft-cli", "app", "--port", PORT, "--compact", method, json.dumps(params or {})],
                       capture_output=True, text=True)
    if r.returncode: sys.exit(f"{method}: {r.stdout}{r.stderr}")
    return json.loads(r.stdout) if r.stdout.strip() else {}

def set_default_patch(name):
    # version="1" is required: without it Surge segfaults and takes the host down.
    open(os.path.join(SURGE_USER, "SurgeXTUserDefaults.xml"), "w").write(f'''<?xml version="1.0" encoding="UTF-8"?>
<defaults version="1">
  <default key="initialPatchName" value="{name}" type="1"/>
  <default key="initialPatchCategory" value="{CATEGORY}" type="1"/>
  <default key="initialPatchCategoryType" value="User" type="1"/>
</defaults>
''')

def main():
    names = sys.argv[1:] or sorted(os.path.basename(f)[:-4] for f in glob.glob(os.path.join(ROOT, "presets", "*.fxp")))
    dest = os.path.join(SURGE_USER, "Patches", CATEGORY)
    os.makedirs(dest, exist_ok=True)
    app("transport.stop")
    app("session.new", {"name": "sfx_live"})
    for n in names:
        fxp = os.path.join(ROOT, "presets", n + ".fxp")
        shutil.copy(fxp, dest)
        set_default_patch(n)
        app("track.new", {"kind": "instrument", "format": "stereo", "name": n, "instrument": "clap:org.surge-synth-team.surge-xt"})
        time.sleep(2)                                   # the instance is created off the audio thread
        chunk = open(fxp, "rb").read()[60:]             # same patch as state, so bounces match
        app("mix.insert_state", {"track": n, "slot": "instrument", "state": base64.b64encode(chunk).decode()})
        app("mix.insert", {"track": n, "slot": 0, "plugin": "maximizer", "params": {"threshold": -9.0, "ceiling": -1.0, "release": 80.0}})
        clip = app("midi.new_clip", {"track": n, "start": 0, "length": SECONDS * SR})["clip"]
        note = 31 if "thunder" in n or "electro" in n else 36
        app("midi.note_add", {"clip": clip, "pitch": note, "start_ticks": 0, "length_ticks": NOTE_SECONDS * 1920, "velocity": 127})
    set_default_patch(names[0])
    app("view.edit_instruments", {"value": True})       # shows the Surge XT button on each track
    app("options.solo_mode", {"mode": "sip", "latch": False, "xor": True})
    app("mix.solo", {"tracks": [names[0]], "value": True, "exclusive": True})
    app("options.loop_playback", {"value": True})
    app("edit.select", {"tracks": [names[0]], "start": 0, "end": SECONDS * SR})
    app("transport.play")
    print("looping", names[0], "- solo another track to switch")

if __name__ == "__main__":
    main()
