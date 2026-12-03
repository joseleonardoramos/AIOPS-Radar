import datetime as dt
import logging
import pathlib
import sys
import warnings

import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent
for p in (RAIZ, RAIZ / "tests", RAIZ / "extractores"):         # extractores usa imports planos (from normalizar import ...)
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
warnings.filterwarnings("ignore")
logging.getLogger("httpx").setLevel(logging.WARNING)

from fastapi.testclient import TestClient  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.db import Database, Pool  # noqa: E402
from app.demo.seed import demo_factory  # noqa: E402
from app.main import create_app  # noqa: E402
from app.repo import Repo  # noqa: E402
from app.service import Compliance  # noqa: E402
from fakes.fuentes import Fuentes  # noqa: E402
from helpers import mundo  # noqa: E402


class CountingDb(Database):
    """Cuenta consultas para verificar cache y single-flight."""

    def __init__(self, pool):
        super().__init__(pool)
        self.log = []

    def query(self, sql, params=()):
        self.log.append((sql, tuple(params)))
        return super().query(sql, params)


def make_stack(**over):
    cfg = load_settings({"MODO_DEMO": "true", "STATIC_DIR": "/nonexistent", "LOG_LEVEL": "WARNING", **{k: str(v) for k, v in over.items()}})
    factory = demo_factory(cfg.tz)
    db = CountingDb(Pool(factory, size=8))
    return cfg, factory, db, Compliance(Repo(db, ""), cfg)


def dias_atras(hoy: dt.date, n: int) -> str:
    return (hoy - dt.timedelta(days=n)).isoformat()


@pytest.fixture(scope="module")
def stack():
    cfg, factory, db, svc = make_stack()
    app = create_app(cfg, svc)
    return {"cfg": cfg, "factory": factory, "db": db, "svc": svc, "app": app, "client": TestClient(app)}


@pytest.fixture(scope="module")
def client(stack):
    return stack["client"]


@pytest.fixture(scope="module")
def hoy(stack):
    return stack["factory"].hoy


@pytest.fixture(scope="session")
def crudo_hoy():
    """Respuestas crudas de las 3 APIs para hoy (formato real). Se copian por prueba: nunca se mutan."""
    return mundo.Mundo().crudo(0, dt.datetime.now(dt.timezone.utc))


@pytest.fixture
def fuentes(crudo_hoy):
    creados = []

    def crear(ad=None, pmp=None, epdr=None):
        f = Fuentes(list(crudo_hoy[0] if ad is None else ad), list(crudo_hoy[1] if pmp is None else pmp), list(crudo_hoy[2] if epdr is None else epdr)).iniciar()
        creados.append(f)
        return f
    yield crear
    for f in creados:
        f.detener()
