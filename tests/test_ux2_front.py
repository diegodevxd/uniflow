"""
tests/test_ux2_front.py — UX Ronda 2 · Interfaz (OpenCode-FRONT).

Verifica de forma estática y con TestClient que el shell incluye:
- Campana de notificaciones con contador y refresco por /api/novedades.
- Mensajes de resultado persistentes (no solo toasts) con causa y qué hacer.
- Confirmaciones antes de aprobar/rechazar becas, bajas y acciones irreversibles.
- Alumno en foco persistente entre recargas (sessionStorage).
- Textos coherentes de Servicio Social (evidencia obligatoria, tope 40 h).
- Modal de personal "Registrar horas" con evidencia, topes y respuesta del backend.
- Reingreso visible en BAJA_TEMPORAL y extraordinarios solo de materias reprobadas.
- Pantallas de ventanilla: alta de alumno con NIP, cobrar en caja y corte del día.
- Accesibilidad: 16 px y botones de 44 px en vistas de personal; horario Hoy/Mañana.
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


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(tmp_path / "ux2_front.db"))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(tmp_path / "comprobantes"))
    from database import reset_db

    reset_db()
    from app import app

    return TestClient(app)


# ---------------------------------------------------------------------------
# 1. Campana visible y actualización sin F5
# ---------------------------------------------------------------------------

def test_campana_visible_para_alumno_y_personal():
    for ident in ("btn-notif-bell", "badge-notif-header", "btn-notif-toolbar", "badge-notif-toolbar"):
        assert f'id="{ident}"' in INDEX, f"Falta la campana/contador {ident}"
    # La campana está en la cabecera y en la barra superior de personal.
    assert INDEX.index("btn-notif-bell") < INDEX.index("btn-menu")
    assert INDEX.index("btn-notif-toolbar") < INDEX.index("btn-vista-bandeja")
    assert "abrirNotificaciones" in APP_JS
    assert "actualizarBadgesNotificaciones" in APP_JS
    assert "state.notifNoLeidas" in APP_JS


def test_novedades_refresca_y_avisa_en_humano():
    assert "/api/novedades" in APP_JS
    assert "setInterval" in APP_JS
    assert "visibilitychange" in APP_JS
    assert "mensajeNovedadHumano" in APP_JS
    assert "Tu constancia ya está lista" in APP_JS
    assert "mostrarNovedadDiscreta" in APP_JS
    # Un fallo de sondeo no deja el chip contando eternamente.
    assert "Sin conexión de actualización" in APP_JS
    assert "state.pollError" in APP_JS


# ---------------------------------------------------------------------------
# 2. Resultados persistentes, nunca fallar en silencio
# ---------------------------------------------------------------------------

def test_resultados_persistentes_y_errores_con_causa():
    assert "function mostrarResultado" in APP_JS
    assert "resultado-persistente" in APP_JS
    assert ".resultado-persistente" in STYLES
    assert "function explicarError" in APP_JS
    assert "Falta la evidencia" in APP_JS
    assert "No se guardó" in APP_JS
    # manejarError ya no depende solo del toast efímero.
    bloque = re.search(r"function manejarError\(.*?\n\}", APP_JS, re.DOTALL)
    assert bloque and "mostrarBannerAccion" in bloque.group(0)
    # Los pagos y el Servicio Social muestran su resultado dentro del flujo.
    assert 'id="sim-ss-res"' in APP_JS
    assert 'id="sim-pago-recibo"' in APP_JS


# ---------------------------------------------------------------------------
# 3. Confirmaciones antes de acciones irreversibles
# ---------------------------------------------------------------------------

def test_confirmacion_beca_baja_y_motivo_obligatorio():
    # Aprobación de beca con nombre y porcentaje.
    assert "¿Seguro que deseas aprobar la beca de" in APP_JS
    assert "btn-beca-ok" in APP_JS
    # Baja: confirmación con consecuencias y motivo obligatorio (no "Motivos personales").
    assert "Solicitar baja temporal" in APP_JS
    assert "Perderás el cuatrimestre en curso" in APP_JS
    assert 'value="Motivos personales"' not in APP_JS
    # Rechazos siempre con motivo (>= 5 caracteres) vía confirmarAccionDialogo(..., true).
    assert APP_JS.count("confirmarAccionDialogo(") >= 12
    assert "Motivo obligatorio" in APP_JS
    assert "motivo.length < 5" in APP_JS
    # Credencial entregada y titulación también piden confirmación.
    assert "Confirmar entrega de credencial" in APP_JS
    assert "Aprobar titulación" in APP_JS


# ---------------------------------------------------------------------------
# 4. Alumno en foco persistente
# ---------------------------------------------------------------------------

def test_alumno_en_foco_sobrevive_recarga():
    assert 'const FOCUS_KEY = "uniflow_focus_matricula"' in APP_JS
    assert "sessionStorage.setItem(FOCUS_KEY" in APP_JS
    assert "sessionStorage.removeItem(FOCUS_KEY)" in APP_JS
    assert "matriculaInicialParaSesion" in APP_JS
    # El arranque y el login usan la matrícula guardada en lugar de Diego fijo.
    inicio = re.search(r"\(async function start\(\).*?\}\)\(\);", APP_JS, re.DOTALL)
    assert inicio and "matriculaInicialParaSesion" in inicio.group(0)
    assert "state.matricula = data.usuario.matricula || \"UNI-2023-001\"" not in APP_JS


# ---------------------------------------------------------------------------
# 5. Textos coherentes
# ---------------------------------------------------------------------------

def test_textos_servicio_social_y_sin_jerga():
    assert "Evidencia obligatoria" in APP_JS
    assert "Evidencia subida (opcional)" not in APP_JS
    assert "40 h" in APP_JS and "160 h" not in APP_JS
    assert "máximo 40 h por reporte" in APP_JS or "máximo 40 h cada 7 días" in APP_JS
    # Jerga reemplazada por lenguaje llano.
    assert "SQLite" not in INDEX
    assert "Guardar en SQLite" not in INDEX
    assert "clave de rastreo del banco" in INDEX
    assert "Clave Rastreo CEP" not in APP_JS
    # Sin el acrónimo antiguo del proyecto en ningún archivo servido.
    for archivo in (INDEX, APP_JS, STYLES, SW_JS):
        assert ("ep" + "ca") not in archivo.lower()


# ---------------------------------------------------------------------------
# 6. Modal de personal "Registrar horas"
# ---------------------------------------------------------------------------

def test_modal_personal_registrar_horas_con_evidencia_y_topes():
    assert "Registrar horas (Personal)" in APP_JS
    assert "/api/servicio-social/registrar-personal" in APP_JS
    assert "validar_directamente" in APP_JS
    assert "sim-ss-archivo-nuevo" in APP_JS
    assert "type=\"file\"" in APP_JS
    assert "40 h por reporte" in APP_JS
    assert "40 h cada 7 días" in APP_JS
    # Tolerante a que el backend aún no publique el endpoint.
    assert "Disponible pronto" in APP_JS
    # Muestra la respuesta del backend (mensaje, folio, totales y evidencia).
    assert "horas_validadas_totales" in APP_JS
    assert "evidencia_url" in APP_JS


# ---------------------------------------------------------------------------
# 7. Reingreso y extraordinarios honestos
# ---------------------------------------------------------------------------

def test_reingreso_visible_en_baja_temporal():
    assert "/api/reingresos/solicitar" in APP_JS
    assert "Solicitar reingreso" in APP_JS
    assert "enBajaTemporal" in APP_JS
    assert "BAJA_TEMPORAL" in APP_JS
    assert "La baja definitiva no permite reingreso" in APP_JS or "baja es definitiva" in APP_JS


def test_extraordinarios_solo_reprobadas():
    assert "materias_elegibles_extraordinario" in APP_JS
    assert 'String(b.estado || "").toUpperCase() === "REPROBADA"' in APP_JS
    assert "No tienes materias reprobadas" in APP_JS
    # Ya no se ofrecen materias con 0.0 solo por calificación.
    assert "(Number(b.calificacion) < 6.0 || b.estado === \"REPROBADA\")" not in APP_JS


# ---------------------------------------------------------------------------
# 8. Horario Hoy/Mañana y constancia firmada
# ---------------------------------------------------------------------------

def test_horario_abre_en_hoy_y_marca_manana():
    assert "Hoy no tienes clases" in APP_JS
    assert "Mañana" in APP_JS
    assert "fechaDeDia" in APP_JS
    assert "horario-day-tab" in STYLES


def test_constancia_solo_descarga_si_esta_lista_y_firmada():
    assert "LISTA_PARA_DESCARGA" in APP_JS
    assert "Emitida sin firma de Rectoría" in APP_JS
    assert "Firmado por" in APP_JS or "firmado por" in APP_JS
    # La UI ya no promete firma para el estado legacy sin firmado_por.
    assert 'c.estado === "Emitida Digital" && Boolean(c.firmado_por)' in APP_JS


# ---------------------------------------------------------------------------
# 9. Pantallas de ventanilla (Don Ramón)
# ---------------------------------------------------------------------------

def test_alta_alumno_con_nip_grande_copiar_e_imprimir():
    assert 'id="view-alta-alumno"' in INDEX
    assert 'id="form-alta-alumno"' in INDEX
    assert "NIP inicial" in INDEX
    assert "btn-alta-copiar-nip" in APP_JS
    assert "btn-alta-imprimir" in APP_JS
    assert "nip-destacado" in STYLES
    assert "/api/db/alumnos/crear" in APP_JS


def test_cobrar_en_caja_y_corte_del_dia():
    assert 'id="view-caja"' in INDEX
    assert 'id="view-corte"' in INDEX
    assert "/api/caja/cobrar" in APP_JS
    assert "/api/cortes-caja/hoy" in APP_JS
    assert "Registrar cobro y generar recibo" in INDEX
    assert "Descargar CSV" in INDEX
    assert "btn-caja-cobrar" in APP_JS
    assert "btn-corte-csv" in APP_JS
    # Si el endpoint aún no existe, se avisa en vez de romper.
    assert "estará disponible pronto" in APP_JS


# ---------------------------------------------------------------------------
# 10. Accesibilidad y shell
# ---------------------------------------------------------------------------

def test_accesibilidad_personal_y_botones_grandes():
    assert "body.is-staff" in STYLES
    assert "font-size: 16px" in STYLES
    assert "min-height: 44px" in STYLES
    assert "btn-touch-lg" in STYLES
    # El alumno también tiene botones táctiles.
    assert "min-height: 44px" in STYLES


def test_shell_sirve_campana_y_pantallas(client: TestClient):
    r = client.get("/")
    assert r.status_code == 200
    assert 'id="btn-notif-bell"' in r.text
    assert 'id="view-alta-alumno"' in r.text
    assert 'id="view-caja"' in r.text
    assert 'id="view-corte"' in r.text
    assert "app.js?v=11" in r.text
    for ruta in ("/static/app.js", "/static/styles.css", "/sw.js"):
        assert client.get(ruta).status_code == 200
