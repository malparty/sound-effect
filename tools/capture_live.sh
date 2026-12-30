#!/bin/sh
# Record what the speakers are actually playing (PipeWire sink monitor) and draw a spectrogram.
# This is how to check the LIVE sound of the app; a bounce goes through a different plugin instance.
# Usage: tools/capture_live.sh out.wav [seconds]
out=${1:?out.wav}; secs=${2:-5}
timeout "$secs" pw-record -P '{ stream.capture.sink=true }' --rate 48000 --channels 2 --format s24 "$out"
ffmpeg -v error -y -i "$out" -lavfi "showspectrumpic=s=900x400:legend=1:scale=log:fscale=log:stop=12000" "${out%.wav}.png"
echo "${out%.wav}.png"
