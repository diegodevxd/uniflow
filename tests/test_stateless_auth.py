"""
tests/test_stateless_auth.py — Sesiones sin estado (HMAC) para despliegues multi-instancia.

Simula dos instancias de Vercel con bases SQLite distintas y comprueba que:
  - con UNIFLOW_STATELESS_AUTH=1 el token sigue siendo válido sin fila en `sesiones`;
  - un token alterado o expirado devuelve 401;
  - sin la variable se mantiene el comportamiento original (tabla `sesiones`).
"""

from __future__ import annotations

import sqlite3
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

USUARIO_STAFF = "control"
PASSWORD_STAFF = "Control2026!"


def _configurar_entorno(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, stateless: bool) -> None:
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(tmp_path / "instancia_a.db"))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(tmp_path / "comprobantes"))
    monkeypatch.setenv("TYPESAFE_API_KEY", "")
    monkeypatch.setenv("UNIFLOW_SESSION_SECRET", "secreto-de-prueba-stateless")
    if stateless:
        monkeypatch.setenv("UNIFLOW_STATELESS_AUTH", "1")
    else:
        monkeypatch.delenv("UNIFLOW_STATELESS_AUTH", raising=False)


@pytest.fixture()
def client_stateless(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    _configurar_entorno(tmp_path, monkeypatch, stateless=True)
    from database import reset_db

    reset_db()
    from app import app

    return TestClient(app)


@pytest.fixture()
def client_stateful(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    _configurar_entorno(tmp_path, monkeypatch, stateless=False)
    from database import reset_db

    reset_db()
    from app import app

    return TestClient(app)


def _login(client: TestClient) -> str:
    resp = client.post(
        "/api/auth/login",
        json={"usuario": USUARIO_STAFF, "password": PASSWORD_STAFF},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json().get("token") or ""
    assert token
    return token


def test_stateless_token_valido_entre_dos_instancias(
    client_stateless: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """El token emitido en la instancia A es válido en la instancia B (BD distinta)."""
    token = _login(client_stateless)
    assert token.count(".") == 1  # payload.firma en modo sin estado
    headers = {"Authorization": f"Bearer {token}"}

    # La instancia A no guarda estado de sesión.
    db_a = sqlite3.connect(tmp_path / "instancia_a.db")
    try:
        filas = db_a.execute("SELECT COUNT(*) FROM sesiones").fetchone()[0]
    finally:
        db_a.close()
    assert filas == 0

    # Instancia B: otra SQLite recién sembrada, sin la sesión del login.
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(tmp_path / "instancia_b.db"))
    resp = client_stateless.get("/api/auth/me", headers=headers)
    assert resp.status_code == 200, resp.text
    datos = resp.json()["usuario"]
    assert datos["username"] == USUARIO_STAFF
    assert datos["rol"] == "control_escolar"
    assert datos["es_personal"] is True


def test_stateless_token_alterado_da_401(client_stateless: TestClient) -> None:
    token = _login(client_stateless)
    # Alterar el primer carácter del payload (no el último de la firma) garantiza que
    # la firma HMAC deje de coincidir; el último carácter base64url solo cambia bits de
    # relleno y en algunos tokens no invalidaba la firma (test que flaqueaba ~1 de cada 16).
    alterado = ("B" if token[0] != "B" else "C") + token[1:]
    resp = client_stateless.get("/api/auth/me", headers={"Authorization": f"Bearer {alterado}"})
    assert resp.status_code == 401


def test_stateless_token_expirado_da_401(
    client_stateless: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from database import crear_token_sesion_sin_estado

    expirado = crear_token_sesion_sin_estado(
        username=USUARIO_STAFF,
        rol="control_escolar",
        matricula=None,
        sesion_id="SES-EXPIRADA",
        exp=time.time() - 60,
    )
    resp = client_stateless.get("/api/auth/me", headers={"Authorization": f"Bearer {expirado}"})
    assert resp.status_code == 401


def test_stateless_logout_no_revoca_token(client_stateless: TestClient) -> None:
    """En modo sin estado el logout no revoca: el cliente borra el token (documentado)."""
    token = _login(client_stateless)
    headers = {"Authorization": f"Bearer {token}"}
    assert client_stateless.post("/api/auth/logout", headers=headers).status_code == 200
    assert client_stateless.get("/api/auth/me", headers=headers).status_code == 200


def test_sin_variable_se_mantiene_la_tabla_sesiones(
    client_stateful: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Sin UNIFLOW_STATELESS_AUTH el token vive en `sesiones` y no cruza instancias."""
    token = _login(client_stateful)

    db_a = sqlite3.connect(tmp_path / "instancia_a.db")
    try:
        fila = db_a.execute("SELECT COUNT(*) FROM sesiones WHERE token = ?", (token,)).fetchone()[0]
    finally:
        db_a.close()
    assert fila == 1

    monkeypatch.setenv("UNIFLOW_DB_PATH", str(tmp_path / "instancia_b.db"))
    resp = client_stateful.get(
        "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 401
