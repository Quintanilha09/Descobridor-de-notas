"""Gera músicas sintéticas com gabarito conhecido para medir a precisão.

Cada música tem: o que REALMENTE toca (acordes + baixo + melodia + bateria) e uma
cifra "simplificada" no estilo Cifra Club que omite passagens/inversões/tétrades.
Assim dá para medir se o comparador encontra exatamente o que a cifra esconde.

ATENÇÃO: áudio sintético é muito mais fácil que uma gravação real. Serve para
achar bugs e calibrar, não para provar que funciona em música de verdade.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import soundfile as sf

from cifra import QUALITY_TONES, parse_chord

SR = 22050
rng = np.random.default_rng(7)

SONGS = {
    "pop_passagem": dict(
        bpm=100, tuning=0.0,
        # (acorde tocado, tempos, tipo de diferença em relação à cifra)
        audio=[
            ("G", 4, None), ("D/F#", 4, "inversao"), ("Em", 4, None), ("C", 4, None),
            ("G", 4, None), ("D/F#", 4, "inversao"), ("Em", 4, None), ("C", 4, None),
            ("G", 4, None), ("D", 2, None), ("B7", 2, "extra"), ("Em", 4, None), ("C", 4, None),
            ("G", 4, None), ("D", 4, None), ("C", 2, None), ("Am7", 2, "extra"), ("D", 4, None),
            ("C", 4, None), ("G/B", 4, "inversao"), ("Am7", 2, "qualidade"), ("D", 2, None), ("Em", 4, None),
            ("C", 4, None), ("G", 2, None), ("A7", 2, "extra"), ("D", 4, None), ("D", 4, None),
            ("G", 8, None),
        ],
        cifra="""Tom: G
[Intro] G  D  Em  C

[Primeira Parte]
G           D
Lá vem o dia clareando
Em            C
E eu aqui pensando
G           D
Tudo que passou
Em         C
Já não volta mais

[Pré-Refrão]
G         D
Vou seguir
C         D
Meu caminho

[Refrão]
C          G
Canta comigo
Am         D        Em
Essa canção de amor
C          G        D
Que o tempo levou

[Final] G
""",
    ),
    "mpb_tetrades": dict(
        bpm=84, tuning=0.0,
        audio=[
            ("C7M", 4, "qualidade"), ("C#º", 2, "extra"), ("Dm7", 2, "qualidade"), ("G7", 4, "qualidade"),
            ("C7M", 4, "qualidade"), ("A7", 4, "extra"), ("Dm7", 4, "qualidade"), ("G7", 4, "qualidade"),
            ("Em7", 4, "qualidade"), ("A7", 4, "qualidade"), ("Dm7", 4, "qualidade"), ("G7", 4, "qualidade"),
            ("F7M", 4, "qualidade"), ("Fm", 4, "extra"), ("Em7", 2, "qualidade"), ("A7", 2, "qualidade"),
            ("Dm7", 2, "qualidade"), ("G7", 2, "qualidade"), ("C7M", 8, "qualidade"),
        ],
        cifra="""Tom: C
[Intro]
C    Dm    G
C    Dm    G

[Primeira Parte]
Em          A
Quando a noite chega
Dm          G
E o samba começa
F              Em   A
A saudade aperta
Dm   G      C
Ai, ai, ai
""",
    ),
    "capotraste": dict(
        bpm=120, tuning=0.25,  # gravação levemente desafinada (+25 cents)
        audio=[  # tocado em E; a cifra está em D (capotraste na 2ª casa)
            ("E", 4, None), ("B", 4, None), ("C#m", 4, None), ("A", 4, None),
            ("E", 4, None), ("B", 4, None), ("A", 4, None), ("A", 4, None),
            ("E", 4, None), ("B", 4, None), ("C#m", 4, None), ("A", 4, None),
            ("F#m", 4, None), ("E/G#", 2, "extra"), ("A", 2, None), ("B", 4, None), ("B", 4, None),
            ("E", 8, None),
        ],
        cifra="""Capotraste na 2ª casa
[Intro] D  A  Bm  G

[Primeira Parte]
D            A
Olha só o que eu fiz
Bm           G
Tudo por você
D            A
Fiquei por um triz
G
De te perder

[Refrão]
D       A         Bm      G
Volta pra mim, volta pra mim
Em         G     A
Não dá pra viver assim
D
""",
    ),
    "balada_baixo": dict(
        bpm=72, tuning=0.0,
        audio=[
            ("C", 4, None), ("G/B", 4, "inversao"), ("Am", 4, None), ("Am7/G", 4, "inversao"),
            ("F", 4, None), ("C/E", 4, "inversao"), ("Dm7", 4, "extra"), ("G", 4, None),
            ("C", 4, None), ("G/B", 4, "inversao"), ("Am", 4, None), ("Am7/G", 4, "inversao"),
            ("F", 4, None), ("G", 4, None), ("C", 8, None),
        ],
        cifra="""Tom: C
[Primeira Parte]
C                 G
Eu te vi passar na rua
Am                    Am
E o mundo parou pra ver
F                C
Seu sorriso de lua
G
Meu jeito de dizer
C                 G
Que eu não sei viver
Am                Am
Sem você aqui
F              G       C
Fica mais um pouco
""",
    ),
}


def tone(freq, dur, amp=1.0, harmonics=8, decay=2.5, detune=0.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = freq * (2 ** (detune / 12))
    sig = np.zeros(n)
    for h in range(1, harmonics + 1):
        sig += (1.0 / h) * np.sin(2 * np.pi * f * h * t + rng.uniform(0, 6.28)) * np.exp(-decay * h * 0.4 * t)
    env = np.minimum(1, t / 0.005) * np.exp(-decay * t)
    return amp * sig * env


def midi_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def voicing(ch):
    pcs = sorted(ch.tones)
    notes = []
    for pc in pcs:
        m = 55 + ((pc - 55) % 12)  # dentro de G3..F#4
        notes.append(m)
    notes.append(notes[0] + 12)
    return notes


def render(song):
    bpm, tun = song["bpm"], song["tuning"]
    beat = 60.0 / bpm
    total_beats = sum(b for _, b, _ in song["audio"])
    out = np.zeros(int((total_beats * beat + 3) * SR))

    def add(sig, t):
        i = int(t * SR)
        j = min(len(out), i + len(sig))
        out[i:j] += sig[: j - i]

    t = 0.0
    gt = []
    for sym, nb, tag in song["audio"]:
        ch = parse_chord(sym)
        gt.append(dict(start=t, end=t + nb * beat, chord=sym, root=ch.root, quality=ch.quality,
                       bass=ch.bass, tag=tag, beats=nb))
        vn = voicing(ch)
        for b in range(int(nb)):
            tb = t + b * beat
            # violão/piano: ataque em cada tempo, leve "strum"
            for k, m in enumerate(vn):
                add(tone(midi_hz(m), beat * 1.2, 0.18, decay=2.0, detune=tun), tb + k * 0.012)
            # baixo: tempos 1 e 3 do compasso (ou cada tempo em acordes curtos)
            if b % 2 == 0 or nb <= 2:
                bm = 36 + ((ch.bass - 36) % 12)
                add(tone(midi_hz(bm), beat * 1.8, 0.55, harmonics=4, decay=1.2, detune=tun), tb)
            # melodia: notas do acorde + notas de passagem (como uma voz)
            for half in range(2):
                if rng.random() < 0.75:
                    pc = rng.choice(sorted(ch.tones)) if rng.random() < 0.7 else (rng.choice(sorted(ch.tones)) + rng.choice([1, 2, -1, -2])) % 12
                    m = 72 + ((pc - 72) % 12)
                    add(tone(midi_hz(m), beat * 0.6, 0.22, harmonics=3, decay=1.5, detune=tun), tb + half * beat / 2)
            # bateria
            n = int(0.15 * SR)
            tt = np.arange(n) / SR
            if b % 2 == 0:
                add(0.8 * np.sin(2 * np.pi * (60 + 80 * np.exp(-30 * tt)) * tt) * np.exp(-20 * tt), tb)
            else:
                add(0.35 * rng.standard_normal(n) * np.exp(-25 * tt), tb)
            for half in range(2):
                m_ = int(0.04 * SR)
                add(0.08 * rng.standard_normal(m_) * np.exp(-80 * np.arange(m_) / SR), tb + half * beat / 2)
        t += nb * beat

    # reverb simples + ruído
    ir = rng.standard_normal(int(0.4 * SR)) * np.exp(-8 * np.arange(int(0.4 * SR)) / SR) * 0.02
    ir[0] = 1.0
    out = np.convolve(out, ir)[: len(out)]
    out += 0.003 * rng.standard_normal(len(out))
    out /= np.abs(out).max() * 1.1
    return out, gt


def main(dest):
    os.makedirs(dest, exist_ok=True)
    for name, song in SONGS.items():
        y, gt = render(song)
        d = os.path.join(dest, name)
        os.makedirs(d, exist_ok=True)
        sf.write(os.path.join(d, "audio.wav"), y, SR)
        open(os.path.join(d, "cifra.txt"), "w", encoding="utf-8").write(song["cifra"])
        json.dump(dict(bpm=song["bpm"], tuning=song["tuning"], eventos=gt),
                  open(os.path.join(d, "gabarito.json"), "w"), indent=1, ensure_ascii=False)
        print("ok", d, f"{len(y)/SR:.0f}s")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "testes")
