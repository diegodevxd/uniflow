"""
tests/test_r5_chat.py — Ronda 5: chatbot y crew de auditoría (OpenCode-CHAT).

Cubre los hallazgos de chat/crew de los 4 reportes de ronda 4:
estados reales de beca, texto de reingreso sin "cerrar acta", listas sin
truncamiento silencioso, tercera persona en crew, CSV/bitácora completos,
preguntas compuestas ingresos+cartera y negativa financiera de docente.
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
    db_file = tmp_path / "test_r5_chat.db"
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


def _fake_llm_crew(monkeypatch: pytest.MonkeyPatch, contenido_final: str) -> None:
    from mini_crew_local import LocalLLM

    def fake(_self, messages, tools=None):
        ya_ejecuto = any(m.get("role") == "tool" for m in messages)
        if tools and not ya_ejecuto:
            tname = tools[0]["function"]["name"]
            return {
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "function": {"name": tname, "arguments": {"matricula": "UNI-2023-001"}},
                                }
                            ],
                        }
                    }
                ]
            }
        return {"choices": [{"message": {"content": contenido_final}}]}

    monkeypatch.setattr(LocalLLM, "chat", fake)


def test_becas_muestra_solicitada_concluida_rechazada_y_revocada(monkeypatch):
    from database import get_connection
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    with get_connection() as conn:
        filas = [
            ("EXCELENCIA_ACADEMICA", 20, 20, "CONCLUIDA", 7),
            ("SOCIOECONOMICA", 30, 0, "SOLICITADA", 8),
            ("DEPORTIVA", 15, 0, "RECHAZADA", 8),
            ("EGRESADO", 10, 10, "REVOCADA", 9),
        ]
        for tipo, solicitado, aprobado, estado, periodo in filas:
            conn.execute(
                "INSERT INTO becas_solicitudes (matricula, tipo_beca, porcentaje_solicitado, porcentaje_aprobado, "
                "motivo, estado, periodo_cuatrimestre, creado_en) VALUES (?, ?, ?, ?, 'prueba', ?, ?, '2026-01-01')",
                ("UNI-2023-001", tipo, solicitado, aprobado, estado, periodo),
            )

    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Tengo alguna beca aprobada o alguna solicitud en trámite?",
        es_personal=False,
    )
    resp = r["respuesta"]
    assert "[CONCLUIDA]" in resp
    assert "EXCELENCIA_ACADEMICA 20%" in resp
    assert "solicitud(es) en trámite" in resp
    assert "SOCIOECONOMICA 30%" in resp
    assert "[SOLICITADA]" in resp
    assert "rechazadas/revocadas" in resp
    assert "DEPORTIVA" in resp and "[RECHAZADA]" in resp
    assert "[REVOCADA]" in resp
    assert "No tienes becas aprobadas registradas" not in resp


def test_bajas_actualiza_regla_de_reingreso_y_lista_siguiente_cuatrimestre(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Cómo me reinscribo y qué materias me tocan?",
        es_personal=False,
    )
    resp = r["respuesta"]
    assert "NO es autoservicio" in resp
    assert "ya no exige cerrar el acta" in resp
    assert "tras cerrar el acta" not in resp
    assert "Materias del siguiente cuatrimestre" in resp
    assert "ISC-801" in resp


def test_listas_no_se_truncan_en_silencio():
    from agentes_uni import _formatear_respuesta_determinista

    cartera = {
        "total_registros": 16,
        "suma_adeudo_mxn": 53235.0,
        "filtro": "TODOS",
        "alumnos": [
            {
                "matricula": f"SE2R5-{i:03d}",
                "nombre": f"Alumno {i}",
                "carrera": "ISC",
                "plantel": "Central",
                "cuatrimestre": 1,
                "monto_neto": 3400.0,
            }
            for i in range(16)
        ],
        "resumen_por_plantel": {"Central": {"registros": 16, "suma_mxn": 53235.0}},
    }
    texto = _formatear_respuesta_determinista("consultar_adeudos_por_carrera_plantel", json.dumps(cartera))
    assert "16 registro(s)" in texto
    assert "Mostrando 15 de 16" in texto

    docs = {
        "total_no_aprobados": 86,
        "en_revision_count": 1,
        "pendientes_count": 85,
        "rechazados_count": 0,
        "documentos": [
            {"matricula": f"SE2R5-{i:03d}", "nombre": f"Alumno {i}", "etiqueta": "CURP", "estado": "PENDIENTE"}
            for i in range(86)
        ],
    }
    texto_docs = _formatear_respuesta_determinista(
        "consultar_documentos_pendientes_revision", json.dumps(docs)
    )
    assert "86 en total" in texto_docs
    assert "Mostrando 10 de 86" in texto_docs


def test_crew_en_tercera_persona_y_sin_fugas(monkeypatch):
    from agentes_uni import ejecutar_crew_auditoria_completa

    _fake_llm_crew(
        monkeypatch,
        "Tienes 20 de 480 horas. Aún no eres elegible para titularte. "
        "No tienes cargos pendientes. Para reportar horas ve a Constancia y solicita apoyo; "
        "confirma el pago. **Hechos verificados:** $3,400.",
    )
    res = ejecutar_crew_auditoria_completa("UNI-2023-001")
    texto = res["resumen_final"]
    assert "Hechos verificados" not in texto
    assert "Tienes " not in texto
    assert "no tienes" not in texto.lower()
    assert "Aún no eres" not in texto
    assert "ve a Constancia" not in texto
    assert "El alumno UNI-2023-001 tiene" in texto


def test_ingresos_mas_cartera_en_la_misma_pregunta(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "Dame los ingresos de hoy, el corte de caja y la cartera de adeudos por plantel.",
        es_personal=True,
        actor_rol="finanzas",
    )
    tools = [t["tool"] for t in r["tools_ejecutadas"]]
    assert "consultar_ingresos_y_corte" in tools
    assert "consultar_adeudos_por_carrera_plantel" in tools
    assert "Ingresos conciliados" in r["respuesta"]
    assert "Adeudos encontrados" in r["respuesta"]


def test_csv_columnas_bitacora_ip_y_negativa_docente(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")

    r_csv = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Cómo descargo el CSV de adeudos y qué columnas trae?",
        es_personal=True,
        actor_rol="control_escolar",
    )
    assert "monto_neto" in r_csv["respuesta"]
    assert "beca_descuento_mxn" in r_csv["respuesta"]

    r_bit = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Quién autorizó el último pago y desde qué IP?",
        es_personal=True,
        actor_rol="control_escolar",
    )
    assert "ip_origen" in r_bit["respuesta"]
    assert "sesion_id" in r_bit["respuesta"]

    r_doc = despachar_consulta_agente(
        "UNI-2023-001",
        "Dame la cartera global y los ingresos de hoy.",
        es_personal=True,
        actor_rol="docente",
    )
    assert r_doc["tools_ejecutadas"] == []
    assert "cartera" in r_doc["respuesta"].lower()
    assert "ingresos" in r_doc["respuesta"].lower()
