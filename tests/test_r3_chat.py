"""
tests/test_r3_chat.py — Ronda 3: chatbot y crew de auditoría (OpenCode-CHAT).

Cubre los hallazgos de los 4 reportes de ronda 2 sobre agentes_uni.py y
mini_crew_local.py: fuga de instrucciones/meta-texto, adeudo neto (beca y
recargo), respuestas que omiten el dato pedido, modo ventanilla en lenguaje
natural, costos reales de trámites y reutilización de guardias en el crew.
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
    """Aísla cada prueba con su propia base de datos SQLite temporal."""
    db_file = tmp_path / "test_r3_chat.db"
    comp_dir = tmp_path / "comprobantes"
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(db_file))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(comp_dir))
    monkeypatch.setenv("TYPESAFE_API_KEY", "")
    from database import reset_db

    reset_db()
    yield db_file


def _fake_llm(monkeypatch: pytest.MonkeyPatch, contenido: str) -> None:
    from mini_crew_local import LocalLLM

    monkeypatch.setattr(
        LocalLLM,
        "chat",
        lambda _self, messages, tools=None: {"choices": [{"message": {"content": contenido}}]},
    )


def _fake_llm_crew(monkeypatch: pytest.MonkeyPatch, contenido_final: str) -> None:
    """LLM simulado que ejecuta la primera herramienta y luego filtra meta-texto."""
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


LEAK = (
    "Claro, aquí tienes los hechos redactados con el tono que solicitaste: "
    "**Hechos verificados:**\n**Pregunta:** ¿cuánto debo?\n"
    "Tienes 30 horas pendientes de validación y 999 horas acumuladas."
)


def test_sanitizar_elimina_preambulos_meta_y_no_corrompe_materias():
    from agentes_uni import _contiene_meta_texto, _sanitizar_respuesta_chat

    salida = _sanitizar_respuesta_chat(LEAK)
    for marca in ("Claro", "aquí tienes", "Hechos verificados", "Pregunta:", "redactados con el tono"):
        assert marca.lower() not in salida.lower()
    assert "999 horas" in salida  # el saneado no altera cifras, sólo el meta-texto

    for texto in (
        "Te he reescrito los hechos en un tono amable: llevas 440 horas.",
        "Hola, aquí tienes los hechos redactados en español de manera clara: 440 horas.",
        "Aquí tienes los hechos verificados en un tono amable:\n440 horas.",
    ):
        limpio = _sanitizar_respuesta_chat(texto)
        assert not _contiene_meta_texto(limpio), limpio
        assert "440" in limpio

    # N7 estudiante_1: no debe transformar "BASE DE DATOS II" en "tu expediente II".
    assert "BASE DE DATOS II" in _sanitizar_respuesta_chat("ISC-704 BASE DE DATOS II: 9.0")


def test_chat_descarta_fuga_de_prompt_y_usa_plantilla(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, LEAK)
    r = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Cuántas horas de servicio social llevo?",
        es_personal=False,
    )
    assert r["tools_ejecutadas"][0]["tool"] == "consultar_servicio_social_lectura"
    resp = r["respuesta"]
    for marca in ("Claro", "aquí tienes", "Hechos verificados", "Pregunta:", "tono que solicitaste"):
        assert marca.lower() not in resp.lower()
    assert "440" in resp and "480" in resp
    assert "999" not in resp


def test_adeudo_neto_con_beca_y_recargo_y_pregunta_mixta(monkeypatch):
    from database import get_connection
    from agentes_uni import _calcular_adeudo_neto, despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    with get_connection() as conn:
        conn.execute(
            "UPDATE pagos_cuatrimestres SET beca_descuento_mxn = 690.0, recargo_pct = 10.0, "
            "fecha_vencimiento = '2020-01-01' WHERE matricula = 'UNI-2023-001' "
            "AND estado != 'PAGADO_CONCILIADO'"
        )
    # 3,450 base - 690 beca + 345 recargo = 3,105 neto.
    assert _calcular_adeudo_neto("UNI-2023-001") == 3105.0

    # "beca" + "debo" debe priorizar el adeudo e incluir el monto (N6 estudiante_2).
    r = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Cuánto debo ahora, ya con mi beca aplicada?",
        es_personal=False,
    )
    assert r["tools_ejecutadas"][0]["tool"] == "verificar_pagos_sin_comprobante_fisico"
    assert "3,105.00" in r["respuesta"]
    assert "Tus solicitudes de beca" not in r["respuesta"]
    assert "beca -$690.00" in r["respuesta"] and "recargo +$345.00" in r["respuesta"]


def test_becas_incluye_adeudo_neto_y_guia_sin_ids_internos(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Tengo alguna beca aprobada y cómo solicito otra?",
        es_personal=False,
    )
    assert "Solicitar Beca" in r["respuesta"]
    assert "adeudo neto" in r["respuesta"].lower()
    assert "$" in r["respuesta"]
    assert not any(f"#{n}" in r["respuesta"] for n in range(1, 50))


def test_ventanilla_lenguaje_natural_y_roles(monkeypatch):
    from agentes_uni import despachar_consulta_agente, crear_agentes

    _fake_llm(monkeypatch, "Respuesta simulada")

    r_cartera = despachar_consulta_agente(
        "UNI-2023-001",
        "Necesito la cartera total por plantel para la dirección.",
        es_personal=True,
        actor_rol="finanzas",
    )
    assert r_cartera["tools_ejecutadas"][0]["tool"] == "consultar_adeudos_por_carrera_plantel"
    assert "Adeudos encontrados" in r_cartera["respuesta"]
    assert "Resumen por plantel" in r_cartera["respuesta"]

    r_docs = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Qué expedientes están pendientes de revisión documental?",
        es_personal=True,
        actor_rol="control_escolar",
    )
    assert r_docs["tools_ejecutadas"][0]["tool"] == "consultar_documentos_pendientes_revision"

    r_ss = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Qué alumnos no han liberado su servicio social?",
        es_personal=True,
        actor_rol="control_escolar",
    )
    assert r_ss["tools_ejecutadas"][0]["tool"] == "consultar_alumnos_sin_servicio_social"
    assert "Servicio Social no liberado" in r_ss["respuesta"]

    r_docente = despachar_consulta_agente(
        "UNI-2023-001",
        "Dame la cartera total de adeudos por plantel.",
        es_personal=True,
        actor_rol="docente",
    )
    assert r_docente["tools_ejecutadas"] == []
    assert "no tiene permisos" in r_docente["respuesta"].lower()

    # docente no recibe herramientas globales financieras en la ruta general.
    agentes = crear_agentes(matricula_contexto="UNI-2023-001", es_personal=True, actor_rol="docente")
    nombres = {t.name for ag in agentes.values() for t in ag.tools}
    assert "consultar_adeudos_por_carrera_plantel" not in nombres
    assert "consultar_resumen_global_staff" not in nombres


def test_costos_tramites_desde_datos_del_sistema(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Cuánto cuesta un examen extraordinario y la credencial escolar?",
        es_personal=False,
    )
    assert r["tools_ejecutadas"][0]["tool"] == "consultar_costos_tramites"
    assert "450.00" in r["respuesta"]
    assert "sin costo configurado" in r["respuesta"].lower()
    assert "Constancia -> Exámenes Extraordinarios" in r["respuesta"]


def test_crew_reutiliza_guardias_antifuga_y_numericas(monkeypatch):
    from agentes_uni import _contiene_meta_texto, ejecutar_crew_auditoria_completa

    _fake_llm_crew(
        monkeypatch,
        "Claro, aquí tienes los hechos redactados con el tono que solicitaste: **Hechos verificados:**\n"
        "Horas pendientes de validación: 480. Titulación requiere pago de $3,400.",
    )
    res = ejecutar_crew_auditoria_completa("UNI-2023-001")
    assert res["solo_lectura"] is True
    assert not _contiene_meta_texto(res["resumen_final"])
    assert "Claro, aquí tienes" not in res["resumen_final"]
    assert "Hechos verificados" not in res["resumen_final"]
    # Dato real de la herramienta: Diego tiene 440/480 y 0 pendientes de validación.
    etapa_ss = next(e for e in res["etapas"] if "Servicio Social" in e["agente"])
    assert "440" in etapa_ss["respuesta"] and "480" in etapa_ss["respuesta"]
    assert "pendientes de validación por el personal: 0" in etapa_ss["respuesta"].lower()
    # No debe alucinar el cobro de $3,400 en titulación.
    assert "3,400" not in res["resumen_final"]


def test_ventanilla_procedimientos_no_devuelven_datos_de_un_alumno(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    casos = {
        "¿Cómo cierro el acta y qué pasa si un docente captura después del cierre?": "409",
        "¿Puedo emitir una constancia de no adeudo a un alumno con colegiatura pendiente?": "409",
        "¿Qué pasa si doy de baja definitiva a un alumno y luego intenta reinscribirse?": "409",
        "¿Quién autorizó el último cambio manual de un pago y dónde consulto la bitácora?": "bitácora",
    }
    for pregunta, clave in casos.items():
        r = despachar_consulta_agente(
            "UNI-2023-001", pregunta, es_personal=True, actor_rol="control_escolar"
        )
        assert r["tools_ejecutadas"] == []
        assert clave in r["respuesta"].lower()
        assert "CRUZ HERNANDEZ" not in r["respuesta"].upper()


def test_ventanilla_documentos_incluye_detalle(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Qué documentos están pendientes de revisión en ventanilla?",
        es_personal=True,
        actor_rol="control_escolar",
    )
    assert "Detalle:" in r["respuesta"]
    assert "UNI-2023-001" in r["respuesta"] or "UNI-" in r["respuesta"]


def test_consulta_compuesta_adeudo_y_creditos_responde_ambos(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Cuánto debe la matrícula UNI-2023-001 y cuántos créditos lleva?",
        es_personal=True,
        actor_rol="control_escolar",
    )
    herramientas = {t["tool"] for t in r["tools_ejecutadas"]}
    assert {"verificar_pagos_sin_comprobante_fisico", "consultar_boleta_y_kardex"} <= herramientas
    assert "adeudo neto" in r["respuesta"].lower()
    assert "créditos aprobados" in r["respuesta"].lower()
    assert "216/320" in r["respuesta"]


def test_ventanilla_global_no_escribe_bitacora_del_alumno_ni_filtra_pii(monkeypatch):
    from agentes_uni import despachar_consulta_agente
    from database import get_connection

    _fake_llm(monkeypatch, "Respuesta simulada")
    despachar_consulta_agente(
        "UNI-2023-001",
        "Necesito la cartera total por plantel",
        es_personal=True,
        actor_rol="finanzas",
    )
    with get_connection() as conn:
        filas_alumno = conn.execute(
            "SELECT * FROM bitacora_agentes WHERE matricula = 'UNI-2023-001'"
        ).fetchall()
        filas_global = conn.execute(
            "SELECT * FROM bitacora_agentes WHERE matricula = 'GLOBAL'"
        ).fetchall()
    assert not any(f["herramienta_usada"] == "consultar_adeudos_por_carrera_plantel" for f in filas_alumno)
    assert any(f["herramienta_usada"] == "consultar_adeudos_por_carrera_plantel" for f in filas_global)
    detalle = " ".join(f["detalle"] for f in filas_global)
    assert "Sofía" not in detalle and "Ramírez" not in detalle and "UNI-2023-002" not in detalle


def test_adeudo_indica_si_no_hay_recargos(monkeypatch):
    from agentes_uni import despachar_consulta_agente

    _fake_llm(monkeypatch, "Respuesta simulada")
    r = despachar_consulta_agente(
        "UNI-2023-001",
        "¿Cuánto debo y hay recargos?",
        es_personal=False,
    )
    assert "No hay recargos por mora" in r["respuesta"]


def test_crew_y_chat_no_escriben_en_bd(monkeypatch):
    from agentes_uni import despachar_consulta_agente, ejecutar_crew_auditoria_completa
    from database import get_connection

    def snapshot() -> dict[str, list[dict]]:
        tablas = (
            "alumnos",
            "boletas_kardex",
            "pagos_cuatrimestres",
            "servicio_social",
            "servicio_social_reportes",
            "tramites_titulacion",
            "constancias_solicitudes",
            "documentos_emitidos",
        )
        with get_connection() as conn:
            return {
                t: [dict(r) for r in conn.execute(f'SELECT * FROM "{t}"').fetchall()] for t in tablas
            }

    _fake_llm_crew(monkeypatch, "Respuesta simulada sin números")
    antes = snapshot()
    ejecutar_crew_auditoria_completa("UNI-2023-002")
    despachar_consulta_agente("UNI-2023-002", "¿Cuál es mi adeudo y mis pagos?", es_personal=False)
    despachar_consulta_agente(
        "UNI-2023-002", "Dame la cartera total por plantel", es_personal=True, actor_rol="finanzas"
    )
    despues = snapshot()
    assert antes == despues
