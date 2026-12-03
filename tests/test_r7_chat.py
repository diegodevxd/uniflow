"""
tests/test_r7_chat.py — Ronda 7: chatbot y crew de auditoría (OpenCode-CHAT).

Cubre los hallazgos de chat/crew de los 4 reportes de ronda 6:
BAJA_DEFINITIVA sin pasarela, materias+modalidad+turno, notificaciones,
matrículas con "CSV", cartera con extraordinarios, typo "salgados",
fuentes de bitácora y marca institucional retirada.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_r7_chat.db"
    comp_dir = tmp_path / "comprobantes"
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(db_file))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(comp_dir))
    monkeypatch.setenv("TYPESAFE_API_KEY", "")
    from database import reset_db

    reset_db()
    yield db_file


def _fake_llm(monkeypatch: pytest.MonkeyPatch, contenido: str = "Respuesta simulada") -> None:
    from mini_crew_local import LocalLLM

    monkeypatch.setattr(
        LocalLLM,
        "chat",
        lambda _self, messages, tools=None: {"choices": [{"message": {"content": contenido}}]},
    )


def test_baja_definitiva_no_ofrece_pasarela(monkeypatch):
    from database import get_connection
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    with get_connection() as conn:
        conn.execute("UPDATE alumnos SET estado_academico = 'BAJA_DEFINITIVA' WHERE matricula = 'UNI-2023-001'")

    r = despachar_consulta_agente(
        "UNI-2023-001", "¿Cuánto debo ahora y cuál es mi CLABE para pagar?", es_personal=False
    )
    assert "BAJA_DEFINITIVA" in r["respuesta"]
    assert "Abrir Pasarela de Pago" not in r["respuesta"]
    assert "no procede" in r["respuesta"].lower()
    assert r["accion_pendiente"] is None

    r2 = despachar_consulta_agente(
        "UNI-2023-001", "Procesa el pago de mi cuatrimestre ahora", es_personal=False
    )
    assert r2["accion_pendiente"] is None


def test_materias_modalidad_y_turno_responde_las_tres(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        "UNI-2023-001", "¿Qué materias llevo en total y cuál es mi modalidad y turno?", es_personal=False
    )
    tools = [t["tool"] for t in r["tools_ejecutadas"]]
    assert "consultar_boleta_y_kardex" in tools
    assert "consultar_horario_lectura" in tools
    assert "materia(s)" in r["respuesta"].lower()
    assert "modalidad" in r["respuesta"].lower()
    assert "turno" in r["respuesta"].lower()


def test_notificaciones_en_pregunta_compuesta(monkeypatch):
    from database import get_connection, crear_notificacion
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    with get_connection() as conn:
        crear_notificacion(conn, "UNI-2023-001", "AVISO", "Pago pendiente", "Tienes un pago pendiente.")

    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Qué documentos me faltan en mi expediente y cuántas notificaciones sin leer tengo?",
        es_personal=False,
    )
    tools = [t["tool"] for t in r["tools_ejecutadas"]]
    assert "consultar_documentos_expediente_lectura" in tools
    assert "consultar_notificaciones_lectura" in tools
    assert "notificación" in r["respuesta"].lower()


def test_matricula_que_contiene_csv_no_activa_reporte(monkeypatch):
    from database import crear_alumno_db
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    crear_alumno_db(
        "SE1R6-CSV", "Alumno CSV", "Ingeniería en Sistemas Computacionales",
        1, "Plantel Central", turno="MATUTINO", nip="1234",
    )
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Cuánto debe SE1R6-CSV con su beca y recargo, y cuántos créditos tiene?",
        es_personal=True,
        actor_rol="control_escolar",
    )
    assert r["matricula"] == "SE1R6-CSV"
    assert "Reportes CSV disponibles" not in r["respuesta"]
    assert "adeudo neto" in r["respuesta"].lower()


def test_cartera_incluye_extraordinarios(monkeypatch):
    from database import get_connection
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO examenes_extraordinarios (matricula, boleta_id, cuatrimestre, clave_materia, materia, "
            "costo, pagado, estado, creado_en) VALUES ('UNI-2023-001', 1, 7, 'ISC-701', "
            "'TECNOLOGÍAS DE INFORMACIÓN II', 450.0, 0, 'SOLICITADO_PENDIENTE_PAGO', '2026-12-01 12:00:00')"
        )
        total_pagos = conn.execute(
            "SELECT COUNT(*) FROM pagos_cuatrimestres WHERE estado NOT IN ('PAGADO_CONCILIADO', 'CUBIERTO_POR_BECA')"
        ).fetchone()[0]
        total_extras = conn.execute(
            "SELECT COUNT(*) FROM examenes_extraordinarios WHERE pagado = 0 AND costo > 0"
        ).fetchone()[0]

    r = despachar_consulta_agente(
        "UNI-2023-001", "¿Cuánto es la cartera total y cuántos adeudos hay?", es_personal=True, actor_rol="finanzas"
    )
    assert f"{total_pagos + total_extras} registro(s)" in r["respuesta"]
    assert "Examen Extraordinario" in r["respuesta"]
    assert "$450.00" in r["respuesta"]


def test_no_aparece_typo_salgados(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Tienes 5 de 6 cuatrimestres salgados y adeudo $3,100.")

    r = despachar_consulta_agente(
        "UNI-2023-001", "¿Cuánto debo ahora y cuál es mi CLABE?", es_personal=False
    )
    assert "salgados" not in r["respuesta"].lower()
    assert "saldados" in r["respuesta"].lower()


def test_bitacora_con_fuentes_y_pagos(monkeypatch):
    from database import get_connection, registrar_bitacora
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    with get_connection() as conn:
        conn.execute("DELETE FROM bitacora_agentes WHERE matricula = 'UNI-2023-001'")
    r_vacio = despachar_consulta_agente(
        "UNI-2023-001", "¿Cuál fue el último pago registrado en mi bitácora y desde qué IP?",
        es_personal=True, actor_rol="finanzas",
    )
    assert "No hay pagos" in r_vacio["respuesta"]
    assert "bitacora_agentes" in r_vacio["fuentes"]

    registrar_bitacora(
        "UNI-2023-001", "Finanzas (finanzas)", "procesar_pago_spei_en_linea",
        "Pago de prueba R7", actor_usuario="finanzas", actor_rol="finanzas",
    )
    with get_connection() as conn:
        conn.execute(
            "UPDATE bitacora_agentes SET ip_origen = '10.7.7.7', sesion_id = 'SES-R7', "
            "folio_documento = 'CEP-R7-0001' WHERE id = (SELECT MAX(id) FROM bitacora_agentes)"
        )
    r = despachar_consulta_agente(
        "UNI-2023-001", "¿Cuál fue la última acción registrada en la bitácora y con qué IP y sesión?",
        es_personal=True, actor_rol="finanzas",
    )
    assert "10.7.7.7" in r["respuesta"] and "SES-R7" in r["respuesta"]
    assert "bitacora_agentes" in r["fuentes"]


def test_marca_institucional_retirada_en_textos_visibles(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    for pregunta in (
        "¿Cuál es mi horario de clases?",
        "¿Cuánto debo ahora?",
        "¿Cómo registro un pago en ventanilla?",
    ):
        r = despachar_consulta_agente("UNI-2023-001", pregunta, es_personal=True, actor_rol="finanzas")
        assert "E" + "PCA" not in r["respuesta"].upper()
