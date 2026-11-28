"""Mede a qualidade contra um gabarito (gabarito.json gerado por gerar_teste.py,
ou escrito à mão para uma música real no mesmo formato).

Métricas:
  - acerto de acorde por tempo: fundamental / maior-menor / completo (com 7ª) / com baixo
  - diferenças da cifra: quantas o gabarito tem e quantas o comparador achou (recall),
    e quantas das apontadas são reais (precisão)
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from acordes import detect  # noqa: E402
from alinhar import TRIAD_FAMILY, align  # noqa: E402
from cifra import parse_cifra  # noqa: E402

# tipos do gabarito -> tipos que o comparador pode reportar e contam como acerto
MATCH = {"extra": {"extra", "passagem", "diferente"}, "inversao": {"inversao"}, "qualidade": {"qualidade"}}


def at(evs, t, key):
    for e in evs:
        if e[key[0]] <= t < e[key[1]]:
            return e
    return None


def avaliar(d):
    gt = json.load(open(os.path.join(d, "gabarito.json")))["eventos"]
    cif = parse_cifra(open(os.path.join(d, "cifra.txt"), encoding="utf-8").read())
    det = detect(os.path.join(d, "audio.wav"))
    al = align(det["segments"], cif)
    segs = det["segments"]

    end = gt[-1]["end"]
    n = r = mm = full = bass = 0
    t = 0.0
    while t < end:
        g = at(gt, t, ("start", "end"))
        s = next((s for s in segs if s.start <= t < s.end), None)
        if g and s and s.chord.root >= 0:
            n += 1
            r += s.chord.root == g["root"]
            mm += s.chord.root == g["root"] and TRIAD_FAMILY[s.chord.quality] == TRIAD_FAMILY[g["quality"]]
            full += s.chord.root == g["root"] and s.chord.quality == g["quality"]
            bass += s.chord.bass == g["bass"]
        elif g:
            n += 1
        t += 0.1

    reported = [x for x in al["diffs"] if x.kind not in ("ok", "omitido", "antes")]
    tagged = [g for g in gt if g["tag"]]
    found = 0
    for g in tagged:
        mid = (g["start"] + g["end"]) / 2
        if any(x.start <= mid < x.end and x.kind in MATCH[g["tag"]] for x in reported):
            found += 1
    true_rep = 0
    for x in reported:
        mid = (x.start + x.end) / 2
        g = at(gt, mid, ("start", "end"))
        if g and g["tag"] and x.kind in MATCH[g["tag"]]:
            true_rep += 1
    omitidos = sum(1 for x in al["diffs"] if x.kind == "omitido")
    return dict(
        musica=os.path.basename(d), transposicao=al["shift"],
        fundamental=r / n, maior_menor=mm / n, completo=full / n, baixo=bass / n,
        diffs_gabarito=len(tagged), diffs_achadas=found, diffs_reportadas=len(reported),
        precisao=true_rep / len(reported) if reported else 1.0,
        recall=found / len(tagged) if tagged else 1.0, omitidos_falsos=omitidos,
        al=al,
    )


if __name__ == "__main__":
    root = sys.argv[1] if len(sys.argv) > 1 else "testes"
    rows = [avaliar(os.path.join(root, x)) for x in sorted(os.listdir(root))
            if os.path.exists(os.path.join(root, x, "gabarito.json"))]
    print(f"{'música':15s} {'transp':>6s} {'fund':>5s} {'M/m':>5s} {'compl':>5s} {'baixo':>5s} "
          f"{'achou':>7s} {'recall':>6s} {'precis':>6s} {'omit':>4s}")
    for x in rows:
        print(f"{x['musica']:15s} {x['transposicao']:6d} {x['fundamental']:5.0%} {x['maior_menor']:5.0%} "
              f"{x['completo']:5.0%} {x['baixo']:5.0%} {x['diffs_achadas']:3d}/{x['diffs_gabarito']:<3d} "
              f"{x['recall']:6.0%} {x['precisao']:6.0%} {x['omitidos_falsos']:4d}")
    if "-v" in sys.argv:
        for x in rows:
            print("\n==", x["musica"])
            for d in x["al"]["diffs"]:
                print(f"  {d.start:6.1f} {d.kind:10s} {d.heard:10s} cifra={d.cifra:8s} {d.note}")
