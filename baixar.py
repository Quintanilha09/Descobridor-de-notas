"""Baixa o áudio de um link do YouTube, ou acha no YouTube a faixa de um link do Spotify.

O Spotify não deixa baixar o áudio (DRM). Do link do Spotify só pegamos o nome da
música e do artista, e procuramos a mesma faixa no YouTube.

Uso pessoal e de estudo: baixar do YouTube vai contra os termos de uso do serviço.
A responsabilidade pelo uso é de quem roda o script.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def _get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read().decode("utf-8", "replace")


def is_spotify(url: str) -> bool:
    return "spotify.com" in url or url.startswith("spotify:")


def spotify_query(url: str) -> str:
    """Retorna 'Artista - Música' a partir de um link de faixa do Spotify."""
    if url.startswith("spotify:track:"):
        url = "https://open.spotify.com/track/" + url.split(":")[-1]
    url = url.split("?")[0]
    title = artist = None
    try:
        title = json.loads(_get("https://open.spotify.com/oembed?url=" + url)).get("title")
    except Exception:
        pass
    try:
        page = _get(url)
        m = re.search(r'<meta property="og:description" content="([^"]+)"', page)
        if m:  # "Artista · Música · Song · 2019"
            artist = html.unescape(m.group(1)).split("·")[0].strip()
        if not title:
            m = re.search(r'<meta property="og:title" content="([^"]+)"', page)
            title = html.unescape(m.group(1)) if m else None
        if not artist:
            m = re.search(r"<title>(.*?)</title>", page)
            if m:  # "Música - song and lyrics by Artista | Spotify"
                mm = re.search(r"by (.+?) \|", html.unescape(m.group(1)))
                artist = mm.group(1) if mm else None
    except Exception:
        pass
    if not title:
        raise RuntimeError("Não consegui ler o nome da música no link do Spotify. "
                           "Cole o link do YouTube, ou rode com --busca \"artista música\".")
    return f"{artist} - {title}" if artist else title


def download(url_or_query: str, dest_dir: str) -> tuple[str, str]:
    """Baixa o áudio. Aceita link do YouTube, link do Spotify ou texto de busca.
    Retorna (caminho do arquivo, título do vídeo)."""
    if shutil.which("yt-dlp") is None and not _has_module("yt_dlp"):
        raise RuntimeError("Falta o yt-dlp. Instale com: pip install yt-dlp")
    os.makedirs(dest_dir, exist_ok=True)
    target = url_or_query
    if is_spotify(url_or_query):
        q = spotify_query(url_or_query)
        print(f"Spotify: {q}. Procurando no YouTube...")
        target = f"ytsearch1:{q} audio oficial"
    elif not re.match(r"^https?://", url_or_query):
        target = f"ytsearch1:{url_or_query}"
    cmd = [sys.executable, "-m", "yt_dlp", "-f", "bestaudio/best", "--no-playlist", "-x",
           "--audio-format", "m4a", "-o", os.path.join(dest_dir, "%(title).80s [%(id)s].%(ext)s"),
           "--print", "after_move:filepath", "--print", "title", "--no-simulate", "--quiet", "--no-warnings", target]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("O yt-dlp falhou:\n" + (r.stderr or r.stdout).strip()[-800:]
                           + "\nDica: atualize com  pip install -U yt-dlp")
    lines = [x for x in r.stdout.strip().splitlines() if x.strip()]
    title = lines[0] if len(lines) > 1 else os.path.basename(lines[-1])
    return lines[-1], title


def _has_module(name: str) -> bool:
    import importlib.util
    return importlib.util.find_spec(name) is not None


if __name__ == "__main__":
    print(download(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "downloads"))
