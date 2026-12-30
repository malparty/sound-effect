#!/usr/bin/env python3
"""Measure a rendered WAV: band energy, strongest low peaks over time, amplitude throb.
Usage: tools/analyze.py file.wav"""
import sys, numpy as np
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)), '..')); import make_variants as mv
x=mv.read(sys.argv[1]).mean(1); sr=48000
S=np.abs(np.fft.rfft(x))**2; fr=np.fft.rfftfreq(len(x),1/sr)
bands=[(0,40),(40,80),(80,160),(160,400),(400,2000),(2000,24000)]
print('energy %: '+'  '.join(f'{a}-{b}Hz {100*S[(fr>=a)&(fr<b)].sum()/S.sum():.1f}' for a,b in bands))
w=16384
for t in (0.0,0.1,0.3,0.6,1.0,2.0,3.0):
    s=x[int(t*sr):int(t*sr)+w]
    if len(s)<w: break
    A=np.abs(np.fft.rfft(s*np.hanning(w))); f=np.fft.rfftfreq(w,1/sr); k=A[:600].argsort()[-3:][::-1]
    print(f't={t:.1f}s peaks Hz', [round(float(f[i]),1) for i in k], 'rms dB %.1f'%(20*np.log10(np.sqrt((s**2).mean())+1e-12)))
h=480; env=np.sqrt((x[:len(x)//h*h].reshape(-1,h)**2).mean(1)); seg=env[30:330]; seg=seg/ (np.convolve(seg,np.ones(25)/25,'same')+1e-9)-1
E_=np.abs(np.fft.rfft(seg*np.hanning(len(seg)))); ef=np.fft.rfftfreq(len(seg),h/sr); k=E_[2:].argmax()+2
print('amplitude throb: %.1f Hz, depth (std of env ratio) %.2f'%(ef[k], seg.std()))
