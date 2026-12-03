"""Punto de entrada del contenedor del dashboard: `python -m app.run`."""
import os

import uvicorn


def main() -> None:
    uvicorn.run("app.main:app_factory", factory=True, host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8080")),
                workers=int(os.environ.get("WEB_CONCURRENCY", "2")), proxy_headers=True,
                forwarded_allow_ips=os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1"), access_log=False, timeout_keep_alive=15)


if __name__ == "__main__":
    main()
