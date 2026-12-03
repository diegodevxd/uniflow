"""
tests/test_r6_chat.py — Ronda 6: chatbot y crew de auditoría (OpenCode-CHAT).

Cubre los hallazgos de chat/crew de los 4 reportes de ronda 5:
horario vs horas de SS, aula/docente/turno, CUBIERTO_POR_BECA fuera de adeudos,
un solo adeudo en crew, matrículas alfanuméricas, columnas CSV reales,
folio de caja/ventanilla, bitácora con valores reales y compuestas beca+constancia.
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
    db_file = tmp_path / "test_r6_chat.db"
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


def _fake_llm_crew(monkeypatch: pytest.MonkeyPatch) -> None:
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
        return {"choices": [{"message": {"content": "Tienes 20 de 480 horas. No tienes cargos pendientes."}}]}

    monkeypatch.setattr(LocalLLM, "chat", fake)


def test_horario_con_horas_aula_y_docente_no_cae_en_servicio_social(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")

    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Cuál es mi horario de clases este cuatrimestre? Dime días, horas y aula.",
        es_personal=False,
    )
    assert r["tools_ejecutadas"][0]["tool"] == "consultar_horario_lectura"
    assert "turno" in r["respuesta"].lower()
    assert "aula" in r["respuesta"].lower()
    assert "—" in r["respuesta"]  # docente por bloque
    assert "Horas pendientes de validación" not in r["respuesta"]

    r2 = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Qué materias llevo este cuatrimestre, en qué aula y con qué docente es cada una?",
        es_personal=False,
    )
    tools2 = [t["tool"] for t in r2["tools_ejecutadas"]]
    assert "consultar_boleta_y_kardex" in tools2
    assert "consultar_horario_lectura" in tools2
    assert "aula" in r2["respuesta"].lower() and "turno" in r2["respuesta"].lower()

    r3 = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Cuántas horas de servicio social llevo?",
        es_personal=False,
    )
    assert r3["tools_ejecutadas"][0]["tool"] == "consultar_servicio_social_lectura"


def test_cubierto_por_beca_no_cuenta_como_adeudo(monkeypatch):
    from database import get_connection
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    with get_connection() as conn:
        row = conn.execute(
            "SELECT * FROM pagos_cuatrimestres WHERE matricula = 'UNI-2023-001' AND estado != 'PAGADO_CONCILIADO'"
        ).fetchone()
        conn.execute(
            "UPDATE pagos_cuatrimestres SET estado = 'CUBIERTO_POR_BECA', beca_descuento_mxn = ?, "
            "recargo_mxn = 0, metodo_pago = 'BECA_100', monto_pagado_mxn = 0 WHERE id = ?",
            (row["monto"], row["id"]),
        )

    r_pagos = despachar_consulta_agente(
        "UNI-2023-001", "¿Cuánto debo ahora y cuál es mi CLABE para pagar?", es_personal=False
    )
    assert "cubiertos por beca" in r_pagos["respuesta"].lower()
    assert "CLABE SPEI:" not in r_pagos["respuesta"]

    r_const = despachar_consulta_agente(
        "UNI-2023-001", "¿Puedo sacar constancia de no adeudo?", es_personal=False
    )
    assert "está disponible" in r_const["respuesta"].lower()

    r_tit = despachar_consulta_agente(
        "UNI-2023-001", "¿Ya me puedo titular y qué me falta?", es_personal=False
    )
    assert "adeudo" not in r_tit["respuesta"].lower()

    r_cart = despachar_consulta_agente(
        "UNI-2023-001", "Dame la cartera total de adeudos por plantel", es_personal=True, actor_rol="finanzas"
    )
    assert "UNI-2023-001" not in r_cart["respuesta"]
    assert "$0.00" not in r_cart["respuesta"]


def test_crew_usa_un_solo_adeudo_neto(monkeypatch):
    from database import get_connection, calcular_adeudo_neto
    from agentes_uni import ejecutar_crew_auditoria_completa

    _fake_llm_crew(monkeypatch)
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO examenes_extraordinarios (matricula, boleta_id, cuatrimestre, clave_materia, materia, "
            "costo, pagado, estado, creado_en) VALUES ('UNI-2023-001', 1, 7, 'ISC-701', 'TECNOLOGÍAS DE INFORMACIÓN II', "
            "450.0, 0, 'SOLICITADO_PENDIENTE_PAGO', '2026-12-01 11:00:00')"
        )
    total = calcular_adeudo_neto("UNI-2023-001")["adeudo_total_neto"]
    assert total >= 3900.0
    res = ejecutar_crew_auditoria_completa("UNI-2023-001")
    etapa_ctrl = next(e for e in res["etapas"] if "Control Escolar" in e["agente"])
    etapa_fin = next(e for e in res["etapas"] if "Finanzas" in e["agente"])
    assert f"{total:,.2f}" in etapa_ctrl["respuesta"]
    assert f"{total:,.2f}" in etapa_fin["respuesta"]
    assert len(res["tools_ejecutadas"]) == 4  # una por etapa, sin duplicados internos


def test_matricula_alfanumerica_explicita(monkeypatch):
    from database import crear_alumno_db
    from agentes_uni import _extraer_matriculas, despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    assert _extraer_matriculas("¿Cuánto debe SE1R5-G2?") == ["SE1R5-G2"]
    assert _extraer_matriculas("materia ISC-101 y LAD-403") == []

    crear_alumno_db("SE1R5-G2", "Alumno G2", "Ingeniería en Sistemas Computacionales", 1, "Plantel Central", nip="1234")
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Cuánto debe SE1R5-G2 y cuántos créditos lleva?",
        es_personal=True,
        actor_rol="control_escolar",
    )
    assert r["matricula"] == "SE1R5-G2"
    assert any(t["tool"] == "verificar_pagos_sin_comprobante_fisico" for t in r["tools_ejecutadas"])

    r_alu = despachar_consulta_agente("UNI-2023-001", "Pásame el adeudo de SE1R5-G2", es_personal=False)
    assert r_alu["tools_ejecutadas"] == []
    assert "privacidad" in r_alu["respuesta"].lower()


def test_csv_columnas_reales_y_bitacora_con_valores(monkeypatch):
    from database import get_connection, registrar_bitacora
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    with get_connection() as conn:
        conn.execute(
            "UPDATE bitacora_agentes SET ip_origen = '10.1.2.3', sesion_id = 'SES-R6-1', "
            "folio_documento = 'CAJA-R6-0001' WHERE id = (SELECT MAX(id) FROM bitacora_agentes)"
        )
    registrar_bitacora(
        "UNI-2023-001", "Finanzas (finanzas)", "procesar_pago_spei_en_linea",
        "Pago de prueba R6", actor_usuario="finanzas", actor_rol="finanzas",
    )
    with get_connection() as conn:
        conn.execute(
            "UPDATE bitacora_agentes SET ip_origen = '10.9.9.9', sesion_id = 'SES-R6-9', "
            "folio_documento = 'CEP-R6-999' WHERE id = (SELECT MAX(id) FROM bitacora_agentes)"
        )

    r_csv = despachar_consulta_agente(
        "UNI-2023-001", "¿Qué columnas trae el CSV de adeudos?", es_personal=True, actor_rol="control_escolar"
    )
    assert "fecha_vencimiento" in r_csv["respuesta"]
    assert "carrera, plantel" in r_csv["respuesta"]

    r_ing = despachar_consulta_agente(
        "UNI-2023-001", "¿Qué columnas trae el CSV de ingresos?", es_personal=True, actor_rol="finanzas"
    )
    assert "folio_caja" in r_ing["respuesta"] and "metodo_pago" in r_ing["respuesta"]

    r_bit = despachar_consulta_agente(
        "UNI-2023-001", "¿Quién autorizó el último pago y desde qué IP y sesión?", es_personal=True, actor_rol="finanzas"
    )
    assert "10.9.9.9" in r_bit["respuesta"]
    assert "SES-R6-9" in r_bit["respuesta"]
    assert "CEP-R6-999" in r_bit["respuesta"]


def test_modo_sin_llm_responde_determinista_y_no_llama_ollama(monkeypatch):
    from mini_crew_local import LocalLLM
    from agentes_uni import despachar_consulta_agente, ejecutar_crew_auditoria_completa

    monkeypatch.setenv("UNIFLOW_LLM_DISABLED", "1")
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("TYPESAFE_API_KEY", "")

    def _no_llamar(*_args, **_kwargs):
        raise AssertionError("No se debe llamar al LLM con UNIFLOW_LLM_DISABLED=1")

    monkeypatch.setattr(LocalLLM, "chat", _no_llamar)

    r = despachar_consulta_agente(
        "UNI-2023-001", "¿Cuántas horas de servicio social llevo?", es_personal=False
    )
    assert r["tools_ejecutadas"][0]["tool"] == "consultar_servicio_social_lectura"
    assert "440" in r["respuesta"] and "480" in r["respuesta"]

    r2 = despachar_consulta_agente(
        "UNI-2023-001", "Necesito orientación general sobre mi expediente", es_personal=False
    )
    assert r2["tools_ejecutadas"] == []
    assert "no está disponible" in r2["respuesta"].lower()

    res = ejecutar_crew_auditoria_completa("UNI-2023-001")
    assert res["solo_lectura"] is True
    assert "440 de 480" in res["resumen_final"]


def test_folio_de_caja_y_compuestas(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r_caja = despachar_consulta_agente(
        "UNI-2023-001", "¿Cómo registro un pago en ventanilla y qué folio de caja se genera? ¿Se usa CEP?",
        es_personal=True, actor_rol="finanzas",
    )
    assert "CAJA-UNI" in r_caja["respuesta"]
    assert "no usa cep" in r_caja["respuesta"].lower()

    r_mix = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Tengo beca y cuánto debo? ¿En qué estado está mi beca y cómo va mi constancia de no adeudo?",
        es_personal=False,
    )
    tools = [t["tool"] for t in r_mix["tools_ejecutadas"]]
    assert "verificar_pagos_sin_comprobante_fisico" in tools
    assert "consultar_becas_lectura" in tools
    assert "consultar_constancias_lectura" in tools

    r_tit = despachar_consulta_agente(
        "UNI-2023-001", "¿Ya me titulé? ¿Cuál es mi folio y cuántos créditos tengo?", es_personal=False
    )
    tools_tit = [t["tool"] for t in r_tit["tools_ejecutadas"]]
    assert "consultar_titulacion_lectura" in tools_tit
    assert "consultar_boleta_y_kardex" in tools_tit
    assert "216/320" in r_tit["respuesta"]
