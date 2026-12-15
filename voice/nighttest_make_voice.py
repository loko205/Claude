"""Night-format style test: Kokoro am_puck voice + word timings + a quiet drone bed.
Run from repo root: python3 voice/nighttest_make_voice.py -> remotion/public/nighttest/{mix.wav,words.json}
"""
import json, re, os
import numpy as np, soundfile as sf
from scipy.signal import butter, lfilter
from kokoro_onnx import Kokoro

K = Kokoro("/home/claude/tts/kokoro.onnx", "/home/claude/tts/voices.bin")
SP = 1.04  # slower than the explainer shorts: horror wants air
OUT = "remotion/public/nighttest"
SEG = [  # id, text, pause after (s)
    ("a1", "Midnight.", 0.28),
    ("a2", "Two miles from shore.", 0.45),
    ("b1", "You paddle.", 0.38),
    ("b2", "And something under the raft paddles back.", 0.7),
    ("c1", "Rule one.", 0.22),
    ("c2", "Never look at the water.", 1.3),
]
SR = 24000


def synth(text):
    s, _ = K.create(text, voice="am_puck", speed=SP, lang="en-us")
    s = s.astype(np.float32)
    a = np.abs(s)
    idx = np.where(a > 0.01 * a.max())[0]
    return s[max(0, idx[0] - 200):min(len(s), idx[-1] + 400)]


def snap(sig, t, win=0.07):
    hop = int(0.01 * SR)
    lo, hi = max(0, int((t - win) * SR)), min(len(sig), int((t + win) * SR))
    best, bt = 1e9, t
    for i in range(lo, max(lo + 1, hi - hop), hop // 2):
        e = float(np.mean(sig[i:i + hop] ** 2))
        if e < best:
            best, bt = e, (i + hop / 2) / SR
    return bt


os.makedirs(OUT, exist_ok=True)
lead = 0.35
out = [np.zeros(int(SR * lead), np.float32)]
t = lead
words = []
for sid, text, pause in SEG:
    s = synth(text)
    d = len(s) / SR
    toks = re.findall(r"[\w'\-]+[.,?!:]?", text)
    ends = []
    for i in range(1, len(toks)):
        ends.append(min(d, len(synth(" ".join(toks[:i]).rstrip(","))) / SR - 0.015))
    ends.append(d)
    fixed, prev = [], 0.0
    for e in ends[:-1]:
        e = snap(s, max(prev + 0.06, e))
        fixed.append(max(prev + 0.06, min(e, d - 0.05)))
        prev = fixed[-1]
    fixed.append(d)
    st = 0.0
    for tok, e in zip(toks, fixed):
        words.append(dict(word=re.sub(r"[.,?!:]$", "", tok), start=round(t + st, 3), end=round(t + e, 3), seg=sid,
                          punct=tok[-1] if tok[-1] in ".,?!:" else ""))
        st = e
    out.append(s)
    out.append(np.zeros(int(SR * pause), np.float32))
    t += d + pause

voice = np.concatenate(out)
voice = voice / np.abs(voice).max() * 0.89
n = len(voice)
tt = np.arange(n) / SR
rng = np.random.default_rng(7)
# drone: two detuned low sines + slow swell, plus low-passed noise as distant water
drone = 0.5 * np.sin(2 * np.pi * 55 * tt) + 0.35 * np.sin(2 * np.pi * 55.7 * tt) + 0.25 * np.sin(2 * np.pi * 82.4 * tt)
drone *= 0.6 + 0.4 * np.sin(2 * np.pi * 0.11 * tt)
b, a = butter(2, 500 / (SR / 2))
water = lfilter(b, a, rng.standard_normal(n)) * (0.5 + 0.5 * np.sin(2 * np.pi * 0.35 * tt + 1.0)) ** 2
bed = 0.10 * drone + 0.22 * water
fade = np.minimum(1, np.minimum(tt / 0.4, (tt[-1] - tt) / 0.6))
mix = voice + bed * fade
mix = mix / np.abs(mix).max() * 0.92
sf.write(f"{OUT}/mix.wav", mix.astype(np.float32), SR)
json.dump(words, open(f"{OUT}/words.json", "w"), indent=1)
print("total", round(t, 2), "s  frames", int(np.ceil(t * 30)), " words", len(words))
for w in words:
    print(w["seg"], w["word"], w["start"], w["end"])
