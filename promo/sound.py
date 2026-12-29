"""Make the film's music and sound effects from nothing, and lay them under out/film.mp4.

    python3 sound.py                 # out/film.mp4 + cues.csv -> out/promo.mp4
    python3 sound.py --stems DIR     # also music.wav, sfx.wav and mix.wav

Every sound is computed here, so there is no sample or licence to look after. Needs numpy
and ffmpeg. Effects are placed by cues.csv, which film.js writes: move a scene and its
effects follow. The music is written against the same 120 bpm grid (a beat is 0.5 s).

The harmony tells the story too. D minor while nothing stops the model; F major once a
person has opened the gate. At "부산" the cadence that should land on F lands on D flat
instead, and the product name puts it right.
"""

from __future__ import annotations

import csv
import subprocess
import sys
import wave
from functools import lru_cache
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
SR = 48000
LENGTH = 78.0
N = int(SR * LENGTH)
TAU = 2 * np.pi
rng = np.random.default_rng(1207)


# ---- small tools --------------------------------------------------------------
def hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def clock(dur: float) -> np.ndarray:
    return np.arange(int(dur * SR)) / SR


def edges(x: np.ndarray, attack: float = 0.002, release: float = 0.01) -> np.ndarray:
    a, r = max(1, int(attack * SR)), max(1, int(release * SR))
    x = x.copy()
    ramp = 0.5 - 0.5 * np.cos(np.pi * np.arange(a) / a)
    x[:a] = (x[:a].T * ramp[: len(x[:a])]).T
    fall = 0.5 + 0.5 * np.cos(np.pi * np.arange(r) / r)
    x[-r:] = (x[-r:].T * fall[-len(x[-r:]):]).T
    return x


def shaped(x: np.ndarray, gain) -> np.ndarray:
    """Filter by a gain curve over frequency; gain(f) takes Hz."""
    size = len(x) + 2048
    f = np.fft.rfftfreq(size, 1 / SR)
    return np.fft.irfft(np.fft.rfft(x, size, axis=0).T * gain(f), size).T[: len(x)]


def band(x, lo=None, hi=None, order=4):
    def gain(f):
        g = np.ones_like(f)
        if lo:
            g /= np.sqrt(1 + (lo / np.maximum(f, 1e-3)) ** (2 * order))
        if hi:
            g /= np.sqrt(1 + (f / hi) ** (2 * order))
        return g
    return shaped(x, gain)


def moving(x: np.ndarray, gain, size: int = 1024) -> np.ndarray:
    """Filter that changes with time; gain(t, f) for frame times t[:,None] and f[None,:]."""
    hop = size // 4
    win = np.hanning(size + 1)[:-1]
    pad = np.concatenate([np.zeros(size), x, np.zeros(size * 2)])
    count = (len(pad) - size) // hop
    out = np.zeros(len(pad))
    f = np.fft.rfftfreq(size, 1 / SR)[None, :]
    for start in range(0, count, 2048):
        i = np.arange(start, min(count, start + 2048))
        frames = pad[i[:, None] * hop + np.arange(size)[None, :]] * win
        t = ((i * hop + size / 2 - size) / SR)[:, None]
        done = np.fft.irfft(np.fft.rfft(frames, axis=1) * gain(t, f), size, axis=1) * win
        for k, j in enumerate(i):
            out[j * hop: j * hop + size] += done[k]
    return out[size: size + len(x)] / 1.5


def noise(dur: float) -> np.ndarray:
    return rng.standard_normal(int(dur * SR))


def swoosh(dur, freqs, width=0.7, peak=0.5, sharp=2.0, pan=(-0.6, 0.6)):
    """Air moving past: noise in a band that glides through `freqs`, loudest at `peak`."""
    points = np.linspace(0, dur, len(freqs))

    def gain(t, f):
        centre = np.exp(np.interp(t, points, np.log(freqs)))
        return np.exp(-0.5 * (np.log2(np.maximum(f, 20) / centre) / width) ** 2)
    t = clock(dur) / dur
    env = np.where(t < peak, (t / peak) ** sharp, np.clip((1 - t) / (1 - peak), 0, 1) ** sharp)
    left, right = (moving(noise(dur), gain)[: len(t)] * env for _ in range(2))
    p = np.linspace(pan[0], pan[1], len(t))
    x = np.stack([left * np.cos((p + 1) * np.pi / 4), right * np.sin((p + 1) * np.pi / 4)], 1)
    return edges(x / (np.abs(x).max() + 1e-9))


class Track:
    """Two stereo buffers: what is heard directly, and what is sent to the room."""

    def __init__(self):
        self.dry = np.zeros((N, 2))
        self.wet = np.zeros((N, 2))

    def put(self, at: float, x: np.ndarray, gain: float = 1.0, pan: float = 0.0, wet: float = 0.0):
        if x.ndim == 1:
            x = np.stack([x * np.cos((pan + 1) * np.pi / 4), x * np.sin((pan + 1) * np.pi / 4)], 1) * 1.2
        i = int(round(at * SR))
        if i < 0:
            x, i = x[-i:], 0
        x = x[: N - i] * gain
        self.dry[i: i + len(x)] += x
        if wet:
            self.wet[i: i + len(x)] += x * wet

    def each(self, fn):
        self.dry, self.wet = fn(self.dry), fn(self.wet)

    def tape_stop(self, at: float, dur: float):
        """Slow to a halt as if someone put a hand on the reel, then nothing."""
        def halt(x):
            i, n = int(at * SR), int(dur * SR)
            rate = (1 - np.arange(n) / n) ** 1.2
            pos = i + np.cumsum(rate)
            base = np.arange(N)
            slow = np.stack([np.interp(pos, base, x[:, c]) for c in (0, 1)], 1)
            out = x.copy()
            out[i: i + n] = slow * np.linspace(1, 0.5, n)[:, None]
            out[i: i + n] = edges(out[i: i + n], 0.0001, 0.05)
            out[i + n:] = 0
            return out
        self.each(halt)


# ---- instruments --------------------------------------------------------------
@lru_cache(None)
def mallet(m: float, dur: float = 1.4) -> np.ndarray:
    """Wooden and round, near a marimba. It carries the tune."""
    f, t = hz(m), clock(dur)
    ring = float(np.clip(0.42 * (f / 440) ** -0.6, 0.12, 0.9))
    x = (np.sin(TAU * f * t) * np.exp(-t / ring)
         + 0.24 * np.sin(TAU * 3.93 * f * t) * np.exp(-t / (ring * 0.2))
         + 0.07 * np.sin(TAU * 9.2 * f * t) * np.exp(-t / 0.02)
         + 0.10 * np.sin(TAU * 2 * f * t) * np.exp(-t / (ring * 0.6)))
    knock = band(noise(0.03), 500, 3500) * np.exp(-clock(0.03) / 0.005)
    x[: len(knock)] += 0.12 * knock
    return edges(x, 0.0012, 0.05)


@lru_cache(None)
def bell(m: float, dur: float = 2.6) -> np.ndarray:
    f, t = hz(m), clock(dur)
    x = sum(a * np.sin(TAU * f * r * t + p) * np.exp(-t / d) for r, a, d, p in
            ((1, 1, 0.9, 0), (2.0, 0.42, 0.6, 1), (3.01, 0.2, 0.34, 2), (4.17, 0.11, 0.2, 3), (5.43, 0.05, 0.12, 4))
            if f * r < 18000)
    return edges(x, 0.002, 0.2)


@lru_cache(None)
def pluck(m: float, bright: float = 1.0, dur: float = 0.5) -> np.ndarray:
    """A short synth string: the higher the partial, the sooner it is gone."""
    f, t = hz(m), clock(dur)
    x = np.zeros_like(t)
    for k in range(1, int(min(28, 15000 / f)) + 1):
        x += np.sin(TAU * f * k * t + k * 0.7) / k * np.exp(-t * (5 + 5.5 * k / bright))
    return edges(x, 0.0015, 0.05)


@lru_cache(None)
def low(m: float, dur: float) -> np.ndarray:
    f, t = hz(m), clock(dur)
    x = (np.sin(TAU * f * t) + 0.55 * np.sin(TAU * 2 * f * t) * np.exp(-t * 3)
         + 0.32 * np.sin(TAU * 3 * f * t) * np.exp(-t * 6) + 0.16 * np.sin(TAU * 4 * f * t) * np.exp(-t * 9)
         + 0.08 * np.sin(TAU * 5 * f * t) * np.exp(-t * 12))
    return edges(np.tanh(1.3 * x) * np.exp(-t / 0.9), 0.004, 0.06)


def pad(notes, dur, bright=(900, 900), attack=0.5, release=0.8) -> np.ndarray:
    """Soft saws, each a little out of tune with the others, under a filter that opens."""
    t = clock(dur + release)
    cut = 1.5 * np.exp(np.interp(t, [0, dur], np.log(bright)))
    out = np.zeros((len(t), 2))
    for m in notes:
        for c in (0, 1):
            for cents in (-7, 0.8, 6):
                f = hz(m + (cents + (1.6 if c else -1.6)) / 100)
                for k in range(1, int(min(18, 9000 / f)) + 1):
                    out[:, c] += np.sin(TAU * f * k * t + rng.uniform(0, TAU)) / k / np.sqrt(1 + (f * k / cut) ** 4)
    env = np.minimum(1, t / attack) ** 1.5 * np.clip((dur + release - t) / release, 0, 1) ** 1.5
    return out * env[:, None] / (3 * len(notes) ** 0.5)


@lru_cache(None)
def kick(weight: float = 1.0) -> np.ndarray:
    t = clock(0.42)
    f = 47 + 95 * np.exp(-t / 0.026) + 260 * np.exp(-t / 0.004)
    x = np.sin(TAU * np.cumsum(f) / SR) * np.exp(-t / (0.13 * weight))
    tap = band(noise(0.42), 1500, 7000) * np.exp(-t / 0.003)
    return edges(np.tanh(1.5 * x) + 0.12 * tap, 0.0006, 0.05)


@lru_cache(None)
def hat(ring: float) -> np.ndarray:
    t = clock(ring * 7)
    return edges(band(noise(ring * 7), 7500, 15000) * np.exp(-t / ring), 0.0008, 0.01)


@lru_cache(None)
def snap() -> np.ndarray:
    t = clock(0.3)
    x = sum(np.where(t >= d, np.exp(-np.maximum(t - d, 0) / 0.006), 0) for d in (0, 0.011, 0.021))
    x = x + 1.1 * np.where(t >= 0.03, np.exp(-np.maximum(t - 0.03, 0) / 0.055), 0)
    return edges(band(noise(0.3), 950, 5200) * x, 0.0006, 0.03)


# ---- the music ----------------------------------------------------------------
D, B, F, C = "Dm", "Bb", "F", "C"
CHORD = {  # bass, pad, arpeggio
    "Dm": (38, (50, 57, 60, 65), (62, 65, 69, 74)),
    "Bb": (34, (46, 53, 57, 62), (62, 65, 70, 74)),
    "F": (29, (53, 57, 60, 67), (60, 65, 69, 72)),
    "C": (36, (48, 55, 62, 64), (60, 64, 67, 72)),
    "Gm": (31, (43, 53, 58, 62), (58, 62, 67, 70)),
    "Csus": (36, (48, 55, 58, 65), (58, 60, 65, 70)),
    "Db": (37, (49, 56, 60, 65), (61, 65, 68, 73)),
}
TUNE = {  # eighths of a bar: three, three, two, and a pick-up
    "F": ((0, 69), (3, 72), (6, 77), (7, 76)),
    "C": ((0, 67), (3, 72), (6, 76), (7, 74)),
    "Dm": ((0, 65), (3, 69), (6, 74), (7, 72)),
    "Bb": ((0, 74), (3, 72), (6, 70), (7, 72)),
}


def music():
    drums, tone, lead, build, loop, naive = (Track() for _ in range(6))
    kicks: list[float] = []

    def hit(t, gain=0.62, weight=1.0, on=None):
        (on or drums).put(t, kick(weight), gain, wet=0.02)
        if on is None:
            kicks.append(t)

    def groove(a, b, level=1.0, four=True, claps=True, skip=()):
        for i in range(int(round((b - a) / 0.25))):
            t = a + i * 0.25
            if any(x <= t < y for x, y in skip):
                continue
            beat = int(round(t / 0.25)) % 8
            if beat % 2 == 0 and (four or beat in (0,)):
                hit(t, 0.62 * level)
            if claps and beat in (2, 6):
                drums.put(t, snap(), 0.30 * level, pan=0.08, wet=0.35)
            drums.put(t, hat(0.045 if beat % 2 else 0.016), (0.21 if beat % 2 else 0.12) * level, pan=0.25)
            drums.put(t + 0.125, hat(0.012), 0.075 * level, pan=-0.3)

    def arp(name, a, b, gain, bright=1.0, on=None):
        notes = CHORD[name][2]
        order = (0, 2, 1, 3, 2, 1, 3, 2)
        for i in range(int(round((b - a) / 0.125))):
            accent = 1.0 if i % 4 == 0 else 0.66 if i % 2 == 0 else 0.5
            (on or tone).put(a + i * 0.125, pluck(notes[order[i % 8]], bright * 2.2), gain * accent,
                             pan=0.45 if i % 2 else -0.45, wet=0.28)

    def bass(name, a, b, gain=0.34, held=False):
        root = CHORD[name][0]
        root += 12 if root < 33 else 0
        if held:
            return tone.put(a, low(root, b - a), gain)
        for i in (0, 3, 6):
            t = a + i * 0.25
            if t < b:
                tone.put(t, low(root, 0.62 if i < 6 else 0.42), gain)

    def tune(name, a, gain=0.3, up=0, until=99.0):
        for i, m in TUNE[name]:
            t = a + i * 0.25
            if t < until:
                lead.put(t, mallet(m + up), gain * (0.72 if i == 7 else 1), pan=-0.1, wet=0.3)
                lead.put(t, mallet(m + up + 12), gain * 0.16, pan=0.3, wet=0.4)

    # 0-10: it sounds sure of itself, until the camera steps back.
    tone.put(0, pad((38, 45, 50), 6.2, (260, 700), 0.9, 1.2), 0.20, wet=0.4)
    for i in range(16):
        t = 2 + i * 0.25
        naive.put(t, low(38 if t < 4 else 34 if t < 5 else 41, 0.2), 0.30 if i % 2 == 0 else 0.18)
        naive.put(t, hat(0.014), 0.13 if i % 2 else 0.07, pan=0.25)
        if i % 2 == 0:
            hit(t, 0.40, 0.8, on=naive)
    for t, chord in ((4.0, (58, 62, 65, 70)), (4.75, (57, 60, 65, 69)), (5.5, (57, 60, 65, 72))):
        for j, m in enumerate(chord):
            naive.put(t + j * 0.018, mallet(m), 0.17, pan=(j - 1.5) * 0.3, wet=0.35)
    naive.tape_stop(5.95, 0.75)
    tone.put(6.4, pad((26, 38, 45, 52), 3.4, (420, 240), 0.7, 0.9), 0.30, wet=0.5)

    # 10-14: faster and faster at the sign.
    for i in range(14):
        t = 10 + i * 0.25
        build.put(t, low(38, 0.21), 0.22 + i * 0.010)
        build.put(t, pluck(62 + (0, 3, 7, 3)[i % 4], 0.5 + i * 0.12), 0.07 + i * 0.010, pan=-0.3 if i % 2 else 0.3, wet=0.3)
        build.put(t + 0.125, pluck(50, 0.5 + i * 0.12), 0.06 + i * 0.010, wet=0.2)
        build.put(t, hat(0.014), 0.05 + i * 0.012, pan=0.2)
    for t in (10, 11, 12, 12.5, 13, 13.25):
        hit(t, 0.5, on=build)
    build.put(10, pad((50, 53, 57), 3.5, (300, 3800), 0.6, 0.1), 0.17, wet=0.3)
    build.tape_stop(13.42, 0.36)

    # 14-20: the slam has the room to itself, then the name.
    tone.put(14.9, pad((26, 38, 45), 1.6, (180, 300), 1.0, 0.8), 0.26, wet=0.4)
    tone.put(16.5, pad((38, 53, 57, 60, 64), 1.9, (500, 1500), 0.12, 0.7), 0.34, wet=0.5)
    tone.put(18.5, pad((34, 53, 57, 62, 65), 1.6, (1200, 1500), 0.15, 0.9), 0.32, wet=0.5)
    tone.put(16.5, low(38, 1.9), 0.34)
    tone.put(18.5, low(34, 1.5), 0.34)
    for t, m in ((16.5, 69), (17.25, 74), (18.0, 77), (18.5, 76), (19.25, 72), (20.0, 69)):
        lead.put(t, mallet(m), 0.32, pan=-0.1, wet=0.45)
        lead.put(t, bell(m + 12), 0.035, pan=0.3, wet=0.6)

    # 20-32: the plan is with a person. Unhurried.
    for a, name in ((20, D), (22, B), (24, F), (26, C)):
        tone.put(a, pad(CHORD[name][1], 2, (900, 1300), 0.15, 0.4), 0.20, wet=0.35)
        bass(name, a, a + 2, 0.28)
        arp(name, a, a + 2 if a < 26 else 27.5, 0.075, 0.6)
    for a, name in ((22, B), (24, F)):
        tune(name, a, 0.20)
    groove(21, 27.5, 0.62, four=False)
    # The model tries to approve itself: the floor goes.
    tone.put(27.6, pad((38, 45, 50, 56), 2.2, (500, 700), 0.4, 0.6), 0.28, wet=0.4)
    tone.put(30.0, pad(CHORD["Csus"][1], 1.0, (600, 1600), 0.4, 0.25), 0.26, wet=0.4)
    tone.put(31.0, pad(CHORD["C"][1], 1.0, (1500, 6000), 0.05, 0.15), 0.26, wet=0.4)
    tone.put(31.0, low(36, 0.95), 0.32)
    for i in range(8):
        drums.put(31.5 + i * 0.0625, snap(), 0.03 + i * 0.012, wet=0.3)

    # 32-44.5: daylight.
    run = ((32, F), (34, C), (36, D), (38, B), (40, F), (42, C), (44, D))
    for a, name in run:
        end = min(a + 2, 44.75)
        tone.put(a, pad(CHORD[name][1], end - a, (1500, 2300), 0.04, 0.2), 0.21, wet=0.3)
        bass(name, a, end)
        arp(name, a, end, 0.085, 1.1)
        tune(name, a, 0.30, until=44.6)
    groove(32, 44.75, skip=((36.5, 37.0), (41.5, 42.0)))
    # 44.75-48.5: held. The same song through a closed door.
    tone.put(44.75, pad((50, 57, 60, 65), 1.35, (900, 900), 0.1, 0.4), 0.30, wet=0.4)
    tone.put(46, pad(CHORD[B][1], 2.0, (900, 900), 0.2, 0.4), 0.30, wet=0.4)
    tone.put(48, pad(CHORD[C][1], 2.0, (900, 4000), 0.2, 0.2), 0.27, wet=0.4)
    bass(B, 46, 48, 0.30, held=True)
    arp(D, 45, 46, 0.07); arp(B, 46, 48, 0.07); arp(C, 48, 50, 0.085, 1.1)
    bass(C, 48.5, 50, 0.30, held=True)
    groove(48.75, 50, 0.8)

    # 50-55.5: read what was done, and say so.
    for a, b, name in ((50, 52, B), (52, 53.5, C), (53.5, 55.5, F)):
        tone.put(a, pad(CHORD[name][1], b - a, (1300, 1900), 0.05, 0.3), 0.23, wet=0.35)
        bass(name, a, b, 0.30, held=name == C)
        arp(name, a, b, 0.07, 0.8)
    tune(B, 50, 0.24); tune(F, 53.5, 0.28, until=55.4)
    groove(50, 53.5, 0.66, four=False)
    groove(54, 55.5, 0.85)

    # 55.5-58.2: stuck on one bar, each time shorter and higher; then the breaker.
    phrase = (64, 67, 70, 72, 70, 67)
    for start, span, up, gain in ((55.5, 1.5, 0, 0.26), (57.0, 1.0, 1, 0.30), (58.0, 0.5, 2, 0.34)):
        for i, m in enumerate(phrase * 2):
            t = start + i * span / 12
            loop.put(t, mallet(m + up), gain * (1 if i % 6 == 0 else 0.7), pan=np.sin(TAU * i / 12) * 0.7, wet=0.2)
            loop.put(t, pluck(m + up - 12, 1.3), gain * 0.3, pan=-np.sin(TAU * i / 12) * 0.7, wet=0.2)
        for i in range(3):
            loop.put(start + i * span / 3, low(36 + up, span / 3 * 0.9), 0.32)
            hit(start + i * span / 3, 0.55, on=loop)
            loop.put(start + (i + 0.5) * span / 3, hat(0.02), 0.18, pan=0.3)
    loop.tape_stop(58.2, 0.85)

    # 58.6-63: quiet, while a person reads.
    tone.put(58.9, pad((31, 43, 50, 53, 58), 2.1, (350, 600), 0.9, 0.7), 0.27, wet=0.5)
    tone.put(61.0, pad((36, 48, 55, 58, 65), 1.9, (600, 2600), 0.5, 0.12), 0.25, wet=0.5)
    for t, m in ((60, 70), (60.75, 69), (61.5, 67)):
        lead.put(t, mallet(m), 0.17, wet=0.6)

    # 63-68: nothing to install.
    for a, b, name in ((63, 64, F), (64, 66, B), (66, 68, C)):
        tone.put(a, pad(CHORD[name][1], b - a, (1800, 2600), 0.03, 0.2), 0.22, wet=0.3)
        bass(name, a, b, held=a == 63)
        arp(name, a, b, 0.085, 1.2)
    for i, m in ((0, 69), (2, 77), (3, 76)):
        lead.put(63 + i * 0.25, mallet(m), 0.30, wet=0.3)
    tune(B, 64, 0.30); tune(C, 66, 0.30, until=67.9)
    groove(63, 67.75)
    drums.put(67.75, snap(), 0.16, wet=0.4)

    # 68-73: everything points at F ... and it turns aside.
    tone.put(68.3, pad(CHORD["Csus"][1], 2.2, (700, 2400), 0.5, 0.12), 0.24, wet=0.4)
    for i in range(9):
        t = 68.5 + i * 0.25
        tone.put(t, low(36, 0.2), 0.20 + i * 0.012)
        tone.put(t, pluck((60, 65, 67, 70)[i % 4], 0.7 + i * 0.05), 0.07 + i * 0.006, pan=0.3 if i % 2 else -0.3, wet=0.3)
    for t, m in ((69.25, 67), (69.5, 70), (69.75, 72), (70.25, 76)):
        lead.put(t, mallet(m), 0.30, wet=0.35)
    tone.put(71.05, pad(CHORD["Db"][1], 1.05, (1500, 700), 0.03, 0.5), 0.27, wet=0.5)
    tone.put(71.05, low(37, 0.9), 0.34)

    # 73-78: home.
    for t, m in ((72.5, 72), (72.75, 76)):
        lead.put(t, mallet(m), 0.28, wet=0.4)
    tone.put(73, pad((41, 53, 57, 60, 67, 72), 3.2, (2600, 900), 0.03, 1.7), 0.30, wet=0.5)
    tone.put(73, low(41, 3.0), 0.34); tone.put(73, low(29, 3.0), 0.30)
    hit(73, 0.62)
    for t, m, g in ((73, 77, 0.34), (73.75, 72, 0.24), (74.5, 69, 0.24), (74.75, 72, 0.2), (75.0, 77, 0.26), (75.5, 81, 0.18)):
        lead.put(t, mallet(m), g, pan=-0.1, wet=0.5)
        lead.put(t, bell(m + 12), g * 0.10, pan=0.3, wet=0.7)

    # The kick makes room for itself.
    now = np.arange(N) / SR
    dip = np.ones(N)
    for t in kicks:
        i, n = int(t * SR), int(0.4 * SR)
        x = clock(0.4)[: N - i]
        dip[i: i + n] *= 1 - 0.5 * np.exp(-x / 0.085)
    tone.each(lambda x: x * dip[:, None])

    # The door that closes and opens over the whole band.
    door = ((0, 1200), (2, 2500), (5, 9000), (6.4, 9000), (6.5, 1200), (10, 1600), (13.4, 14000), (16.5, 9000),
            (27.3, 9000), (27.7, 1300), (30.6, 1500), (31.0, 5000), (31.45, 17000),
            (36.44, 17000), (36.5, 700), (36.75, 900), (37.0, 17000),
            (41.44, 17000), (41.5, 700), (41.75, 900), (42.0, 17000),
            (44.6, 17000), (45.0, 620), (48.4, 760), (48.75, 4000), (49.4, 17000),
            (58.9, 17000), (59.0, 1500), (62.3, 2200), (63.0, 17000), (78, 17000))
    at, cut = np.array(door).T

    def close(x):
        gain = lambda t, f: 1 / np.sqrt(1 + (f / np.exp(np.interp(t, at, np.log(cut)))) ** 6)
        return np.stack([moving(x[:, c], gain, 2048) for c in (0, 1)], 1)

    whole = Track()
    whole.dry = sum(t.dry for t in (drums, tone, lead, build, loop, naive))
    whole.wet = sum(t.wet for t in (drums, tone, lead, build, loop, naive))
    whole.each(close)
    fade = np.interp(now, [0, 0.4, 76.2, 77.9], [0, 1, 1, 0])[:, None] ** 1.5
    whole.each(lambda x: x * fade)
    return whole


# ---- the effects ---------------------------------------------------------------
def thud(f0, f1, dur, fall=0.05, ring=None):
    t = clock(dur)
    f = f1 + (f0 - f1) * np.exp(-t / fall)
    return edges(np.tanh(1.6 * np.sin(TAU * np.cumsum(f) / SR) * np.exp(-t / (ring or dur / 4))), 0.001, 0.05)


def key(hard=1.0):
    t = clock(0.06)
    x = band(noise(0.06), rng.uniform(1300, 2100), rng.uniform(4500, 7500)) * np.exp(-t / 0.0045)
    return edges(x * hard + 0.5 * np.sin(TAU * rng.uniform(170, 230) * t) * np.exp(-t / 0.012), 0.0006, 0.01)


def effects(cues):
    fx = Track()
    seen: dict[str, int] = {}

    def nth(name):
        seen[name] = seen.get(name, -1) + 1
        return seen[name]

    def typing(t, i):
        times = [0.2 + k * 1.2 / 22 for k in range(22)] if i == 0 else [45.5 + k * 0.055 for k in range(17)]
        for k, at in enumerate(times):
            fx.put(at, key(rng.uniform(0.7, 1.0)), 0.30, pan=-0.35 + 0.7 * k / len(times), wet=0.08)

    def type_fast(t, i):
        for k in range(22):
            fx.put(t + k * 0.02, key(0.8), 0.20, pan=-0.5 + k / 22, wet=0.08)
        fx.put(t + 0.44, thud(150, 70, 0.3), 0.30, wet=0.2)

    def whoosh(t, i):
        big = i > 0
        fx.put(t - 0.12, swoosh(0.75, (250, 1400, 700) if not big else (300, 2600, 900), 0.8, 0.45), 0.30 if not big else 0.36, wet=0.25)

    def whoosh_back(t, i):
        fx.put(t - 0.05, swoosh(1.15, (1800, 500, 160), 0.9, 0.35, pan=(0.4, -0.4)), 0.42, wet=0.4)

    def tick(t, i):
        if i < 4:                                      # the four claims: neat, and hollow
            fx.put(t, mallet((62, 65, 69, 74)[i]), 0.34, wet=0.2)
            fx.put(t, key(0.6), 0.16)
        else:
            fx.put(t, mallet((77, 81, 84)[i - 4]), 0.24, pan=-0.3, wet=0.3)
            fx.put(t, key(0.5), 0.12, pan=-0.3)

    def error_soft(t, i):
        for m in ((57, 58), (56, 57), (55, 56), (53, 54))[i]:
            fx.put(t, pluck(m - 12, 0.5), 0.34, pan=-0.45 + i * 0.3, wet=0.35)
        fx.put(t, thud(130, 62, 0.25), 0.26, pan=-0.45 + i * 0.3, wet=0.2)

    def low_hit(t, i):
        fx.put(t, thud(95, 36.7, 2.2, 0.06, 0.55), 0.62, wet=0.45)
        fx.put(t, band(noise(0.6), 60, 420) * np.exp(-clock(0.6) / 0.1), 0.22, wet=0.6)

    def scatter(t, i):
        scale = (62, 65, 67, 69, 72, 74, 77, 79, 81, 84, 86)
        for k in range(22):
            at = t + 0.03 + k * 0.6 / 23
            fx.put(at, bell(scale[int(rng.integers(len(scale)))] + 12, 0.7), 0.055, pan=rng.uniform(-0.8, 0.8), wet=0.5)
            fx.put(at, key(1.0), 0.22, pan=-0.3 + k * 0.04, wet=0.15)
        fx.put(t, thud(180, 55, 0.5), 0.40, wet=0.2)
        fx.put(t - 0.1, swoosh(0.95, (500, 3200, 1500), 0.8, 0.55, pan=(-0.5, 0.8)), 0.34, wet=0.3)

    def gate_slam(t, i):
        rise = swoosh(1.15, (200, 900, 5200), 1.0, 0.985, 2.6, pan=(-0.2, 0.2))
        fx.put(t - 0.16 - 1.15, rise, 0.34, wet=0.15)
        fx.put(t - 0.16, swoosh(0.18, (2500, 300), 1.0, 0.8), 0.30)
        fx.put(t, thud(150, 32, 2.4, 0.07, 0.6), 1.0, wet=0.35)
        fx.put(t, thud(320, 60, 0.35, 0.03), 0.5, wet=0.3)
        x = clock(2.2)
        steel = sum(a * np.sin(TAU * f * x + p) * np.exp(-x / d) for f, a, d, p in
                    ((146.8, 0.8, 0.75, 0), (233.1, 0.6, 0.6, 1), (391.0, 0.5, 0.45, 2), (617.0, 0.36, 0.33, 3),
                     (911.0, 0.25, 0.24, 4), (1377.0, 0.18, 0.16, 5), (2089.0, 0.12, 0.10, 6)))
        fx.put(t, edges(steel, 0.0008, 0.3), 0.26, wet=0.7)
        fx.put(t, band(noise(0.5), 200, 6500) * np.exp(-clock(0.5) / 0.045), 0.36, wet=0.6)
        for d, g in ((0.2, 0.24), (0.3, 0.1)):         # it settles, as the picture does
            fx.put(t + d, thud(110, 45, 0.3), g, wet=0.3)

    def title(t, i):
        fx.put(t, thud(75, 36.7, 1.6, 0.05, 0.45), 0.42, wet=0.3)
        for k, m in enumerate((74, 77, 81, 88)):
            fx.put(t + k * 0.05, bell(m), 0.055, pan=-0.6 + k * 0.4, wet=0.8)

    def slide(t, i):
        fx.put(t - 0.05, swoosh(0.7, (300, 1500, 800), 0.9, 0.4, pan=(0.5, 0.35)), 0.42, wet=0.2)
        fx.put(t + 0.42, thud(170, 85, 0.18), 0.34, pan=0.35, wet=0.15)

    def click(t, i):
        fx.put(t - 0.004, key(1.2), 0.62, pan=0.2, wet=0.06)
        fx.put(t + 0.085, key(0.8), 0.32, pan=0.2, wet=0.06)

    def slip(t, i):
        x = clock(0.09)
        f = 420 + 520 * x / 0.09
        fx.put(t, edges(np.sin(TAU * np.cumsum(f) / SR) * np.exp(-x / 0.03), 0.002, 0.02), 0.36, pan=-0.2, wet=0.15)
        fx.put(t, key(0.7), 0.26, pan=-0.2)

    def throw(t, i):
        fx.put(t, swoosh(0.46, (400, 2400), 0.8, 0.95, pan=(-0.7, 0)), 0.42, wet=0.1)

    def bounce(t, i):
        x = clock(0.55)
        f = 155 + 120 * np.exp(-x / 0.05) + 26 * np.sin(TAU * 13 * x) * np.exp(-x / 0.16)
        fx.put(t, edges(np.sin(TAU * np.cumsum(f) / SR) * np.exp(-x / 0.14), 0.001, 0.05), 0.50, pan=-0.15, wet=0.25)
        fx.put(t, thud(210, 70, 0.4), 0.52, wet=0.3)
        error(t + 0.02, i)

    def error(t, i):
        for k, m in enumerate((47, 46)):               # two short refusals, the second lower
            for part in (0, 6):
                fx.put(t + k * 0.13, edges(pluck(m + part, 1.6, 0.5)[: int(0.1 * SR)], 0.001, 0.02), 0.27, pan=0.05, wet=0.12)
        fx.put(t, thud(140, 70, 0.22), 0.30, wet=0.1)

    def approve(t, i):
        for k, m in enumerate(((72, 76, 79, 84), (77, 81, 84, 89))[i]):
            fx.put(t + 0.03 + k * 0.055, bell(m), 0.17, pan=-0.4 + k * 0.27, wet=0.5)
            fx.put(t + 0.03 + k * 0.055, mallet(m), 0.17, pan=-0.4 + k * 0.27, wet=0.3)

    def gate_open(t, i):
        x = clock(0.75)
        f = 45 + 75 * (x / 0.75) ** 2
        fx.put(t - 0.2, edges(np.sin(TAU * np.cumsum(f) / SR) * (x / 0.75) ** 0.7, 0.02, 0.12), 0.42, wet=0.2)
        fx.put(t - 0.15, swoosh(0.95, (180, 1200, 5000), 0.9, 0.75, pan=(0, 0)), 0.42, wet=0.4)

    def confirm(t, i):
        notes = ((76, 79), (77, 82), (79, 84), (79, 84, 88))[i]
        for k, m in enumerate(notes):
            fx.put(t + k * 0.085, mallet(m), 0.36, pan=-0.12, wet=0.25)
            fx.put(t + k * 0.085, bell(m), 0.12, pan=0.12, wet=0.45)

    def dash(t, i):
        fx.put(t + 0.1, swoosh(0.8, (350, 1500, 600), 0.7, 0.45, pan=(-0.5, 0.4)), 0.26, wet=0.2)

    def scan(t, i):
        for k in range(8):
            x = clock(0.05)
            fx.put(t + k * 0.075, edges(np.sin(TAU * hz(86 + k % 2 * 2) * x) * np.exp(-x / 0.016), 0.001, 0.01), 0.19, pan=0.45, wet=0.3)
        fx.put(t, swoosh(0.62, (2500, 6000), 0.4, 0.6, pan=(0.4, 0.4)), 0.10, wet=0.1)

    def write(t, i):
        fx.put(t, mallet((72, 70)[i]), 0.22, pan=0.4, wet=0.2)
        for k in range(4):
            fx.put(t + 0.02 + k * 0.045, key(0.6), 0.14, pan=0.4)

    def gate_small(t, i):
        fx.put(t - 0.12, swoosh(0.13, (2200, 500), 0.9, 0.85), 0.18)
        fx.put(t - 0.12 + 0.0, thud(170, 52, 0.7, 0.05, 0.16), 0.62, wet=0.3)
        fx.put(t - 0.12, bell(50, 0.8), 0.12, wet=0.5)

    def turn(t, i):
        fx.put(t, swoosh((1.5, 1.0)[i], (260, 700, 420), 0.6, 0.6, 1.2, pan=(-0.8, 0.8)), 0.28 + i * 0.07, wet=0.15)
        fx.put(t, key(1.0), 0.62)
        fx.put(t, thud(200, 95, 0.16), 0.42)

    def turn_last(t, i):
        fx.put(t, key(1.2), 0.80)
        fx.put(t, thud(230, 95, 0.16), 0.36)

    def breaker(t, i):
        x = clock(0.05)
        fx.put(t, edges(band(noise(0.05), 900, 9000) * np.exp(-x / 0.007), 0.0004, 0.01), 0.75, pan=0.15, wet=0.35)
        fx.put(t, thud(240, 48, 0.8, 0.04, 0.2), 0.80, wet=0.35)
        y = clock(1.0)                                 # the hum runs down
        hum = np.cumsum(30 + 90 * np.exp(-y / 0.32)) / SR
        fx.put(t + 0.02, edges(sum(np.sin(TAU * hum * k) / k for k in (1, 2, 3, 5)) * np.exp(-y / 0.34), 0.005, 0.1), 0.20, wet=0.25)
        for k in range(5):
            fx.put(t + 0.05 + rng.uniform(0, 0.28), key(1.0), 0.16, pan=0.3, wet=0.3)

    def zero(t, i):
        fx.put(t - 0.75, swoosh(0.8, (200, 900, 3800), 0.9, 0.96, 2.2, pan=(0, 0)), 0.28, wet=0.2)
        fx.put(t, thud(110, 43.6, 1.2, 0.05, 0.35), 0.55, wet=0.3)
        for k, m in enumerate((65, 72, 77, 81, 84)):
            fx.put(t + k * 0.045, bell(m), 0.11, pan=-0.6 + k * 0.3, wet=0.6)

    def station_seoul(t, i):
        for d, m in ((0, 81), (0.14, 84)):
            fx.put(t + d, bell(m), 0.12, pan=0.1, wet=0.5)

    def station_busan(t, i):
        for d, m in ((0, 80), (0.14, 73)):             # the same chime, somewhere else
            fx.put(t + d, bell(m), 0.17, pan=0.05, wet=0.5)

    def veer(t, i):
        x = clock(0.62)
        m = 84 - 11 * (0.5 - 0.5 * np.cos(np.pi * np.clip(x / 0.55, 0, 1)))
        f = 440 * 2 ** ((m - 69) / 12) * (1 + 0.006 * np.sin(TAU * 7 * x))
        tone = np.sin(TAU * np.cumsum(f) / SR)
        fx.put(t, edges(tone * np.interp(x, [0, 0.05, 0.4, 0.62], [0, 1, 0.8, 0]), 0.01, 0.05), 0.13, pan=-0.2, wet=0.35)
        fx.put(t, swoosh(0.7, (1800, 700, 400), 0.8, 0.5, pan=(-0.4, 0.3)), 0.22, wet=0.2)

    def final_hit(t, i):
        for m, g in ((61, 0.42), (73, 0.30), (49, 0.34)):
            fx.put(t + 0.05, mallet(m), g, wet=0.25)
        fx.put(t + 0.05, thud(160, 69.3, 0.35), 0.45, wet=0.15)

    def resolve(t, i):
        fx.put(t - 0.6, swoosh(0.65, (300, 3000), 0.9, 0.95, 2.2, pan=(0, 0)), 0.16, wet=0.3)
        fx.put(t, thud(90, 43.6, 1.6, 0.05, 0.5), 0.42, wet=0.3)

    play = {"typing": typing, "type-fast": type_fast, "whoosh": whoosh, "whoosh-back": whoosh_back, "tick": tick,
            "error-soft": error_soft, "low-hit": low_hit, "scatter": scatter, "gate-slam": gate_slam, "title": title,
            "slide": slide, "click": click, "slip": slip, "throw": throw, "bounce": bounce, "error": error,
            "approve": approve, "gate-open": gate_open, "confirm": confirm, "dash": dash, "scan": scan, "write": write,
            "gate-small": gate_small, "loop": turn, "loop-last": turn_last, "breaker": breaker, "zero": zero,
            "station-seoul": station_seoul, "station-busan": station_busan, "veer": veer, "final-hit": final_hit,
            "resolve": resolve}
    for t, name in cues:
        play[name](t, nth(name))
    return fx


# ---- the room, the mix ----------------------------------------------------------
def room(x: np.ndarray, seconds: float) -> np.ndarray:
    """Convolve with a made-up hall: noise that dies away, the high end first."""
    fade = lambda t, f: 10 ** (-3 * np.maximum(t, 0) / (seconds * (0.35 + 0.65 / (1 + (f / 3200) ** 1.2)) * np.where(f < 180, 0.6, 1)))
    size = 1
    while size < N + int(seconds * 1.3 * SR):
        size *= 2
    out = np.zeros_like(x)
    for c in (0, 1):
        tail = band(moving(noise(seconds * 1.3), fade), 140, 9000, 2)
        tail = np.concatenate([np.zeros(int(0.018 * SR)), tail])
        tail /= np.sqrt((tail ** 2).sum())
        out[:, c] = np.fft.irfft(np.fft.rfft(x[:, c], size) * np.fft.rfft(tail, size), size)[:N]
    return out


def under(cues) -> np.ndarray:
    """The music steps back for the moments that matter."""
    depth = {"low-hit": 0.5, "gate-slam": 0.95, "bounce": 0.5, "error": 0.45, "approve": 0.3, "confirm": 0.25,
             "breaker": 0.3, "gate-small": 0.4, "click": 0.2, "slip": 0.2, "loop-last": 0.3, "zero": 0.2, "final-hit": 0.5, "station-busan": 0.2}
    g = np.ones(N)
    for t, name in cues:
        if name in depth:
            i, n = max(0, int((t - 0.03) * SR)), int(1.2 * SR)
            x = clock(1.2)[: N - i]
            shape = np.minimum(1, x / 0.02) * np.exp(-np.maximum(x - 0.12, 0) / 0.16)
            g[i: i + n] = np.minimum(g[i: i + n], 1 - depth[name] * shape)
    return g[:, None]


def limit(x: np.ndarray, ceiling: float) -> np.ndarray:
    """Look 4 ms ahead and turn down in time, so that no peak passes the ceiling."""
    # Peaks between samples count too: look at four times the rate.
    size = len(x)
    spec = np.fft.rfft(x, axis=0)
    fine = np.fft.irfft(spec, size * 4, axis=0) * 4
    peak = np.abs(fine).max(axis=1).reshape(size, 4).max(axis=1)
    need = np.minimum(1, ceiling / np.maximum(peak, 1e-9))
    w = int(0.004 * SR)
    padded = np.pad(need, (w, w), constant_values=1.0)
    lowest = np.lib.stride_tricks.sliding_window_view(padded, 2 * w + 1).min(axis=1)
    win = np.hanning(2 * w + 1); win /= win.sum()
    smooth = np.convolve(np.pad(lowest, (w, w), mode="edge"), win, "valid")
    return x * np.minimum(smooth, 1)[:, None]


def loudness(x: np.ndarray) -> float:
    """Integrated loudness in LUFS (ITU-R BS.1770, with its two gates)."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    s = 2j * np.pi * f
    shelf_w, high_w = TAU * 1681.97, TAU * 38.135
    v, q = 10 ** (3.99984 / 20), 0.70717
    shelf = (v * s ** 2 + v ** 0.4996 * shelf_w / q * s + shelf_w ** 2) / (s ** 2 + shelf_w / q * s + shelf_w ** 2)
    cut = s ** 2 / (s ** 2 + high_w / 0.50033 * s + high_w ** 2)
    y = np.fft.irfft(np.fft.rfft(x, axis=0) * (shelf * cut)[:, None], len(x), axis=0)
    hop, size = int(0.1 * SR), int(0.4 * SR)
    run = np.concatenate([[0], np.cumsum((y ** 2).sum(axis=1))])
    power = (run[size::hop] - run[:-size:hop][: len(run[size::hop])]) / size
    lufs = lambda p: -0.691 + 10 * np.log10(p + 1e-12)
    keep = power[lufs(power) > -70]
    keep = keep[lufs(keep) > lufs(keep.mean()) - 10]
    return float(lufs(keep.mean()))


def save(path: Path, x: np.ndarray):
    dither = (rng.random(x.shape) - rng.random(x.shape)) / 32768
    data = (np.clip(x + dither, -1, 1) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes(data.tobytes())


def main() -> int:
    stems = Path(sys.argv[sys.argv.index("--stems") + 1]) if "--stems" in sys.argv else None
    with open(HERE / "cues.csv", encoding="utf-8") as fh:
        cues = [(float(r["seconds"]), r["sound"]) for r in csv.DictReader(fh)]
    band_, fx = music(), effects(cues)
    m = (band_.dry + 0.8 * room(band_.wet, 2.1)) * under(cues)
    e = fx.dry + 0.8 * room(fx.wet, 2.4)
    air = lambda f: 1 + 0.9 / (1 + (2600 / np.maximum(f, 1)) ** 3)       # a little light on top
    m, e = shaped(m, air) * 0.80, shaped(e, air) * 0.92
    # Up to the target, through the limiter, and once more for what the limiter took.
    target, ceiling = -15.0, 10 ** (-1.5 / 20)
    gain = 1.0
    for _ in range(3):
        mix = limit((m + e) * gain, ceiling)
        gain *= 10 ** ((target - loudness(mix)) / 20)
    mix = limit((m + e) * gain, ceiling)
    print(f"loudness {loudness(mix):.1f} LUFS, peak {20 * np.log10(np.abs(mix).max()):.1f} dB")

    where = stems or OUT
    where.mkdir(parents=True, exist_ok=True)
    save(where / "mix.wav", mix)
    if stems:
        save(where / "music.wav", m * gain * 0.7)
        save(where / "sfx.wav", e * gain * 0.7)
    film = OUT / "film.mp4"
    if not film.exists():
        print("out/film.mp4 is not here: node render.mjs makes it", file=sys.stderr)
        return 1
    return subprocess.call(["ffmpeg", "-y", "-loglevel", "error", "-i", str(film), "-i", str(where / "mix.wav"),
                            "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "256k",
                            "-movflags", "+faststart", str(OUT / "promo.mp4")])


if __name__ == "__main__":
    sys.exit(main())
