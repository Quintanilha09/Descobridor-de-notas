"""Baixa o áudio de um link do YouTube (ou acha a música do Spotify no YouTube) e devolve
os bytes para o app analisar no próprio aparelho.

GET /api/audio?u=<link ou "artista música">        -> áudio (webm/opus ou m4a)
GET /api/audio?u=...&info=1                       -> só JSON com o que seria baixado
Erros voltam como JSON {"erro": "...", "codigo": "..."} com status 4xx/5xx.
"""
from http.server import BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs, quote
import glob
import json
import os
import re
import tempfile
import urllib.request

import yt_dlp

MAX_BYTES = 4_300_000      # limite de resposta da Vercel é 4,5 MB
MAX_SECONDS = 12 * 60
UA = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Mobile Safari/537.36"


class Falha(Exception):
    def __init__(self, codigo, msg, status=422):
        super().__init__(msg)
        self.codigo, self.msg, self.status = codigo, msg, status


def spotify_busca(url):
    """título e artista pela página pública da faixa (og:title / og:description)"""
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "pt-BR,en;q=0.8"})
    try:
        html = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", "ignore")
    except Exception:
        raise Falha("spotify", "Não consegui abrir esse link do Spotify.")
    t = re.search(r'<meta property="og:title" content="([^"]+)"', html)
    d = re.search(r'<meta property="og:description" content="([^"]+)"', html)
    titulo = t.group(1) if t else ""
    artista = d.group(1).split("·")[0].strip() if d else ""
    if not titulo:
        raise Falha("spotify", "Esse link do Spotify não é de uma música.")
    return f"{artista} {titulo}".strip()


def busca_youtube(q):
    """primeiro vídeo da busca do YouTube, lendo a página de resultados (mais estável que a busca do yt-dlp em datacenter)"""
    url = "https://www.youtube.com/results?hl=pt&gl=BR&search_query=" + quote(q)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "pt-BR,en;q=0.8",
                                               "Cookie": "CONSENT=YES+1; SOCS=CAI"})
    try:
        html = urllib.request.urlopen(req, timeout=12).read().decode("utf-8", "ignore")
    except Exception:
        return None
    m = re.search(r'"videoRenderer":\{"videoId":"([\w-]{11})"', html) or re.search(r'"videoId":"([\w-]{11})"', html)
    return "https://www.youtube.com/watch?v=" + m.group(1) if m else None


def busca_ou_ytsearch(q):
    return busca_youtube(q) or "ytsearch1:" + q


def alvo(u):
    u = u.strip()
    if not u:
        raise Falha("vazio", "Cole um link do YouTube ou do Spotify.", 400)
    if not re.match(r"https?://", u):
        return busca_ou_ytsearch(u), u  # texto livre: busca no YouTube
    host = urlparse(u).netloc.lower()
    if "spotify.com" in host:
        if "/track/" not in u:
            raise Falha("spotify", "Use o link de uma música do Spotify (não de playlist ou álbum).")
        q = spotify_busca(u)
        return busca_ou_ytsearch(q), q
    if any(h in host for h in ("youtube.com", "youtu.be", "music.youtube.com")):
        return u, None
    raise Falha("link", "Só aceito links do YouTube ou do Spotify.", 400)


def baixar(u, so_info=False):
    alvo_url, busca = alvo(u)
    tmp = tempfile.mkdtemp(dir="/tmp")
    opts = {
        "quiet": True, "no_warnings": True, "noplaylist": True, "playlist_items": "1",
        "format": "worstaudio[acodec^=opus]/worstaudio[ext=m4a]/worstaudio/worst",
        "outtmpl": os.path.join(tmp, "a.%(ext)s"),
        "socket_timeout": 15, "retries": 1, "cachedir": False,
        "http_headers": {"User-Agent": UA},
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(alvo_url, download=False)
            if info.get("_type") == "playlist":
                info = (info.get("entries") or [None])[0]
                if not info:
                    raise Falha("nada", "Não achei essa música no YouTube.")
            dur = info.get("duration") or 0
            if dur > MAX_SECONDS:
                raise Falha("longo", "Esse vídeo é longo demais (máximo 12 minutos).")
            meta = {"titulo": info.get("title"), "duracao": dur, "busca": busca,
                    "formato": info.get("format_id"), "ext": info.get("ext")}
            if so_info:
                return None, meta
            ydl.process_info(info)
    except Falha:
        raise
    except Exception as e:  # yt-dlp: bloqueio, vídeo privado, etc.
        txt = str(e)
        if re.search(r"bot|Sign in|429|403|confirm", txt, re.I):
            raise Falha("bloqueado", "O YouTube bloqueou o download pelo servidor.", 503)
        if re.search(r"private|unavailable|removed", txt, re.I):
            raise Falha("indisponivel", "Esse vídeo está privado ou indisponível.")
        f = Falha("falha", "Não consegui baixar esse áudio.", 502)
        f.detalhe = txt[:300]
        raise f
    arqs = glob.glob(os.path.join(tmp, "a.*"))
    if not arqs:
        raise Falha("falha", "Não consegui baixar esse áudio.", 502)
    with open(arqs[0], "rb") as f:
        data = f.read()
    if len(data) > MAX_BYTES:
        raise Falha("grande", "O áudio ficou grande demais para o servidor grátis.")
    meta["ext"] = arqs[0].rsplit(".", 1)[-1]
    return data, meta


class handler(BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Expose-Headers", "X-Titulo, X-Busca")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Access-Control-Allow-Methods", "GET")
        self.end_headers()

    def _json(self, status, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        q = parse_qs(urlparse(self.path).query)
        u = (q.get("u") or [""])[0]
        if (q.get("diag") or ["0"])[0] == "1":  # diagnóstico da busca
            url = "https://www.youtube.com/results?hl=pt&gl=BR&search_query=" + quote(u)
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Cookie": "CONSENT=YES+1; SOCS=CAI"})
            try:
                r = urllib.request.urlopen(req, timeout=12)
                h = r.read().decode("utf-8", "ignore")
                return self._json(200, {"url": r.geturl(), "len": len(h), "ids": re.findall(r'"videoId":"([\w-]{11})"', h)[:5],
                                        "contentIds": re.findall(r'"contentId":"([\w-]{11})"', h)[:5], "inicio": h[:300]})
            except Exception as e:
                return self._json(200, {"erro": str(e)[:300]})
        so_info = (q.get("info") or ["0"])[0] == "1"
        try:
            data, meta = baixar(u, so_info)
        except Falha as f:
            return self._json(f.status, {"erro": f.msg, "codigo": f.codigo, "detalhe": getattr(f, "detalhe", "")})
        except Exception as e:
            return self._json(500, {"erro": "Erro no servidor.", "codigo": "interno", "detalhe": str(e)[:300]})
        if so_info:
            return self._json(200, meta)
        self.send_response(200)
        self._cors()
        self.send_header("Content-Type", "audio/webm" if meta["ext"] == "webm" else "audio/mp4")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Titulo", quote(meta.get("titulo") or ""))
        self.send_header("X-Busca", quote(meta.get("busca") or ""))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)
