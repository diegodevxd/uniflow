"""
tests/test_mejoras_backend.py — Mejoras de backend para presentación ante empresas.

Cubre:
  - Los nuevos campos del chat: `agente`, `ruta`, `traza` y `latencia_ms`.
  - El endpoint `GET /api/ia/estado`.
  - El circuit breaker del motor externo Jev (no reintenta tras un 401).
"""

from __future__ import annotations

import io
import sys
import urllib.error
import urllib.request
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_mejoras_backend.db"
    comp_dir = tmp_path / "comprobantes"
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(db_file))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(comp_dir))
    monkeypatch.setenv("TYPESAFE_API_KEY", "")
    monkeypatch.delenv("UNIFLOW_LLM_DISABLED", raising=False)
    from database import reset_db

    reset_db()

    # Reinicia el estado del circuit breaker de Jev entre pruebas.
    from mini_crew_local import _JEV_ESTADO

    _JEV_ESTADO.update(
        {
            "disponible": False,
            "verificado": False,
            "detalle": "No verificado aún.",
            "ultimo_error": None,
        }
    )
    yield db_file


def _login(client: TestClient, usuario: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"usuario": usuario, "password": password})
    assert r.status_code == 200, f"Login falló para {usuario}: {r.text}"
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_chat_incluye_agente_ruta_traza_y_latencia(monkeypatch):
    from mini_crew_local import LocalLLM
    from agentes_uni import despachar_consulta_agente

    monkeypatch.setattr(
        LocalLLM,
        "chat",
        lambda _s, messages, tools=None: {"choices": [{"message": {"content": "Respuesta simulada"}}]},
    )

    r = despachar_consulta_agente(
        "UNI-2023-001", "¿Cuánto debo y cuál es mi CLABE?", es_personal=False
    )
    # Nuevos campos
    assert r["agente"]
    assert r["ruta"] == "determinista"
    assert isinstance(r["traza"], list) and len(r["traza"]) >= 2
    assert isinstance(r["latencia_ms"], (int, float))
    assert any("Finanzas" in paso for paso in r["traza"])
    assert any("anti-alucinación" in paso for paso in r["traza"])
    # Los campos previos siguen intactos
    assert r["agente_usado"]
    assert "tiempo_ms" in r
    assert "respuesta" in r


def test_chat_ruta_fallback_sin_llm(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    monkeypatch.setenv("UNIFLOW_LLM_DISABLED", "1")
    r = despachar_consulta_agente(
        "UNI-2023-001", "Necesito orientación general sobre mi expediente", es_personal=False
    )
    assert r["ruta"] == "fallback"
    assert any("plantilla" in paso for paso in r["traza"])


def test_nota_pago_demo_uniforme(monkeypatch):
    from mini_crew_local import LocalLLM
    from agentes_uni import despachar_consulta_agente

    monkeypatch.setattr(
        LocalLLM,
        "chat",
        lambda _s, messages, tools=None: {"choices": [{"message": {"content": "Respuesta simulada"}}]},
    )
    r = despachar_consulta_agente(
        "UNI-2023-001", "¿Cómo pago mi cuatrimestre?", es_personal=False
    )
    assert "Modo demostración: el pago no se envía a un banco real." in r["respuesta"]
    assert "Banxico" not in r["respuesta"]
    assert "conciliación Banxico" not in r["respuesta"]


def test_endpoint_ia_estado(monkeypatch):
    from mini_crew_local import LocalLLM, _JEV_ESTADO

    monkeypatch.setattr(LocalLLM, "is_available", lambda self: True)
    monkeypatch.setattr(LocalLLM, "list_local_models", lambda self: [{"name": "bonsai-2:2b"}])
    _JEV_ESTADO.update(
        {
            "disponible": False,
            "verificado": True,
            "detalle": "TYPESAFE_API_KEY no configurada.",
            "ultimo_error": None,
        }
    )

    from app import app

    client = TestClient(app)
    headers = _login(client, "UNI-2023-001", "1234")

    resp = client.get("/api/ia/estado", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert {"modelo", "ollama_ok", "modelo_cargado", "jev", "jev_alcance", "jev_solo_pregunta"} <= set(data)
    assert data["ollama_ok"] is True
    assert data["modelo_cargado"] is True
    assert data["jev"] == "no disponible (usando clasificador local)"
    assert data["jev_solo_pregunta"] is True
    assert "solo recibe la pregunta" in data["jev_alcance"]

    # Con Jev disponible, reporta "activo".
    _JEV_ESTADO.update({"disponible": True})
    resp2 = client.get("/api/ia/estado", headers=headers)
    assert resp2.status_code == 200
    assert resp2.json()["jev"] == "activo"


def test_jev_circuit_breaker_no_reintenta(monkeypatch):
    from mini_crew_local import consultar_jev_decision, estado_jev

    monkeypatch.setenv("TYPESAFE_API_KEY", "clave-invalida-demo")
    llamadas = {"n": 0}

    def _urlopen_fake(req, timeout=None):
        llamadas["n"] += 1
        raise urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, io.BytesIO(b""))

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen_fake)

    r1 = consultar_jev_decision("hola")
    assert r1["usado"] is False
    assert llamadas["n"] == 1

    # La segunda consulta NO debe volver a tocar la red (circuit breaker).
    r2 = consultar_jev_decision("hola otra vez")
    assert r2["usado"] is False
    assert llamadas["n"] == 1

    estado = estado_jev()
    assert estado["disponible"] is False
    assert "401" in estado["detalle"] and "renovar" in estado["detalle"]


def test_jev_deshabilitado_por_variable_no_llama_red(monkeypatch):
    from mini_crew_local import consultar_jev_decision, jev_habilitado

    monkeypatch.setenv("UNIFLOW_JEV_ENABLED", "0")
    monkeypatch.setenv("TYPESAFE_API_KEY", "clave-dummy")

    def _no_llamar(*_a, **_k):
        raise AssertionError("No debe llamarse a Jev con UNIFLOW_JEV_ENABLED=0")

    monkeypatch.setattr(urllib.request, "urlopen", _no_llamar)

    assert jev_habilitado() is False
    r = consultar_jev_decision("hola")
    assert r["usado"] is False
    assert "UNIFLOW_JEV_ENABLED" in r["detalle"]


def test_jev_solo_envia_pregunta_sin_datos_alumno(monkeypatch):
    import json
    from mini_crew_local import AGENT_CRITERIA, LocalLLM
    from agentes_uni import despachar_consulta_agente

    monkeypatch.setenv("UNIFLOW_JEV_ENABLED", "1")
    monkeypatch.setenv("TYPESAFE_API_KEY", "clave-dummy-privacidad")
    enviados: list[dict] = []

    class _FakeResp:
        def __init__(self, body: bytes):
            self._body = body

        def read(self, *_a):
            return self._body

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    def _urlopen_capture(req, timeout=None):
        payload = json.loads(req.data.decode("utf-8"))
        enviados.append(payload)
        return _FakeResp(
            json.dumps(
                {
                    "model": "jev-latest",
                    "answers": {
                        "agente_destino": {"choice": "finanzas", "confidence": 0.92},
                        "accion_sugerida": {"choice": "verificar_pagos_spei", "confidence": 0.9},
                        "es_consulta_segura": {"noul": 0.98},
                    },
                }
            ).encode("utf-8")
        )

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen_capture)
    monkeypatch.setattr(
        LocalLLM,
        "chat",
        lambda _s, messages, tools=None: {"choices": [{"message": {"content": "Respuesta simulada"}}]},
    )

    pregunta = "¿Cuánto debo del cuatrimestre actual?"
    despachar_consulta_agente("UNI-2023-001", pregunta, es_personal=False)
    assert len(enviados) == 1
    enviado = enviados[0]
    state = enviado["state"]
    assert set(state.keys()) == {"mensaje", "agentes_posibles"}
    assert state["mensaje"] == pregunta
    assert set(state["agentes_posibles"]) == set(AGENT_CRITERIA.keys())

    serializado = json.dumps(enviado, ensure_ascii=False)
    for prohibido in ("UNI-2023-001", "CRUZ HERNANDEZ", "ALEJANDRO", "3450", "440"):
        assert prohibido not in serializado, f"Se filtró '{prohibido}' hacia Jev"


def test_verificar_folio_redirige_a_vista_unica():
    from app import app

    client = TestClient(app)

    resp = client.get("/verificar/TEST-FOLIO-001", follow_redirects=False)
    assert resp.status_code in (302, 307)
    assert resp.headers["location"] == "/?verificar=TEST-FOLIO-001"

    resp_api = client.get("/api/verificar/NO-EXISTE-999")
    assert resp_api.status_code == 404


def test_base_verificacion_qr_deriva_de_x_forwarded(monkeypatch):
    monkeypatch.delenv("UNIFLOW_VERIFY_BASE_URL", raising=False)
    from comprobantes_pdf import _base_verificacion, configurar_base_verificacion
    from app import _derivar_base_url_publica

    class _H:
        def __init__(self, d):
            self._d = d

        def get(self, k, default=""):
            return self._d.get(k, default)

    class _URL:
        scheme = "http"

    class _Req:
        def __init__(self, headers):
            self.headers = headers
            self.url = _URL()

    # Detrás del túnel Cloudflare: X-Forwarded-Proto/X-Forwarded-Host definen la base.
    base = _derivar_base_url_publica(_Req(_H({"x-forwarded-proto": "https", "x-forwarded-host": "demo.trycloudflare.com"})))
    assert base == "https://demo.trycloudflare.com"

    # Sin reenvío, se usa el Host de la petición.
    base2 = _derivar_base_url_publica(_Req(_H({"host": "192.168.1.5:8010"})))
    assert base2 == "http://192.168.1.5:8010"

    # La variable de entorno tiene prioridad sobre el contexto.
    monkeypatch.setenv("UNIFLOW_VERIFY_BASE_URL", "https://fija.example.com")
    assert _base_verificacion() == "https://fija.example.com"

    # Si no hay env, se usa el contexto configurado para la petición.
    monkeypatch.delenv("UNIFLOW_VERIFY_BASE_URL", raising=False)
    configurar_base_verificacion("https://ctx.example.com")
    assert _base_verificacion() == "https://ctx.example.com"


def test_database_sin_datos_reales():
    txt = (PROJECT_ROOT / "database.py").read_text(encoding="utf-8")
    prohibidos = (
        "".join(["5242", "21048"]),
        "".join(["Man", "cera"]),
        "".join(["MAN", "CERA"]),
        "".join(["Acosta ", "Andrade"]),
        "".join(["Mon", "tañez"]),
        "".join(["Santos ", "Pompa"]),
        "".join(["Gara", "vito"]),
        "".join(["Man", "cilla"]),
        "".join(["Mendoza ", "Jiménez"]),
        "".join(["F-", "CALI"]),
        "".join(["Plantel ", "Norte"]),
        "".join(["EP", "CA"]),
    )
    for prohibido in prohibidos:
        assert prohibido not in txt, f"Dato real '{prohibido}' encontrado en database.py"
