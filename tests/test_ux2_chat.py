"""
tests/test_ux2_chat.py — UX Ronda 2: chatbot (OpenCode-CHAT).

Cubre los hallazgos de las personas de UX Ronda 1:
- Toño: estado real de constancia/beca/baja/reingreso/credencial y siguientes pasos.
- Lupita: jerga/faltas ("kiero", "cuanto debo", "q onda", "mñn") y día real del horario.
- Martha/Rectoría: bandeja de pendientes por rol.
- Ramón: cartera global de ventanilla (no el alumno en foco).
- Servicio Social: validadas vs pendientes vs faltantes, tope 40 h/semana y evidencia.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_ux2_chat.db"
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


def _insertar_constancia(mat: str = "UNI-2023-001", estado: str = "PENDIENTE_FIRMA") -> int:
    from database import get_connection

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO constancias_solicitudes (
                matricula, fecha, titulo, costo, estado, folio,
                revisado_por, revisado_nombre, revisado_en, observaciones_control,
                creado_en, actualizado_en
            ) VALUES (?, '01/12/2026', 'CONSTANCIA DE ESTUDIOS DIGITAL', 0.0, ?, 'CONST-UX2-001',
                      'control', 'Control Escolar (Ventanilla)', '2026-12-01 10:00:00',
                      'Expediente verificado.', '2026-12-01 10:00:00', '2026-12-01 10:00:00')
            """,
            (mat, estado),
        )
        return int(cur.lastrowid)


def _insertar_beca(mat: str = "UNI-2023-001", estado: str = "SOLICITADA") -> int:
    from database import get_connection

    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO becas_solicitudes (
                matricula, tipo_beca, porcentaje_solicitado, porcentaje_aprobado,
                motivo, periodo_cuatrimestre, estado, creado_en
            ) VALUES (?, 'SOCIOECONOMICA', 25, 0, 'Apoyo para el periodo', 7, ?, '2026-12-01 10:00:00')
            """,
            (mat, estado),
        )
        return int(cur.lastrowid)


def test_estatus_constancia_pendiente_de_firma(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    _insertar_constancia(estado="PENDIENTE_FIRMA")

    r = despachar_consulta_agente("UNI-2023-001", "¿ya firmaron mi constancia?", es_personal=False)

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_mis_tramites_lectura"
    texto = r["respuesta"].lower()
    assert "estado real de tus trámites" in texto
    assert "pendiente de firma" in texto
    assert "rectoría" in texto
    assert "constancia:" in texto


def test_mis_tramites_resumen_de_todos_los_estados(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    _insertar_constancia()
    _insertar_beca()

    r = despachar_consulta_agente("UNI-2023-001", "mis trámites", es_personal=False)

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_mis_tramites_lectura"
    assert "Constancia:" in r["respuesta"]
    assert "Beca:" in r["respuesta"]
    assert "Baja:" in r["respuesta"]
    assert "Credencial:" in r["respuesta"]
    assert "Inscripción:" in r["respuesta"]


def test_estatus_beca_en_tramite_con_siguiente_paso(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    _insertar_beca(estado="SOLICITADA")

    r = despachar_consulta_agente("UNI-2023-001", "¿en qué va mi beca?", es_personal=False)

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_mis_tramites_lectura"
    assert "Beca:" in r["respuesta"]
    assert "Solicitada" in r["respuesta"]
    assert "dictaminan" in r["respuesta"].lower()


def test_kiero_constancia_explica_flujo_y_pide_confirmacion(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente("UNI-2023-001", "kiero mi constancia", es_personal=False)

    texto = r["respuesta"].lower()
    assert "no se emite al instante" in texto
    assert "control escolar" in texto and "rectoría" in texto
    assert "lista_para_descarga" in texto
    accion = r["accion_pendiente"] or {}
    assert accion.get("tipo") == "solicitar_constancia"
    assert accion.get("requiere_confirmacion") is True


def test_cuanto_debo_sin_acentos_responde_adeudo_real(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente("UNI-2023-001", "cuanto debo", es_personal=False)

    assert r["tools_ejecutadas"][0]["tool"] == "verificar_pagos_sin_comprobante_fisico"
    assert "adeudo neto" in r["respuesta"].lower()
    assert "$" in r["respuesta"]


def test_ya_mande_mis_horas_explica_validadas_pendientes_y_reglas(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente("UNI-2023-001", "ya mande mis horas?", es_personal=False)

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_servicio_social_lectura"
    texto = r["respuesta"].lower()
    assert "horas validadas" in texto
    assert "pendientes de validación" in texto
    assert "faltantes" in texto
    assert "40 horas" in texto and "semana" in texto
    assert "evidencia" in texto


def test_q_onda_con_mi_beca_detecta_jerga(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    _insertar_beca(estado="SOLICITADA")

    r = despachar_consulta_agente("UNI-2023-001", "q onda con mi beca", es_personal=False)

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_mis_tramites_lectura"
    assert "Beca:" in r["respuesta"]
    assert "Solicitada" in r["respuesta"]


def test_estatus_reingreso_desde_baja_temporal(monkeypatch):
    from database import get_connection
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    with get_connection() as conn:
        conn.execute("UPDATE alumnos SET estado_academico = 'BAJA_TEMPORAL' WHERE matricula = 'UNI-2023-001'")

    r = despachar_consulta_agente("UNI-2023-001", "¿en qué va mi reingreso?", es_personal=False)

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_mis_tramites_lectura"
    texto = r["respuesta"]
    assert "Reingreso:" in texto
    assert "baja temporal" in texto.lower()
    assert "Control Escolar" in texto
    assert "adeudo $0.00" in texto


def test_rectoria_bandeja_de_firma(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    _insertar_constancia(estado="PENDIENTE_FIRMA")

    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿qué tengo pendiente de firmar?",
        es_personal=True,
        actor_rol="rectoria",
    )

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_bandeja_pendientes"
    texto = r["respuesta"]
    assert "Rectoría" in texto
    assert "CONSTANCIA_FIRMA" in texto
    assert "Firmar electrónicamente" in texto
    assert "El alumno UNI-2023-001 tiene" not in texto


def test_control_escolar_bandeja_de_pendientes_hoy(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿qué pendientes tengo hoy?",
        es_personal=True,
        actor_rol="control_escolar",
    )

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_bandeja_pendientes"
    texto = r["respuesta"]
    assert "Control Escolar" in texto
    assert "CONSTANCIA_REVISION" in texto or "SERVICIO_SOCIAL" in texto
    assert "El alumno UNI-2023-001 tiene" not in texto


def test_cartera_global_por_carrera_no_usa_alumno_en_foco(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿quién debe en ISC?",
        es_personal=True,
        actor_rol="finanzas",
    )

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_adeudos_por_carrera_plantel"
    assert "Adeudos encontrados" in r["respuesta"]
    assert "Servicio Social" not in r["respuesta"]
    assert "440 de 480" not in r["respuesta"]


def test_horario_manana_usa_fecha_real_del_servidor(monkeypatch):
    import agentes_uni as ag

    _fake_llm(monkeypatch, "Respuesta simulada")
    despachar_consulta_agente = ag.despachar_consulta_agente
    monkeypatch.setattr(ag, "_ahora_local", lambda: datetime(2026, 12, 1, 10, 0, 0))

    r = despachar_consulta_agente("UNI-2023-001", "k m toca mñn", es_personal=False)

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_horario_lectura"
    assert "miércoles 02/12/2026" in r["respuesta"]
    assert "lunes 07/12/2026" not in r["respuesta"]


def test_horario_dia_sin_clases_sugiere_el_siguiente(monkeypatch):
    import agentes_uni as ag

    _fake_llm(monkeypatch, "Respuesta simulada")
    despachar_consulta_agente = ag.despachar_consulta_agente
    monkeypatch.setattr(ag, "_ahora_local", lambda: datetime(2026, 12, 1, 10, 0, 0))

    r = despachar_consulta_agente("UNI-2023-001", "¿qué clases tengo el domingo?", es_personal=False)

    assert r["tools_ejecutadas"][0]["tool"] == "consultar_horario_lectura"
    assert "domingo 06/12/2026 no tienes clases" in r["respuesta"]
    assert "siguiente día con clases" in r["respuesta"]
    assert "lunes 07/12/2026" in r["respuesta"]
