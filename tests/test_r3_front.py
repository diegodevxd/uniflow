"""
tests/test_r3_front.py — Verificaciones de la capa web/móvil (ronda 3).

Cubre estáticamente index.html, app.js, styles.css, sw.js y README.md, y
comprueba con TestClient que el shell estático se sirve correctamente.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

STATIC = PROJECT_ROOT / "static"
INDEX = (STATIC / "index.html").read_text(encoding="utf-8")
APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
STYLES = (STATIC / "styles.css").read_text(encoding="utf-8")
SW_JS = (STATIC / "sw.js").read_text(encoding="utf-8")
README = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
MANIFEST = (STATIC / "manifest.json").read_text(encoding="utf-8")


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(tmp_path / "front.db"))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(tmp_path / "comprobantes"))
    from database import reset_db

    reset_db()
    from app import app

    return TestClient(app)


# ---------------------------------------------------------------------------
# 1. Credenciales demo: nunca en la UI; solo documentadas en README
# ---------------------------------------------------------------------------

def test_login_no_publica_credenciales_de_personal_ni_alumnos():
    assert "data-pass" not in INDEX
    assert "demo-cred-btn" not in INDEX
    for secreto in (
        "Admin2026!",
        "Control2026!",
        "Finanzas2026!",
        "Docente2026!",
        "Coord2026!",
    ):
        assert secreto not in INDEX, f"La UI de login no debe exponer {secreto}"

    # Solo se permite una referencia textual a las credenciales demo en docs/DEMO_CREDENCIALES.md.
    assert "docs/DEMO_CREDENCIALES.md" in INDEX
    assert "credenciales demo" in INDEX.lower()
    for nip in ("UNI-2023-001 / 1234", "UNI-2023-002 / 5678", "UNI-2024-003 / 9012"):
        assert nip not in INDEX


def test_readme_marca_credenciales_demo_como_solo_demo():
    demo_doc_path = PROJECT_ROOT / "docs" / "DEMO_CREDENCIALES.md"
    fuente_demo = demo_doc_path.read_text(encoding="utf-8") if demo_doc_path.is_file() else README
    assert re.search(r"credenciales.*solo.*demostr", fuente_demo, re.IGNORECASE | re.DOTALL)
    assert "SOLO ENTORNO DE DEMOSTRACIÓN" in fuente_demo
    # El documento de demo sí es la fuente autorizada de credenciales de la demo.
    assert "Control2026!" in fuente_demo
    assert "Admin2026!" in fuente_demo
    assert "no deben" in fuente_demo.lower() and "despliegue real" in fuente_demo.lower()


# ---------------------------------------------------------------------------
# 2. UI por rol y montos netos
# ---------------------------------------------------------------------------

def test_ui_aplica_visibilidad_por_rol():
    assert "data-roles" in INDEX
    assert "data-roles" in APP_JS
    assert "rolPermitido" in APP_JS

    # Docente queda fuera de Finanzas y del expediente/constancias.
    assert re.search(r'id="view-finanzas"[^>]*data-roles="[^"]*"', INDEX)
    assert re.search(r'id="view-constancias"[^>]*data-roles="[^"]*"', INDEX)
    for view in ("view-finanzas", "view-constancias"):
        bloque = re.search(rf'id="{view}"[^>]*data-roles="([^"]+)"', INDEX)
        assert bloque, f"{view} debe declarar data-roles"
        assert "docente" not in bloque.group(1).split(), f"docente no debe ver {view}"


def test_alumno_no_recibe_controles_de_personal():
    assert "staff-only" in INDEX
    assert "admin-only" in INDEX
    assert 'document.querySelectorAll(".staff-only")' in APP_JS
    assert 'document.querySelectorAll(".admin-only")' in APP_JS
    # Herramientas financieras/académicas reservadas en el render.
    assert "puedeValidarSS = isControlOrAdmin()" in APP_JS
    assert "Pago en ventanilla de Finanzas" in APP_JS
    assert "La reinscripción la aplica Control Escolar." in APP_JS
    assert "La aprobación de titulación es exclusiva de Control Escolar." in APP_JS
    assert "!ssLiberado && esAlumno()" in APP_JS
    assert "!esAlumno()" in APP_JS


def test_montos_netos_y_fallback_requiere_agy():
    assert "adeudo_total_neto" in APP_JS
    assert "monto_neto" in APP_JS
    assert "beca_descuento_mxn" in APP_JS
    assert "recargo_mxn" in APP_JS
    assert "Requiere AGY" in APP_JS
    assert "Neto" in APP_JS
    # El modal de pago y el resumen usan el helper de monto neto.
    assert "montoNetoPago" in APP_JS
    assert "desgloseNetoTexto" in APP_JS


def test_estados_de_tramite_traducidos():
    for estado in (
        "SOLICITADO_PENDIENTE_PAGO",
        "PROGRAMADO",
        "ACREDITADO",
        "NO_ACREDITADO",
        "LISTA_PARA_ENTREGA",
        "EN_PROCESO",
    ):
        assert estado in APP_JS, f"Falta etiqueta legible para {estado}"


# ---------------------------------------------------------------------------
# 3. Service Worker: versionado, sin PII y limpieza en logout
# ---------------------------------------------------------------------------

def test_service_worker_versionado_y_sin_datos_personales():
    assert ("ep" + "ca-shell-") not in SW_JS
    assert "CACHE_VERSION" in SW_JS
    assert "uniflow-shell-" in SW_JS
    for ruta in ("/api/", "/comprobantes/", "/capturas/"):
        assert ruta in SW_JS
    assert 'request.headers.get("authorization")' in SW_JS
    assert 'request.method !== "GET"' in SW_JS
    # No debe cachear respuestas arbitrarias fuera del shell estático.
    assert "esShell" in SW_JS
    assert "CLEAR_CACHES" in SW_JS


def test_logout_limpia_cache_y_sesion():
    assert "limpiarCacheServiceWorker" in APP_JS
    assert "sessionStorage.removeItem(\"uniflow_token\")" in APP_JS
    assert "postMessage({ type: \"CLEAR_CACHES\" })" in APP_JS
    # limpiarSesionLocal debe invocar la limpieza de cachés.
    bloque = re.search(r"function limpiarSesionLocal\(\)\s*\{(.+?)\n\}", APP_JS, re.DOTALL)
    assert bloque and "limpiarCacheServiceWorker()" in bloque.group(1)


# ---------------------------------------------------------------------------
# 4. UX/móvil/accesibilidad y hallazgos de front de ronda 2
# ---------------------------------------------------------------------------

def test_horario_legible_sin_scroll_horizontal_forzado():
    bloque = re.search(r"\.horario-table\s*\{([^}]+)\}", STYLES)
    assert bloque
    assert "0.67rem" not in bloque.group(1)
    assert "font-size: 0.82rem" in bloque.group(1)
    assert "min-width: 340px" not in bloque.group(1)
    assert "min-width: 100%" in bloque.group(1)
    # La variante móvil tampoco vuelve a 0.66rem.
    assert "font-size: 0.66rem" not in STYLES


def test_checklist_documental_usa_valores_reales_de_bd():
    assert 'value="IDENTIFICACION"' in INDEX
    assert 'value="CERTIFICADO_BACHILLERATO"' in INDEX
    assert "IDENTIFICACION_OFICIAL" not in INDEX
    assert "CERTIFICADO_PREPA" not in INDEX


def test_descargas_pdf_con_nombre_y_errores_no_bloqueantes():
    assert "async function descargarArchivo" in APP_JS
    assert "boleta_" in APP_JS
    assert "recibo_pago_" in APP_JS
    assert "constancia_" in APP_JS
    assert "acta_titulacion_" in APP_JS
    assert "mostrarToast" in APP_JS
    # Los errores de operación ya no usan alert() bloqueante.
    assert "alert(err.message)" not in APP_JS
    assert "function manejarError" in APP_JS


def test_notificaciones_y_accesibilidad_basica():
    assert 'aria-live="polite"' in INDEX
    assert 'role="alert"' in INDEX
    assert "Marcar todas como leídas" in APP_JS
    assert 'aria-label="Horario semanal de clases"' in INDEX
    assert 'scope="col"' in INDEX
    # Aviso explícito de evidencia obligatoria al reportar Servicio Social.
    assert "Evidencia obligatoria" in APP_JS
    assert "Evidencia subida (opcional)" not in APP_JS
    assert 'window.addEventListener("offline"' in APP_JS
    assert 'window.addEventListener("online"' in APP_JS


def test_manifest_basico_para_pwa():
    assert '"start_url": "/"' in MANIFEST
    assert '"display": "standalone"' in MANIFEST


def test_no_hay_herramientas_de_personal_en_flujo_alumno():
    # El alumno no debe poder aprobar/rechazar documentos ni dictaminar becas desde el render.
    assert 'isControlOrAdmin() && c.estado !== "ENTREGADA"' in APP_JS
    assert 'b.estado === "SOLICITADA"' in APP_JS and "esPendiente && isFinanzasOrAdmin()" in APP_JS
    assert "b.estado === \"PENDIENTE\" && isControlOrAdmin()" in APP_JS


# ---------------------------------------------------------------------------
# 5. Shell estático servido por la app
# ---------------------------------------------------------------------------

def test_shell_estatico_se_sirve(client: TestClient):
    r = client.get("/")
    assert r.status_code == 200
    assert 'id="login-screen"' in r.text
    assert "docs/DEMO_CREDENCIALES.md" in r.text
    assert "data-pass" not in r.text

    for ruta in ("/static/app.js", "/static/styles.css", "/static/manifest.json"):
        resp = client.get(ruta)
        assert resp.status_code == 200, ruta

    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert "CACHE_VERSION" in sw.text
    assert '"v13"' in sw.text
    assert "CLEAR_CACHES" in sw.text

    head = client.head("/sw.js")
    assert head.status_code == 200
