"""Alinha a sequência de acordes da cifra com o que foi detectado no áudio
e classifica cada diferença.

A cifra não tem tempo nem repete tudo (refrão escrito uma vez, "(2x)", etc.).
Por isso o alinhamento é um Viterbi sobre as posições da cifra, permitindo:
  - avançar para o próximo acorde (normal)
  - pular 1-2 acordes da cifra (acorde escrito que não foi ouvido)
  - voltar/saltar para o início de qualquer linha ou seção (repetições)
  - "inserção": acorde ouvido que não está na cifra (passagem, troca extra)
Também testa as 12 transposições (capotraste / cifra em outro tom).
"""
from __future__ import annotations

from dataclasses import dataclass

from cifra import Chord, Cifra, PC_NAME

TRIAD_FAMILY = {"maj": "maj", "7": "maj", "maj7": "maj", "sus4": "sus4", "aug": "aug",
                "min": "min", "m7": "min", "dim": "dim", "hdim": "dim"}

INS = 0.25       # valor de "explicar" um acorde como inserção
SKIP = 0.6       # custo de pular um acorde da cifra
JUMP = 1.2       # custo de saltar para início de linha/seção (repetição)
RET = 0.15       # voltar ao mesmo acorde depois de uma passagem (G -> D/F# -> G)


def similarity(a: Chord, b: Chord) -> float:
    if a.root < 0 or b.root < 0:
        return 0.0
    if a.root == b.root:
        if a.quality == b.quality:
            return 1.0
        if TRIAD_FAMILY[a.quality] == TRIAD_FAMILY[b.quality]:
            return 0.8
        return 0.35
    inter = len(a.tones & b.tones) / len(a.tones | b.tones)
    return 0.3 if inter >= 0.5 else 0.0


def weight(seg) -> float:
    return min(max(seg.beats, 0.5), 8.0) ** 0.5


def _viterbi(segs, cchords: list[Chord], targets: set[int]):
    M = len(cchords)
    NEG = -1e18
    PRE = 2 * M
    # estado 2j = acorde j casado ; 2j+1 = inserção depois do acorde j ; PRE = antes da cifra
    score = [NEG] * (2 * M + 1)
    back = []
    w0 = weight(segs[0])
    for j in range(M):
        if j == 0 or j in targets:
            score[2 * j] = similarity(segs[0].chord, cchords[j]) * w0 - (0 if j == 0 else 0.3)
    score[PRE] = INS * w0
    back.append([None] * (2 * M + 1))

    for t in range(1, len(segs)):
        w = weight(segs[t])
        best_prev = [max((score[2 * j], 2 * j), (score[2 * j + 1], 2 * j + 1)) for j in range(M)]
        g_val, g_id = max((score[i], i) for i in range(2 * M + 1))
        new = [NEG] * (2 * M + 1)
        bp = [None] * (2 * M + 1)
        for k in range(M):
            cands = []
            if k >= 1:
                cands.append((best_prev[k - 1][0], best_prev[k - 1][1], "next"))
            else:
                cands.append((score[PRE], PRE, "next"))
            if k >= 2:
                cands.append((best_prev[k - 2][0] - SKIP, best_prev[k - 2][1], "skip1"))
            if k >= 3:
                cands.append((best_prev[k - 3][0] - 2 * SKIP, best_prev[k - 3][1], "skip2"))
            cands.append((score[2 * k + 1] - RET, 2 * k + 1, "ret"))
            if k in targets or k == 0:
                cands.append((g_val - JUMP, g_id, "jump"))
                cands.append((score[PRE] - 0.3, PRE, "start"))
            v, src, op = max(cands)
            new[2 * k] = v + similarity(segs[t].chord, cchords[k]) * w
            bp[2 * k] = (src, op)
            v2, src2 = best_prev[k]
            new[2 * k + 1] = v2 + INS * w
            bp[2 * k + 1] = (src2, "ins")
        new[PRE] = score[PRE] + INS * w
        bp[PRE] = (PRE, "pre")
        score = new
        back.append(bp)

    end_val, s = max((score[i], i) for i in range(2 * M + 1))
    states = [s]
    ops = []
    for t in range(len(segs) - 1, 0, -1):
        src, op = back[t][s]
        ops.append(op)
        s = src
        states.append(s)
    states.reverse()
    ops.reverse()
    ops = ["start"] + ops
    return end_val, states, ops, PRE


@dataclass
class Diff:
    start: float
    end: float
    kind: str          # ok | extra | passagem | inversao | qualidade | diferente | omitido | antes
    heard: str         # acorde ouvido
    cifra: str         # acorde da cifra correspondente (ou "")
    section: str
    beats: float
    conf: float
    note: str


def align(segs, cif: Cifra, try_transpose: bool = True):
    segs = [s for s in segs if s.chord.root >= 0 or s.beats >= 2]
    # junta acordes iguais em sequência ("Am  Am" na cifra = um Am mais longo)
    merged = []
    for c in cif.chords:
        if merged and merged[-1].chord.name() == c.chord.name():
            continue
        merged.append(c)
    cif = Cifra(merged, cif.tom, cif.capo, cif.sections)
    targets = set(cif.jump_targets)
    base = [c.chord for c in cif.chords]
    results = []
    shifts = range(12) if try_transpose else [0]
    for sh in shifts:
        cc = [c.transpose(sh) for c in base]
        val, states, ops, PRE = _viterbi(segs, cc, targets)
        results.append((val, sh, cc, states, ops, PRE))
    results.sort(key=lambda r: -r[0])
    val, shift, cc, states, ops, PRE = results[0]
    val0 = next(r[0] for r in results if r[1] == 0)

    diffs: list[Diff] = []
    last_j = -1
    for seg, st, op in zip(segs, states, ops):
        heard = seg.chord.name()
        if st == PRE:
            kind = "antes" if seg.chord.root >= 0 else "ok"
            diffs.append(Diff(seg.start, seg.end, kind, heard, "", "", seg.beats, seg.conf,
                              "Trecho antes do primeiro acorde da cifra (introdução não escrita?)"
                              if kind == "antes" else "Silêncio"))
            continue
        j, is_ins = divmod(st, 2)
        sec = cif.chords[j].section
        if op in ("skip1", "skip2") and not is_ins:
            for jj in range(last_j + 1, j):
                if 0 <= jj < len(cc):
                    diffs.append(Diff(seg.start, seg.start, "omitido", "", cc[jj].name(), cif.chords[jj].section,
                                      0, 1.0, "Acorde da cifra que não apareceu no áudio"))
        if is_ins:
            if seg.chord.root < 0:
                continue
            prev = cc[j]
            sp = similarity(seg.chord, prev)
            if sp >= 0.8 and seg.chord.bass != prev.bass:
                kind = "inversao"
                note = (f"Continua {prev.name()} na cifra, mas o baixo anda para {PC_NAME[seg.chord.bass]} "
                        f"(soa {heard}): linha de baixo que a cifra não escreve")
            elif sp >= 0.8:
                kind = "qualidade"
                note = f"Continua {prev.name()} na cifra, mas muda para {heard} no meio"
            else:
                kind = "passagem" if seg.beats <= 2 else "extra"
                note = ("Acorde de passagem que a cifra não mostra" if kind == "passagem"
                        else "Troca de acorde que a cifra não mostra")
            diffs.append(Diff(seg.start, seg.end, kind, heard, "", sec, seg.beats, seg.conf, note))
            continue
        exp = cc[j]
        s = similarity(seg.chord, exp)
        note = ""
        if s == 1.0:
            if seg.chord.bass != exp.bass:
                if exp.bass != exp.root and seg.chord.bass == seg.chord.root:
                    kind, note = "ok", f"Cifra pede baixo em {PC_NAME[exp.bass]}; não ficou claro no áudio"
                else:
                    kind = "inversao"
                    note = f"Baixo em {PC_NAME[seg.chord.bass]}: a cifra escreve {exp.name()}, soa como {heard}"
            else:
                kind = "ok"
        elif s >= 0.8:
            kind = "qualidade"
            note = f"Cifra diz {exp.name(False)}, o áudio sugere {seg.chord.name(False)} (7ª/tétrade ou simplificação)"
            if seg.chord.bass != seg.chord.root and seg.chord.bass != exp.bass:
                note += f"; baixo em {PC_NAME[seg.chord.bass]}"
        else:
            kind = "diferente"
            note = f"Cifra diz {exp.name()}, mas soa {heard}"
        diffs.append(Diff(seg.start, seg.end, kind, heard, exp.name(), sec, seg.beats, seg.conf, note))
        last_j = j

    return dict(diffs=diffs, shift=shift, score=val, score_sem_transpor=val0,
                transpose_gain=(val - val0) / (abs(val0) + 1e-9))
