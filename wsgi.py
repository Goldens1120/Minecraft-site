"""Запуск на хостинге с WSGI (например, PythonAnywhere)."""
import io

import server

server.init_owner()


class Request(server.Handler):
    def __init__(self, environ):
        size = environ.get("CONTENT_LENGTH") or "0"
        self.headers = {"Content-Type": environ.get("CONTENT_TYPE", ""), "Content-Length": size,
                        "Cookie": environ.get("HTTP_COOKIE", ""),
                        "X-Forwarded-Proto": environ.get("HTTP_X_FORWARDED_PROTO", environ.get("wsgi.url_scheme", ""))}
        self.path = (environ.get("PATH_INFO") or "/") + "?" + environ.get("QUERY_STRING", "")
        self.client_address = (environ.get("HTTP_X_REAL_IP") or environ.get("REMOTE_ADDR", ""), 0)
        n = int(size) if size.isdigit() else 0
        self.rfile = io.BytesIO(environ["wsgi.input"].read(min(n, 4096)) if n else b"")
        self.wfile = io.BytesIO()
        self.status, self.out = "404 Not Found", []

    def send_response(self, code, message=None):
        self.status = f"{code} {self.responses.get(code, ('',))[0]}"

    def send_header(self, key, value):
        self.out.append((key, value))

    def end_headers(self):
        pass


def application(environ, start_response):
    r = Request(environ)
    r.handle_any(environ["REQUEST_METHOD"])
    start_response(r.status, r.out)
    return [r.wfile.getvalue()]
