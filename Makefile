.PHONY: frontend test e2e demo build up down logs job verificar comparar bench api-doc
PY ?= python

frontend:     ## compila el frontend a static/
	$(PY) frontend/build.py
test:         ## toda la suite (no necesita SQL Server ni las APIs)
	PYTHONPATH=. $(PY) -m pytest tests -q
e2e:          ## navegador real: APIs falsas -> pipeline -> SQL -> dashboard
	$(PY) tests/e2e/run_e2e.py
demo:         ## dashboard con datos de ejemplo en http://localhost:8080
	MODO_DEMO=true $(PY) -m app.run
build:
	docker compose build
up:           ## dashboard (8081) + programador diario
	docker compose up -d
down:
	docker compose down
logs:
	docker compose logs -f
job:          ## una corrida manual completa
	docker compose run --rm conciliacion --modo completo
verificar:    ## ¿la base cumple el contrato? ¿las cifras cuadran?
	$(PY) tools/verificar_bd.py --url http://localhost:8081
comparar:     ## v1 contra v2 sobre la misma base
	$(PY) tools/comparar_v1_v2.py --v1 http://localhost:8080 --v2 http://localhost:8081
bench:
	$(PY) tools/benchmark.py --url http://localhost:8081
api-doc:
	PYTHONPATH=. $(PY) tools/gen_api_doc.py
