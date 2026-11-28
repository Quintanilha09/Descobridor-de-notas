"""Leitura de cifras no formato Cifra Club (texto colado).

Aceita:
  - linhas de acordes acima da letra
  - cabeçalhos de seção: [Intro], [Refrão], [Primeira Parte] ...
  - prefixos "Intro:", "Solo:", "Riff:" na mesma linha dos acordes
  - marcadores de repetição no fim da linha: (2x), 2x
  - notação brasileira: 7M, 7(9), m7(b5), º, 4 (sus4), D7/4, G/B, etc.
  - "Tom: G" e "Capotraste na 2ª casa"
Ignora tablaturas (linhas com "|-").
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

NOTE_PC = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
PC_NAME = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]

# Intervalos de cada qualidade (semitons a partir da fundamental)
QUALITY_TONES = {
    "maj": (0, 4, 7),
    "min": (0, 3, 7),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "dim": (0, 3, 6),
    "hdim": (0, 3, 6, 10),
    "sus4": (0, 5, 7),
    "aug": (0, 4, 8),
}
QUALITY_SUFFIX = {
    "maj": "", "min": "m", "7": "7", "maj7": "7M", "m7": "m7",
    "dim": "º", "hdim": "m7(b5)", "sus4": "4", "aug": "+",
}

_QUAL_CHARS = re.compile(r"^(?:maj|min|dim|aug|sus|add|m|M|º|°|o|ø|\+|-|\d|\(|\)|#|b|,)*$")
_REPEAT = re.compile(r"^\(?(\d{1,2})\s*[xX]\)?$")
_SECTION = re.compile(r"\[([^\]]+)\]")
_PREFIX = re.compile(r"^\s*([A-Za-zÀ-ú ]{2,20}):\s*")
_IGNORABLE = {"|", "||", "-", "–", "...", "%", "/", "(", ")"}


@dataclass(frozen=True)
class Chord:
    root: int          # 0-11, -1 = sem acorde (N)
    quality: str       # chave de QUALITY_TONES
    bass: int          # 0-11 (igual à root quando não há baixo invertido)
    text: str = ""     # grafia original

    @property
    def tones(self) -> frozenset[int]:
        if self.root < 0:
            return frozenset()
        return frozenset((self.root + i) % 12 for i in QUALITY_TONES[self.quality])

    def transpose(self, n: int) -> "Chord":
        if self.root < 0:
            return self
        return Chord((self.root + n) % 12, self.quality, (self.bass + n) % 12, self.text)

    def name(self, with_bass: bool = True) -> str:
        if self.root < 0:
            return "N"
        s = PC_NAME[self.root] + QUALITY_SUFFIX[self.quality]
        if with_bass and self.bass != self.root:
            s += "/" + PC_NAME[self.bass]
        return s


NO_CHORD = Chord(-1, "maj", -1, "N")


def _pc(note: str) -> int:
    pc = NOTE_PC[note[0]]
    for acc in note[1:]:
        pc += 1 if acc == "#" else -1
    return pc % 12


def parse_chord(tok: str) -> Chord | None:
    """Converte um símbolo de acorde ('Am7(9)', 'G/B', 'D7/4', 'Bº') em Chord, ou None."""
    tok = tok.strip()
    m = re.match(r"^([A-G])([#b]?)(.*)$", tok)
    if not m:
        return None
    root = _pc(m.group(1) + m.group(2))
    rest = m.group(3)
    bass = root
    # baixo invertido: último "/X" onde X é nota (D7/4 é sus4, não baixo)
    bm = re.search(r"/([A-G][#b]?)$", rest)
    if bm:
        bass = _pc(bm.group(1))
        rest = rest[: bm.start()]
    sus_slash = False
    if re.search(r"/(4|9|11)$", rest):  # D7/4, A/9 (notação brasileira)
        sus_slash = rest.endswith("/4")
        rest = re.sub(r"/(4|9|11)$", "", rest)
    if not _QUAL_CHARS.match(rest):
        return None

    s = rest
    minor = False
    if s.startswith("min"):
        minor, s = True, s[3:]
    elif s.startswith("m") and not s.startswith("maj"):
        minor, s = True, s[1:]

    inner = " ".join(re.findall(r"\(([^)]*)\)", s))
    flat5 = "b5" in s or "-5" in s or "ø" in s
    if any(x in s for x in ("º", "°", "dim")) or (s.startswith("o") and not minor):
        q = "hdim" if flat5 and "7" in s and not ("º7" in s or "°7" in s) else "dim"
    elif minor and flat5:
        q = "hdim"
    elif "ø" in s:
        q = "hdim"
    elif "+" in s.split("(")[0] or "aug" in s or "#5" in s:
        q = "aug"
    else:
        head = re.sub(r"\([^)]*\)", "", s)  # tira extensões entre parênteses
        has_maj7 = bool(re.search(r"7M|maj7|M7|7\+", head))
        has_7 = "7" in head and not has_maj7
        is_sus = "sus" in head or sus_slash or re.fullmatch(r"7?4", head) is not None
        if minor:
            q = "m7" if has_7 else ("m7" if has_maj7 else "min")  # m(7M) raro -> m7
        elif is_sus and not minor:
            q = "sus4"
        elif has_maj7:
            q = "maj7"
        elif has_7:
            q = "7"
        else:
            q = "maj"
    _ = inner
    return Chord(root, q, bass, tok)


@dataclass
class CifraChord:
    chord: Chord
    section: str
    line: int
    line_start: bool
    section_start: bool


@dataclass
class Cifra:
    chords: list[CifraChord] = field(default_factory=list)
    tom: str | None = None
    capo: int = 0
    sections: list[str] = field(default_factory=list)

    @property
    def jump_targets(self) -> list[int]:
        return [i for i, c in enumerate(self.chords) if c.line_start or c.section_start]


def _chord_tokens(line: str):
    """Retorna (acordes, repeticoes) se a linha for de acordes, senão None."""
    toks = line.replace("\t", " ").split()
    chords, reps = [], 1
    for t in toks:
        if t in _IGNORABLE:
            continue
        rm = _REPEAT.match(t)
        if rm:
            reps = int(rm.group(1))
            continue
        c = parse_chord(t.strip("|"))
        if c is None:
            return None
        chords.append(c)
    if not chords:
        return None
    return chords, reps


def parse_cifra(text: str) -> Cifra:
    cif = Cifra()
    section = "Início"
    new_section = True
    for ln, raw in enumerate(text.splitlines()):
        line = raw.rstrip()
        if not line.strip():
            continue
        low = line.strip().lower()
        if low.startswith("tom:"):
            cif.tom = line.split(":", 1)[1].strip().split()[0] if line.split(":", 1)[1].strip() else None
            continue
        cm = re.search(r"capo(?:traste)?[^\d]*(\d+)", low)
        if cm:
            cif.capo = int(cm.group(1))
            continue
        if "|-" in line or re.match(r"^\s*[eEBGDA]\|", line):
            continue  # tablatura
        sm = _SECTION.search(line)
        if sm:
            section = sm.group(1).strip()
            cif.sections.append(section)
            new_section = True
            line = _SECTION.sub(" ", line)
            if not line.strip():
                continue
        pm = _PREFIX.match(line)
        if pm and parse_chord(pm.group(1).strip()) is None:
            section = pm.group(1).strip()
            cif.sections.append(section)
            new_section = True
            line = line[pm.end():]
        res = _chord_tokens(line)
        if res is None:
            continue  # letra
        chords, reps = res
        for _r in range(reps):
            for i, c in enumerate(chords):
                cif.chords.append(CifraChord(c, section, ln, i == 0, new_section and i == 0))
                new_section = False
    return cif


if __name__ == "__main__":
    import sys
    cif = parse_cifra(open(sys.argv[1], encoding="utf-8").read())
    print("Tom:", cif.tom, "Capo:", cif.capo)
    for c in cif.chords:
        print(f"{c.section:15s} L{c.line:3d} {'*' if c.line_start else ' '} {c.chord.text:10s} -> {c.chord.name()}")
