"""Compara uma música (áudio/vídeo) com a cifra e mostra o que a cifra omite.

Uso:
  python comparar.py musica.mp4 cifra.txt
  python comparar.py musica.mp3 cifra.txt -o relatorio.html --demucs
"""
from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from acordes import detect  # noqa: E402
from alinhar import align  # noqa: E402
from cifra import parse_cifra  # noqa: E402
import relatorio  # noqa: E402


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("audio", help="arquivo de áudio ou vídeo (mp3, mp4, m4a, wav, ...)")
    ap.add_argument("cifra", help="arquivo .txt com a cifra colada do Cifra Club")
    ap.add_argument("-o", "--saida", help="relatório HTML (padrão: ao lado do áudio)")
    ap.add_argument("--demucs", action="store_true", help="separar instrumentos antes (mais preciso, mais lento)")
    ap.add_argument("--sem-transpor", action="store_true", help="não procurar capotraste/transposição")
    ap.add_argument("--titulo", help="título do relatório")
    a = ap.parse_args(argv)

    cif = parse_cifra(open(a.cifra, encoding="utf-8").read())
    if not cif.chords:
        sys.exit("Não encontrei nenhum acorde na cifra. Cole a cifra com os acordes acima da letra.")
    print(f"Cifra: {len(cif.chords)} acordes, {len(set(cif.sections))} seções")
    print("Analisando o áudio...", flush=True)
    det = detect(a.audio, use_demucs=a.demucs)
    print(f"  {len(det['segments'])} trechos de acorde, ~{det['tempo']:.0f} BPM")
    al = align(det["segments"], cif, try_transpose=not a.sem_transpor)

    base = os.path.splitext(a.saida or a.audio)[0]
    out = a.saida or base + "_comparacao.html"
    titulo = a.titulo or os.path.splitext(os.path.basename(a.audio))[0]
    relatorio.build(a.audio, out, det, al, cif, titulo)
    json.dump(relatorio.to_json(det, al), open(base + "_comparacao.json", "w", encoding="utf-8"),
              ensure_ascii=False, indent=1, default=str)

    cnt = {}
    for d in al["diffs"]:
        cnt[d.kind] = cnt.get(d.kind, 0) + 1
    if al["shift"]:
        print(f"  Cifra transposta em {al['shift']} semitons em relação ao áudio (capotraste?)")
    print("  Diferenças:", ", ".join(f"{k}={v}" for k, v in sorted(cnt.items()) if k != "ok") or "nenhuma")
    print("Relatório:", out)


if __name__ == "__main__":
    main()
