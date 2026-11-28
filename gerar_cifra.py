"""Monta uma cifra em texto (formato Cifra Club) a partir dos acordes detectados no áudio.

Saída: compassos com barras, um acorde por troca, linhas repetidas viram (2x), (3x)...
O texto gerado pode ser lido de volta pelo comparador (cifra.py), então dá para
gerar a cifra de uma gravação e comparar com a de outra versão.
"""
from __future__ import annotations

from collections import Counter

from cifra import PC_NAME, QUALITY_TONES, Chord

KMAJ = [6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]
KMIN = [6.33, 2.68, 3.52, 5.38, 2.6, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]
PC_FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
PC_SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
SUF = {"maj": "", "min": "m", "7": "7", "maj7": "7M", "m7": "m7", "dim": "º", "hdim": "m7(b5)",
       "sus4": "4", "aug": "+"}


def _corr(a, b):
    ma, mb = sum(a) / 12, sum(b) / 12
    n = sum((x - ma) * (y - mb) for x, y in zip(a, b))
    da = sum((x - ma) ** 2 for x in a) ** 0.5
    db = sum((y - mb) ** 2 for y in b) ** 0.5
    return n / (da * db + 1e-12)


def estimate_key(per_beat: list[Chord]):
    prof = [0.0] * 12
    for c in per_beat:
        if c.root >= 0:
            for pc in c.tones:
                prof[pc] += 1.5 if pc == c.root else 1.0
    best = (-2, 0, False)
    for r in range(12):
        for minor, p in ((False, KMAJ), (True, KMIN)):
            rot = [p[(i - r) % 12] for i in range(12)]
            best = max(best, (_corr(prof, rot), r, minor))
    return best[1], best[2]


def names_for_key(root: int, minor: bool):
    rel_major = (root + 3) % 12 if minor else root
    if rel_major in (5, 10, 3, 8, 1):
        return PC_FLAT
    if rel_major in (7, 2, 9, 4, 11, 6):
        return PC_SHARP
    return PC_NAME


def chord_txt(c: Chord, names) -> str:
    if c.root < 0:
        return "N"
    s = names[c.root] + SUF[c.quality]
    if c.bass != c.root:
        s += "/" + names[c.bass]
    return s


def per_beat_from_segments(segments) -> list[Chord]:
    """Expande os trechos (com duração em tempos) para um acorde por tempo."""
    out: list[Chord] = []
    cum = 0.0
    for s in segments:
        a, b = round(cum), round(cum + s.beats)
        out.extend([s.chord] * max(0, b - a))
        cum += s.beats
    return out


def build(segments, tempo: float, beats_per_bar: int = 4, bars_per_line: int = 4, transpose: int = 0,
          titulo: str | None = None) -> str:
    beats = [c.transpose(transpose) for c in per_beat_from_segments(segments)]
    kr, kminor = estimate_key(beats)
    names = names_for_key(kr, kminor)
    lab = [chord_txt(c, names) for c in beats]
    a, z = 0, len(lab) - 1
    while a < len(lab) and lab[a] == "N":
        a += 1
    while z > a and lab[z] == "N":
        z -= 1
    if a > z:
        return "(nenhum acorde detectado)\n"
    bpb = beats_per_bar
    # fase do compasso: a que põe mais trocas no 1º tempo
    best_off = max(range(bpb), key=lambda off: sum(
        1 for i in range(a + 1, z + 1) if lab[i] != lab[i - 1] and (i - a - off) % bpb == 0))
    start = a - ((bpb - best_off) % bpb)
    bars = []
    for s in range(start, z + 1, bpb):
        bars.append([lab[i] if a <= i <= z else "" for i in range(s, s + bpb)])
    cell = 3

    def bar_cells(bar, last):
        txt = ""
        for k, c in enumerate(bar):
            if c and (k == 0 or c != last):
                tok = "-" if c == "N" else c
                txt = txt.ljust(max(k * cell, len(txt) + 1 if txt else 0)) + tok
            if c:
                last = c
        return txt, last

    rendered, last = [], ""
    for bar in bars:
        t, last = bar_cells(bar, last)
        rendered.append(t)
    width = max(bpb * cell, max(len(t) for t in rendered) + 2)

    lines = []
    for i in range(0, len(bars), bars_per_line):
        chunk = bars[i:i + bars_per_line]
        txt = "".join("| " + t.ljust(width) for t in rendered[i:i + bars_per_line])
        lines.append((txt + "|", tuple(tuple(b) for b in chunk)))
    out = []
    i = 0
    while i < len(lines):
        j = i
        while j + 1 < len(lines) and lines[j + 1][1] == lines[i][1]:
            j += 1
        out.append(lines[i][0] + (f"  ({j - i + 1}x)" if j > i else ""))
        i = j + 1

    key_name = names[kr] + ("m" if kminor else "")
    usados = Counter(x for x in lab[a:z + 1] if x != "N")
    head = []
    if titulo:
        head.append(titulo)
    head += [f"Tom: {key_name}",
             f"Andamento aproximado {tempo:.0f} BPM, compasso {bpb}/4"
             + (f", transposto {transpose:+d} semitons" if transpose else ""),
             "Acordes: " + "  ".join(sorted(usados, key=lambda x: -usados[x])),
             "",
             "[Música]"]
    return "\n".join(head) + "\n" + "\n".join(out) + "\n"


_ = QUALITY_TONES
