"""
Servidor HTTP que imita las TRES APIs reales con sus trampas documentadas (README original):
  ADManager Plus  GET /adm/api/v2/computers   header Authorization:<token> + X-Module   from/limit (limit>100 -> 400 "00000107")
  Patch Manager   GET /pmp/api/1.4/som/computers   header Authorization:<API key>      page/pagelimit   {"message_response": ...}
  WatchGuard EPDR POST /epdr/oauth/token (Basic) -> Bearer ; GET /epdr/rest/.../accounts/{id}/devices  top/skip  {"data", "total_items"}
Inyeccion de fallos: `fuentes.fallos["adm"] = [503, 503]` hace que las 2 siguientes peticiones a esa API devuelvan 503.
"""
import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TOKEN_AD, CLAVE_PMP, ID_EPDR, PW_EPDR, API_KEY_EPDR, CUENTA = "TOK-AD-123", "KEY-PMP-456", "ACCESS-ID", "ACCESS-PW", "API-KEY-789", "ACC-1"
BEARER = "BEARER-SECRETO-XYZ"


class Fuentes:
    def __init__(self, ad, pmp, epdr):
        self.ad, self.pmp, self.epdr = ad, pmp, epdr
        self.llamadas = []                 # (api, ruta, parametros)
        self.fallos = {}                   # api -> lista de codigos HTTP a devolver antes de responder bien
        self.rechaza_fields = False        # ADManager responde 400 si se le pide `fields`
        self.tokens_emitidos = 0
        self._lock = threading.Lock()
        self._srv = self._hilo = None
        self.base = ""

    # ---- ciclo de vida
    def iniciar(self):
        fuentes = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, codigo, cuerpo, extra=None):
                datos = json.dumps(cuerpo).encode()
                self.send_response(codigo)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(datos)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(datos)

            def _atender(self, metodo):
                u = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(u.query).items()}
                api = u.path.split("/")[1]
                with fuentes._lock:
                    fuentes.llamadas.append((api, u.path, q))
                    cola = fuentes.fallos.get(api)
                    if cola:
                        return self._json(cola.pop(0), {"error": "fallo simulado"}, {"Retry-After": "0"})
                h = self.headers
                if api == "adm" and u.path.endswith("/api/v2/computers"):
                    return fuentes._adm(self, q, h)
                if api == "pmp" and u.path.endswith("/api/1.4/som/computers"):
                    return fuentes._pmp(self, q, h)
                if api == "epdr" and u.path.endswith("/oauth/token") and metodo == "POST":
                    return fuentes._token(self, h)
                if api == "epdr" and u.path.endswith(f"/accounts/{CUENTA}/devices"):
                    return fuentes._epdr(self, q, h)
                self._json(404, {"error": "no existe " + u.path})

            def do_GET(self):
                self._atender("GET")

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self._atender("POST")

        self._srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self._hilo = threading.Thread(target=self._srv.serve_forever, daemon=True)
        self._hilo.start()
        self.base = f"http://127.0.0.1:{self._srv.server_address[1]}"
        return self

    def detener(self):
        if self._srv:
            self._srv.shutdown()
            self._srv.server_close()

    # ---- APIs
    def _adm(self, h, q, cab):
        if cab.get("Authorization") != TOKEN_AD or cab.get("X-Module") != "External API":
            return h._json(401, {"error": {"code": "00000105", "detail": "The given Authtoken is invalid.", "title": "Unauthorized"}})
        limite, desde = int(q.get("limit", 10)), int(q.get("from", 1))
        if not 1 <= limite <= 100:
            return h._json(400, {"error": {"code": "00000107", "detail": "limit is out of the valid range. The expected value is 1-100. Please try again.", "title": "Invalid Parameter"}})
        if self.rechaza_fields and "fields" in q:
            return h._json(400, {"error": {"code": "00000108", "detail": "Some columns given in fields parameter are invalid", "title": "Invalid Parameter"}})
        h._json(200, {"data": self.ad[desde - 1: desde - 1 + limite], "meta": {"total_no_of_objects": len(self.ad)}})

    def _pmp(self, h, q, cab):
        if cab.get("Authorization") != CLAVE_PMP:
            return h._json(401, {"message_response": {"status": "failed", "error_description": "Invalid API key"}})
        pagina, limite = int(q.get("page", 1)), int(q.get("pagelimit", 25))
        h._json(200, {"message_response": {"total": len(self.pmp), "computers": self.pmp[(pagina - 1) * limite: pagina * limite]}})

    def _token(self, h, cab):
        esperado = "Basic " + base64.b64encode(f"{ID_EPDR}:{PW_EPDR}".encode()).decode()
        if cab.get("Authorization") != esperado:
            return h._json(401, {"error": "invalid_client"})
        self.tokens_emitidos += 1
        h._json(200, {"access_token": BEARER, "token_type": "Bearer", "expires_in": 3600})

    def _epdr(self, h, q, cab):
        if cab.get("Authorization") != f"Bearer {BEARER}" or cab.get("WatchGuard-API-Key") != API_KEY_EPDR:
            return h._json(401, {"error": "unauthorized"})
        top, saltar = int(q.get("top", 100)), int(q.get("skip", 0))
        h._json(200, {"data": self.epdr[saltar: saltar + top], "total_items": len(self.epdr)})

    def env(self, **extra):
        """Variables de entorno que apuntan el pipeline a este servidor."""
        base = {"ADM_BASE_URL": self.base + "/adm", "ADM_AUTHTOKEN": TOKEN_AD, "ADM_DOMINIOS": "elcatador.local", "ADM_VERIFICAR_SSL": "false",
                "PMP_BASE_URL": self.base + "/pmp", "PMP_AUTHTOKEN": CLAVE_PMP, "PMP_VERIFICAR_SSL": "false",
                "EPDR_BASE_URL": self.base + "/epdr", "EPDR_AUTH_URL": self.base + "/epdr", "EPDR_API_KEY": API_KEY_EPDR,
                "EPDR_ACCESS_ID": ID_EPDR, "EPDR_ACCESS_PASSWORD": PW_EPDR, "EPDR_ACCOUNT_ID": CUENTA,
                "SQL_SERVIDOR": "fake-sql", "SQL_BASE_DATOS": "AIOPS", "SQL_USUARIO": "svc_aiops_carga", "SQL_CLAVE": "ClaveDePrueba!1",
                "TZ": "America/Santo_Domingo", "HTTP_BACKOFF": "0", "HTTP_REINTENTOS": "3"}
        base.update(extra)
        return base

    def llamadas_a(self, api):
        return [(r, q) for a, r, q in self.llamadas if a == api]
