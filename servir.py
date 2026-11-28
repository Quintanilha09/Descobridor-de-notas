"""Abre o modo ao vivo no navegador (http://localhost:8765).

O navegador só libera o microfone em páginas seguras; "localhost" conta como seguro.
Uso:  python servir.py
"""
import functools
import http.server
import os
import threading
import webbrowser

PORT = 8765
pasta = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ao_vivo")
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=pasta)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), handler)
url = f"http://localhost:{PORT}/"
print("Modo ao vivo em", url, "(Ctrl+C para sair)")
threading.Timer(0.8, lambda: webbrowser.open(url)).start()
try:
    srv.serve_forever()
except KeyboardInterrupt:
    pass
