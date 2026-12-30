# sound-effect

Game sound effects made by an AI agent (Claude Code) driving a DAW:
[SoundCraft](https://getartcraft.com/apps/soundcraft) hosts the
[Surge XT](https://surge-synthesizer.github.io) synth, the agent writes the synth patch, and
every sound is controlled by eight macros.

First subject: explosions, and a deep "thunder bass" layer to put under them.

## What is here

| File | Purpose |
|---|---|
| `explosion.py` | Builds the explosion patch, renders one WAV. Macros: size, punch, heat, crunch, debris, rumble, distance, tail |
| `thunder_bass.py` | Builds the bass layer (pulse wave with width sweep, throbbing filter, rolling low noise) and can mix it under another WAV. Macros: depth, sweep, pulse, rate, thunder, electro, length, tail |
| `make_variants.py` | 20 randomised variants of each of five presets, plus 20 layered and chained combinations |
| `presets/*.fxp` | The patches as Surge XT presets |
| `tools/live_session.py` | Puts the presets on separate tracks in the running app, looping, for tweaking by ear |
| `tools/capture_live.sh` | Records what the speakers play and draws a spectrogram |
| `tools/analyze.py` | Band energy, pitch over time and throb rate of a WAV |
| `surge-init-template.xml` | Surge XT's "Init Sine" factory patch (CC0), the base every patch is derived from |

## Setup

Tested on Linux with SoundCraft 0.21.0 and Surge XT 1.3.4. Needs `python3` with `numpy`, and
`ffmpeg` and PipeWire (`pw-record`) for the tools.

1. Install SoundCraft (`soundcraft` and `soundcraft-cli` on the PATH).
2. Install Surge XT for your user, no root needed: download
   `surge-xt-linux-<version>-pluginsonly.tar.gz` from the
   [Surge XT releases](https://github.com/surge-synthesizer/releases-xt/releases) and copy
   `Surge XT.clap` to `~/.clap/`.
3. Check SoundCraft sees it:
   `soundcraft-cli run --cmd 'engine.clap_plugins={"rescan":true}'`
4. Optional, to give Claude Code the DAW as tools:
   `claude mcp add soundcraft -- soundcraft-cli mcp --automation-read-root ~/sounds --automation-write-root ~/sounds`

## Use

```sh
./explosion.py -o boom.wav                              # default explosion
./explosion.py --size 1 --rumble .9 --tail .7 -o big.wav
./explosion.py --distance 1 --heat .2 -o far.wav
./thunder_bass.py --under boom.wav --gain -10 -o boom_bass.wav
SFX_OUT=./output ./make_variants.py                     # 100 variants + 20 combinations
```

Every macro goes from 0 to 1; `--help` describes each. Noise is random, so rendering the same
settings twice gives two slightly different takes. `make_variants.py` uses a fixed seed for the
macro values, so it reproduces the same set of settings.

To tweak by ear:

```sh
soundcraft --control 7801 &
tools/live_session.py explosion blast_huge thunder_bass
```

Each track gets a **Surge XT** button (View > Edit Window Views > Instruments). In Surge's editor
the macros are the eight named sliders in the top row of the blue routing panel.

## How it works

```
macro values ──> patch XML (template + parameters + modulation routings)
             ──> Surge patch chunk ──> base64 ──> SoundCraft mix.insert_state
             ──> one MIDI note ──> bounce ──> WAV
```

- **The patch is data.** `PARAMS` holds parameter values, `ROUTES` holds which macro moves which
  parameter and by how much. A new sound is a new pair of dictionaries (see `thunder_bass.py`,
  which reuses `explosion.build_patch`).
- **Macros are Surge's own.** SoundCraft has no macro controls, so the eight knobs live inside the
  patch and are visible in Surge's editor.
- **Rendering is headless.** `soundcraft-cli script` runs the engine without a window; a render
  takes about a second.

## Learnings

### SoundCraft 0.21 (pre-alpha)

- The MCP server, the `soundcraft-cli run|script` commands and the running app's control channel
  (`soundcraft --control PORT`, `soundcraft-cli app --port PORT ...`) all expose the same engine
  commands. `soundcraft-cli commands --json` lists them.
- Parameters of **external** plugins cannot be set or automated; `mix.instrument_param` and
  `mix.insert_param` only know the built-in plugins. The only way in is the whole plugin state:
  `mix.insert_state {track, slot: "instrument", state: <base64>}`.
- That state reaches **offline bounces only**. In the running app the live plugin instance keeps
  its initial patch, even after reopening the saved session. A bounce can therefore be right
  while the speakers play something else.
- Workaround for live work: make the patch Surge's default patch before creating the track
  (`tools/live_session.py`).
- Surge XT's **CLAP** build works headless. The **VST3** build loaded but rendered near silence.
- Positions and lengths given as integers are **samples**, not seconds. MIDI ticks are 960 per
  quarter note (1920 per second at 120 bpm).
- Re-assigning the instrument of a live track (`mix.instrument`) left that track silent.
- `soundcraft-cli script --save x.scraft` stores the plugin state in the session file.

### Surge XT

- A patch chunk is `"sub3"` + XML size (uint32 LE) + 24 zero bytes + patch XML. A `.fxp` file is
  that chunk behind a 60-byte header (`CcnK`, size 0, `FPCh`, version 1, `cjs3`, 1, 1, 28-byte
  name, chunk size, big-endian).
- FX slot parameters (`fx7_type`, `fx7_p0`..`fx7_p11` for the first global slot) are absent from a
  patch that does not use the slot; add them.
- Modulation is a child element of the target parameter:
  `<modrouting source="N" depth="D" muted="0" source_index="0"/>`. Sources: macros 1-8 are 7-14,
  voice LFO 1-6 are 17-22. Depth is in the parameter's own unit.
- Units: envelope and LFO times are log2(seconds), LFO rates log2(Hz), filter cutoff is semitones
  from 440 Hz, oscillator pitch with `extend_range="1"` counts in octaves.
- Macro values and names are the `<customcontroller><entry i v label>` elements.
- User patches go in `~/Documents/Surge XT/Patches/<Category>/`.
- The default patch is set in `~/Documents/Surge XT/SurgeXTUserDefaults.xml` with the keys
  `initialPatchName`, `initialPatchCategory` and `initialPatchCategoryType` (`User`). The root
  element must be `<defaults version="1">`; **without the version attribute Surge segfaults and
  takes the host with it.**
- Surge plays without its factory content installed (no wavetables needed for these patches).

### Sound design

- An explosion here is: a sine thump with a fast pitch drop, filtered noise whose low-pass closes
  quickly, a waveshaper, a crackle layer (sample-and-hold noise), a sub sine, and reverb.
- A bass layer that rings for 7 seconds under a 3-second blast dominates the file's energy even
  at -8 dB. Balance by ear, not by peak level.
- Peak-normalising each file does not level-match a set; loudness differs a lot between variants.

## How we work

The agent cannot hear. The loop that made this workable:

1. **Describe the sound in words**, the agent turns it into patch parameters and macro routings.
2. **Render headless, then measure.** Spectrograms the agent can look at, plus numbers: band
   energy, pitch over time, decay time, loudness. Each macro is rendered at 0 and at 1 to prove it
   does something.
3. **A human listens** and says what is wrong. Measurements catch a silent or broken render; they
   do not say whether it sounds good.
4. **Check the live sound separately.** When the app is involved, record the audio output
   (`tools/capture_live.sh`) instead of trusting a bounce. This is what exposed the "everything
   plays a saw wave" bug.
5. **Tweak by ear in Surge's editor**, then report the eight macro values back so they become a
   named preset in a script. Knob changes made in the live app are not reliably saved.
6. **Keep everything reproducible.** Sounds are scripts and a manifest of macro values, not
   hand-edited sessions.

## Status

A first experiment. The sounds were checked by measurement and by one listener; the live-session
tool depends on the workarounds above and may break with other SoundCraft or Surge versions.
