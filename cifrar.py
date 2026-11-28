"""Gera a cifra de uma música a partir de um link (YouTube/Spotify), uma busca ou um arquivo.
Se você passar também a cifra do Cifra Club, ele compara e mostra o que ela omite.

Exemplos:
  python cifrar.py "https://www.youtube.com/watch?v=..."
  python cifrar.py "https://open.spotify.com/track/..."
  python cifrar.py "Djavan Oceano"                     (busca no YouTube)
  python cifrar.py musica.mp3 --cifra cifra.txt        (gera a cifra e compara)
  python cifrar.py <link> --compasso 3 --transpor -2

Baixar do YouTube vai contra os termos de uso do serviço. Use só para estudo pessoal.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from acordes import detect  # noqa: E402
import gerar_cifra  # noqa: E402


def _safe(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", name).strip()[:80] or "musica"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("entrada", help="link do YouTube/Spotify, texto de busca ou arquivo de áudio/vídeo")
    ap.add_argument("--cifra", help="cifra do Cifra Club (.txt) para comparar com o áudio")
    ap.add_argument("--pasta", default="musicas", help="onde salvar áudio, cifra e relatório (padrão: ./musicas)")
    ap.add_argument("--compasso", type=int, default=4, help="tempos por compasso (2, 3 ou 4)")
    ap.add_argument("--por-linha", type=int, default=4, help="compassos por linha")
    ap.add_argument("--transpor", type=int, default=0, help="semitons (ex.: -2 para tocar com capotraste na 2ª)")
    ap.add_argument("--demucs", action="store_true", help="separar instrumentos antes (mais preciso, mais lento)")
    a = ap.parse_args(argv)

    if os.path.exists(a.entrada):
        audio, titulo = a.entrada, os.path.splitext(os.path.basename(a.entrada))[0]
    else:
        import baixar
        print("Baixando o áudio (uso pessoal; baixar do YouTube vai contra os termos do serviço)...")
        audio, titulo = baixar.download(a.entrada, a.pasta)
        print("  ->", audio)

    os.makedirs(a.pasta, exist_ok=True)
    print("Detectando acordes...", flush=True)
    det = detect(audio, use_demucs=a.demucs)
    txt = gerar_cifra.build(det["segments"], det["tempo"], a.compasso, a.por_linha, a.transpor, titulo)
    base = os.path.join(a.pasta, _safe(titulo))
    open(base + "_cifra.txt", "w", encoding="utf-8").write(txt)
    print("\n" + txt)
    print("Cifra salva em:", base + "_cifra.txt")

    if a.cifra:
        from alinhar import align
        from cifra import parse_cifra
        import relatorio
        cif = parse_cifra(open(a.cifra, encoding="utf-8").read())
        al = align(det["segments"], cif)
        relatorio.build(audio, base + "_comparacao.html", det, al, cif, titulo)
        json.dump(relatorio.to_json(det, al), open(base + "_comparacao.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1, default=str)
        print("Comparação com a cifra:", base + "_comparacao.html")


if __name__ == "__main__":
    main()
