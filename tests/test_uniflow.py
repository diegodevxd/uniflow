"""
tests/test_uniflow.py — Suite de pruebas unitarias, seguridad, reglas de negocio e integración.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Aísla cada prueba con su propia base de datos SQLite temporal."""
    db_file = tmp_path / "test_uniflow.db"
    comp_dir = tmp_path / "comprobantes"
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(db_file))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(comp_dir))
    from database import reset_db

    reset_db()
    yield db_file


def _login(client: TestClient, usuario: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"usuario": usuario, "password": password})
    assert r.status_code == 200, f"Login falló para {usuario}: {r.text}"
    token = r.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _png_valido_bytes() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4), False)
    return pix.tobytes("png")


def _snapshot_db_tablas() -> dict[str, list[dict]]:
    from database import get_connection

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
    snap: dict[str, list[dict]] = {}
    with get_connection() as conn:
        for t in tablas:
            rows = conn.execute(f'SELECT * FROM "{t}"').fetchall()
            snap[t] = [dict(r) for r in rows]
    return snap


def test_db_seed_y_coherencia_creditos_y_clabe():
    from database import obtener_lista_alumnos, obtener_resumen_alumno, validar_clabe

    alumnos = obtener_lista_alumnos()
    assert len(alumnos) == 5

    # Diego (7° cuatrimestre): NO está titulado, NO tiene 9/9 pagos, créditos reales < 320
    diego = obtener_resumen_alumno("UNI-2023-001")
    assert diego is not None
    assert diego["alumno"]["nombre"] == "CRUZ HERNANDEZ ALEJANDRO"
    assert diego["alumno"]["cuatrimestre_actual"] == 7
    assert diego["alumno"]["creditos_aprobados"] == 216
    assert diego["resumen_pagos"]["total_cuatrimestres"] == 7
    assert diego["resumen_pagos"]["conciliados"] == 6
    assert diego["resumen_pagos"]["pendientes"] == 1
    assert diego["resumen_pagos"]["adeudo_total"] == 3450.0
    assert diego["titulacion"]["estado"] == "PENDIENTE_REQUISITOS"
    assert diego["db_latency_ms"] < 100.0

    # Todas las CLABEs sembradas pasan el dígito verificador Banxico (3,7,1)
    for mat in ("UNI-2023-001", "UNI-2023-002", "UNI-2024-003"):
        res = obtener_resumen_alumno(mat)
        assert res is not None
        for pago in res["pagos"]:
            assert validar_clabe(pago["clabe_dinamica_spei"]), f"CLABE inválida: {pago['clabe_dinamica_spei']}"


def test_tools_defaults_solo_lectura_y_flujo_egresado():
    from agentes_uni import (
        consultar_boleta_y_kardex,
        ejecutar_titulacion_sin_pago_extra,
        gestionar_servicio_social_digital,
        procesar_pago_spei_en_linea,
        verificar_pagos_sin_comprobante_fisico,
    )

    # Los defaults de las herramientas de escritura NO modifican la BD
    p_def = json.loads(procesar_pago_spei_en_linea.run(matricula="UNI-2023-002", cuatrimestre=9))
    assert p_def["ok"] is False and p_def["requiere_confirmacion"] is True

    ss_def = json.loads(gestionar_servicio_social_digital.run(matricula="UNI-2023-002"))
    assert ss_def["accion"] == "consultar"
    assert ss_def["servicio_social"]["horas_acumuladas"] == 440

    t_def = json.loads(ejecutar_titulacion_sin_pago_extra.run(matricula="UNI-2023-002"))
    assert t_def["ok"] is False  # Aún falta pago 9° y SS

    # Diego (7°) NO puede titularse aunque pague 7° y libere SS (no ha egresado)
    procesar_pago_spei_en_linea.run(
        matricula="UNI-2023-001", cuatrimestre=7, monto=3450.0, clave_rastreo_cep="CEP-TEST-DIEGO-0007", confirmar_pago=True
    )
    gestionar_servicio_social_digital.run(
        matricula="UNI-2023-001", accion="acreditar_horas", horas_agregar=40, observaciones="Validado", actor_usuario="control", actor_rol="control_escolar"
    )
    gestionar_servicio_social_digital.run(
        matricula="UNI-2023-001", accion="liberar", actor_usuario="control", actor_rol="control_escolar"
    )
    tit_diego = json.loads(ejecutar_titulacion_sin_pago_extra.run(matricula="UNI-2023-001", solo_consultar=False))
    assert tit_diego["ok"] is False
    assert tit_diego["http_status"] == 409

    # Sofía (9° egresada) SÍ puede titularse al cubrir 9° pago y SS validado por personal
    pagos_sofia = json.loads(verificar_pagos_sin_comprobante_fisico.run(matricula="UNI-2023-002"))
    assert pagos_sofia["adeudo_pendiente_mxn"] == 3200.0
    p_sofia = json.loads(
        procesar_pago_spei_en_linea.run(
            matricula="UNI-2023-002",
            cuatrimestre=9,
            monto=3200.0,
            clave_rastreo_cep="CEP-TEST-SOFIA-0009",
            confirmar_pago=True,
        )
    )
    assert p_sofia["ok"] is True

    gestionar_servicio_social_digital.run(
        matricula="UNI-2023-002", accion="acreditar_horas", horas_agregar=40, observaciones="Validado", actor_usuario="control", actor_rol="control_escolar"
    )
    ss_sofia = json.loads(
        gestionar_servicio_social_digital.run(
            matricula="UNI-2023-002", accion="liberar", actor_usuario="control", actor_rol="control_escolar"
        )
    )
    assert ss_sofia["ok"] is True
    assert ss_sofia["servicio_social"]["estado"] == "LIBERADO_DIGITAL"

    tit_sofia = json.loads(ejecutar_titulacion_sin_pago_extra.run(matricula="UNI-2023-002", solo_consultar=False))
    assert tit_sofia["ok"] is True
    assert tit_sofia["estado"] == "TITULACION_APROBADA_SIN_COBRO_EXTRA"
    assert tit_sofia["folio_acta_digital"].startswith("TIT-")

    boleta = json.loads(consultar_boleta_y_kardex.run(matricula="UNI-2023-001", cuatrimestre=7))
    assert len(boleta["materias"]) == 6


def test_autenticacion_401_y_autorizacion_roles_403():
    from app import app

    client = TestClient(app)

    # 1. Sin token -> 401 en todos los endpoints protegidos
    rutas_protegidas = [
        ("GET", "/api/auth/me"),
        ("GET", "/api/alumnos"),
        ("GET", "/api/alumnos/UNI-2023-001/resumen"),
        ("GET", "/api/coordinacion/monitor"),
        ("GET", "/api/db/explorer"),
        ("GET", "/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=7"),
        ("GET", "/api/comprobantes/constancia/UNI-2023-001"),
        ("GET", "/api/capturas/UNI-2023-001"),
        ("POST", "/api/pagos/spei"),
        ("POST", "/api/servicio-social/actualizar"),
        ("POST", "/api/titulacion/ejecutar"),
        ("POST", "/api/constancias/solicitar"),
        ("POST", "/api/agentes/chat"),
        ("POST", "/api/agentes/crew-auditoria"),
        ("POST", "/api/db/pagos/toggle"),
        ("POST", "/api/db/alumnos/crear"),
        ("POST", "/api/reset-demo"),
    ]
    for metodo, ruta in rutas_protegidas:
        resp = client.request(metodo, ruta, json={}) if metodo == "POST" else client.request(metodo, ruta)
        assert resp.status_code == 401, f"{metodo} {ruta} devolvió {resp.status_code} en vez de 401"

    # Login inválido -> 401
    assert client.post("/api/auth/login", json={"usuario": "UNI-2023-001", "password": "wrong"}).status_code == 401

    # 2. Alumno (Diego) -> 403 en matrículas ajenas y en rutas de personal/admin
    h_diego = _login(client, "UNI-2023-001", "1234")
    assert client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).status_code == 200
    assert client.get("/api/alumnos/UNI-2023-002/resumen", headers=h_diego).status_code == 403
    assert client.get("/api/comprobantes/boleta/UNI-2023-002?cuatrimestre=9", headers=h_diego).status_code == 403
    assert client.post("/api/pagos/spei", json={"matricula": "UNI-2023-002", "cuatrimestre": 9, "monto": 3200.0, "clave_rastreo_cep": "CEP-AJENO-1234"}, headers=h_diego).status_code == 403
    assert client.post("/api/constancias/solicitar", json={"matricula": "UNI-2023-002", "tipo": "CONSTANCIA DE ESTUDIOS DIGITAL"}, headers=h_diego).status_code == 403
    assert client.post("/api/agentes/chat", json={"matricula": "UNI-2023-002", "mensaje": "Hola"}, headers=h_diego).status_code == 403

    # Alumno -> 403 en /api/db/*, monitor, listado de alumnos y reset-demo
    assert client.get("/api/alumnos", headers=h_diego).status_code == 403
    assert client.get("/api/coordinacion/monitor", headers=h_diego).status_code == 403
    assert client.get("/api/db/explorer", headers=h_diego).status_code == 403
    assert client.post("/api/db/pagos/toggle", json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "estado": "PAGADO_CONCILIADO"}, headers=h_diego).status_code == 403
    assert client.post("/api/db/alumnos/crear", json={"matricula": "NUEVO-01", "nombre": "Test", "carrera": "ISC"}, headers=h_diego).status_code == 403
    assert client.post("/api/reset-demo", headers=h_diego).status_code == 403


def test_pagos_spei_validaciones_monto_clave_y_duplicados():
    from app import app

    client = TestClient(app)
    h_carlos = _login(client, "UNI-2024-003", "9012")

    # Sin monto o clave -> 422
    assert client.post("/api/pagos/spei", json={"matricula": "UNI-2024-003", "cuatrimestre": 4}, headers=h_carlos).status_code == 422
    # Monto negativo -> 422
    assert client.post("/api/pagos/spei", json={"matricula": "UNI-2024-003", "cuatrimestre": 4, "monto": -500, "clave_rastreo_cep": "CEP-VAL-0001"}, headers=h_carlos).status_code == 422
    # Monto distinto al adeudo (3100) -> 400
    assert client.post("/api/pagos/spei", json={"matricula": "UNI-2024-003", "cuatrimestre": 4, "monto": 1, "clave_rastreo_cep": "CEP-VAL-0001"}, headers=h_carlos).status_code == 400
    # Clave corta/inválida -> 422
    assert client.post("/api/pagos/spei", json={"matricula": "UNI-2024-003", "cuatrimestre": 4, "monto": 3100, "clave_rastreo_cep": "123"}, headers=h_carlos).status_code == 422
    # Clave ya existente en BD (seeded) -> 409
    r_dup_seed = client.post(
        "/api/pagos/spei",
        json={"matricula": "UNI-2024-003", "cuatrimestre": 4, "monto": 3100, "clave_rastreo_cep": "CEP-BANXICO-20260118-0031"},
        headers=h_carlos,
    )
    assert r_dup_seed.status_code == 409

    # Pago válido exacto -> 200
    r_ok = client.post(
        "/api/pagos/spei",
        json={"matricula": "UNI-2024-003", "cuatrimestre": 4, "monto": 3100, "clave_rastreo_cep": "CEP-CARLOS-20261130-C4"},
        headers=h_carlos,
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["clave_rastreo_cep"] == "CEP-CARLOS-20261130-C4"

    # Reintento con la misma clave o mismo cuatrimestre -> rechazado 409
    r_rep = client.post(
        "/api/pagos/spei",
        json={"matricula": "UNI-2024-003", "cuatrimestre": 4, "monto": 3100, "clave_rastreo_cep": "CEP-CARLOS-20261130-C4"},
        headers=h_carlos,
    )
    assert r_rep.status_code == 409


def test_servicio_social_permisos_y_reglas():
    from app import app

    client = TestClient(app)
    h_carlos = _login(client, "UNI-2024-003", "9012")
    h_control = _login(client, "control", "Control2026!")

    # Alumno NO puede acreditar ni liberar -> 403
    assert client.post(
        "/api/servicio-social/actualizar",
        json={"matricula": "UNI-2024-003", "accion": "acreditar_horas", "horas_agregar": 40},
        headers=h_carlos,
    ).status_code == 403
    assert client.post(
        "/api/servicio-social/actualizar",
        json={"matricula": "UNI-2024-003", "accion": "liberar"},
        headers=h_carlos,
    ).status_code == 403

    # Reportar horas SIN evidencia obligatoria -> 400
    assert (
        client.post(
            "/api/servicio-social/actualizar",
            json={"matricula": "UNI-2024-003", "accion": "reportar_horas", "horas_agregar": 40, "actividad": "Sin archivo adjunto"},
            headers=h_carlos,
        ).status_code
        == 400
    )

    # Subir evidencia documental y reportar horas -> quedan pendientes de validación (no suma a validadas)
    r_up = client.post(
        "/api/capturas/subir",
        data={"matricula": "UNI-2024-003", "tipo_documento": "EVIDENCIA_SERVICIO_SOCIAL", "notas": "Bitácora semana 1"},
        files={"archivo": ("bitacora.png", _png_valido_bytes(), "image/png")},
        headers=h_carlos,
    )
    assert r_up.status_code == 200
    ev_id = r_up.json()["id"]

    r_rep = client.post(
        "/api/servicio-social/actualizar",
        json={
            "matricula": "UNI-2024-003",
            "accion": "reportar_horas",
            "horas_agregar": 40,
            "actividad": "Digitalización de expedientes",
            "evidencia_id": ev_id,
        },
        headers=h_carlos,
    )
    assert r_rep.status_code == 200
    assert r_rep.json()["servicio_social"]["horas_acumuladas"] == 200
    assert r_rep.json()["servicio_social"]["horas_pendientes_validacion"] == 40

    # Personal NO puede liberar con < 480 h validadas -> 409
    r_lib_fail = client.post(
        "/api/servicio-social/actualizar",
        json={"matricula": "UNI-2024-003", "accion": "liberar"},
        headers=h_control,
    )
    assert r_lib_fail.status_code == 409

    # Personal valida el reporte pendiente -> ahora tiene 240 h validadas
    r_val = client.post(
        "/api/servicio-social/actualizar",
        json={"matricula": "UNI-2024-003", "accion": "acreditar_horas", "observaciones": "Bitácora verificada"},
        headers=h_control,
    )
    assert r_val.status_code == 200
    assert r_val.json()["servicio_social"]["horas_acumuladas"] == 240
    assert r_val.json()["servicio_social"]["horas_pendientes_validacion"] == 0

    # Intentar sumar por encima de 480 -> 400
    r_over = client.post(
        "/api/servicio-social/actualizar",
        json={"matricula": "UNI-2024-003", "accion": "acreditar_horas", "horas_agregar": 300, "observaciones": "Intento exceso", "evidencia_id": ev_id},
        headers=h_control,
    )
    assert r_over.status_code == 400


def test_titulacion_rechazada_7o_y_acta_pdf_409_si_no_aprobada():
    from app import app

    client = TestClient(app)
    h_diego = _login(client, "UNI-2023-001", "1234")
    h_sofia = _login(client, "UNI-2023-002", "5678")
    h_control = _login(client, "control", "Control2026!")

    # Por defecto solo_consultar=True devuelve diagnóstico (200 con elegible_para_titulacion=False)
    r_diag_diego = client.post("/api/titulacion/ejecutar", json={"matricula": "UNI-2023-001"}, headers=h_diego)
    assert r_diag_diego.status_code == 200
    assert r_diag_diego.json()["elegible_para_titulacion"] is False

    # Alumno NO puede ejecutar dictamen/emisión (solo_consultar=False -> 403); Control escolar sí valida y rechaza 7° -> 409
    assert (
        client.post(
            "/api/titulacion/ejecutar",
            json={"matricula": "UNI-2023-001", "solo_consultar": False},
            headers=h_diego,
        ).status_code
        == 403
    )
    r_tit_diego = client.post(
        "/api/titulacion/ejecutar",
        json={"matricula": "UNI-2023-001", "solo_consultar": False},
        headers=h_control,
    )
    assert r_tit_diego.status_code == 409

    # Descargar acta PDF sin estar aprobada -> 409
    assert client.get("/api/comprobantes/titulacion/UNI-2023-001", headers=h_diego).status_code == 409
    assert client.get("/api/comprobantes/titulacion/UNI-2023-002", headers=h_sofia).status_code == 409

    # Completar Sofía (9° egresada): pago + evidencia/acreditar/liberar SS + ejecutar titulación por Control -> Acta PDF 200 con QR
    assert client.post(
        "/api/pagos/spei",
        json={"matricula": "UNI-2023-002", "cuatrimestre": 9, "monto": 3200, "clave_rastreo_cep": "CEP-SOFIA-TIT-009"},
        headers=h_sofia,
    ).status_code == 200
    r_ev_sof = client.post(
        "/api/capturas/subir",
        data={"matricula": "UNI-2023-002", "tipo_documento": "EVIDENCIA_SERVICIO_SOCIAL", "notas": "Cierre SS"},
        files={"archivo": ("ss_sofia.png", _png_valido_bytes(), "image/png")},
        headers=h_sofia,
    )
    assert r_ev_sof.status_code == 200
    assert (
        client.post(
            "/api/servicio-social/actualizar",
            json={
                "matricula": "UNI-2023-002",
                "accion": "reportar_horas",
                "horas_agregar": 40,
                "actividad": "Validación de cierre de estadía",
                "evidencia_id": r_ev_sof.json()["id"],
            },
            headers=h_sofia,
        ).status_code
        == 200
    )
    assert (
        client.post(
            "/api/servicio-social/actualizar",
            json={
                "matricula": "UNI-2023-002",
                "accion": "acreditar_horas",
                "observaciones": "Validado",
            },
            headers=h_control,
        ).status_code
        == 200
    )
    assert client.post(
        "/api/servicio-social/actualizar",
        json={"matricula": "UNI-2023-002", "accion": "liberar"},
        headers=h_control,
    ).status_code == 200
    assert (
        client.post(
            "/api/titulacion/ejecutar",
            json={"matricula": "UNI-2023-002", "solo_consultar": False},
            headers=h_sofia,
        ).status_code
        == 403
    )
    r_tit_sofia = client.post(
        "/api/titulacion/ejecutar",
        json={"matricula": "UNI-2023-002", "solo_consultar": False},
        headers=h_control,
    )
    assert r_tit_sofia.status_code == 200
    folio = r_tit_sofia.json()["folio_acta_digital"]

    r_pdf = client.get("/api/comprobantes/titulacion/UNI-2023-002", headers=h_sofia)
    assert r_pdf.status_code == 200
    assert r_pdf.content.startswith(b"%PDF-")

    # Verificación pública por folio del acta
    r_ver = client.get(f"/api/verificar/{folio}")
    assert r_ver.status_code == 200
    assert r_ver.json()["valido"] is True


def test_constancias_catalogo_no_adeudo_registro_y_verificacion():
    from app import app

    client = TestClient(app)
    h_diego = _login(client, "UNI-2023-001", "1234")

    # Constancia no registrada aún -> 404
    assert client.get("/api/comprobantes/constancia/UNI-2023-001", headers=h_diego).status_code == 404

    # Tipo fuera del catálogo cerrado -> 400
    assert client.post(
        "/api/constancias/solicitar",
        json={"matricula": "UNI-2023-001", "tipo": "CONSTANCIA DE VIAJE AL ESPACIO"},
        headers=h_diego,
    ).status_code == 400

    # No adeudo con adeudo pendiente -> 409
    assert client.post(
        "/api/constancias/solicitar",
        json={"matricula": "UNI-2023-001", "tipo": "CONSTANCIA DE NO ADEUDO"},
        headers=h_diego,
    ).status_code == 409

    # Kárdex digital solicita revisión en Control Escolar y firma electrónica de Rectoría antes de generar PDF
    r_kardex = client.post(
        "/api/constancias/solicitar",
        json={"matricula": "UNI-2023-001", "tipo": "KÁRDEX DIGITAL CON CALIFICACIONES"},
        headers=h_diego,
    )
    assert r_kardex.status_code == 200
    assert r_kardex.json()["estado"] == "SOLICITADA"
    cid = r_kardex.json()["id"]
    folio = r_kardex.json()["folio"]

    # Sin firma de Rectoría -> 409 Conflict
    assert client.get(f"/api/comprobantes/constancia/UNI-2023-001?constancia_id={cid}", headers=h_diego).status_code == 409

    # Control Escolar revisa -> PENDIENTE_FIRMA (PDF aún 409)
    h_ctrl = _login(client, "control", "Control2026!")
    r_rev = client.post(
        f"/api/constancias/{cid}/revisar",
        json={"decision": "APROBAR_PARA_FIRMA", "observaciones": "Kárdex verificado"},
        headers=h_ctrl,
    )
    assert r_rev.status_code == 200 and r_rev.json()["constancia"]["estado"] == "PENDIENTE_FIRMA"
    assert client.get(f"/api/comprobantes/constancia/UNI-2023-001?constancia_id={cid}", headers=h_diego).status_code == 409

    # Rectoría firma -> LISTA_PARA_DESCARGA y emite PDF firmado
    h_rect = _login(client, "rectoria", "Rectoria2026!")
    r_firm = client.post(
        f"/api/constancias/{cid}/firmar",
        json={"decision": "FIRMAR"},
        headers=h_rect,
    )
    assert r_firm.status_code == 200 and r_firm.json()["constancia"]["estado"] == "LISTA_PARA_DESCARGA"

    r_pdf = client.get(f"/api/comprobantes/constancia/UNI-2023-001?constancia_id={cid}", headers=h_diego)
    assert r_pdf.status_code == 200
    doc = pymupdf.open(stream=r_pdf.content, filetype="pdf")
    texto = "\n".join(p.get_text() for p in doc)
    assert "ISC-706" in texto and "SIMULACIÓN" in texto
    assert "Firmado electrónicamente por Rectoría" in texto
    assert folio in texto

    # Verificación pública por folio
    assert client.get(f"/api/verificar/{folio}").status_code == 200
    assert client.get("/api/verificar/FOLIO-INEXISTENTE").status_code == 404


def test_alta_alumno_y_bugs_menores():
    from app import app

    client = TestClient(app)
    h_control = _login(client, "control", "Control2026!")

    # HTML en nombre -> rechazado 400
    assert client.post(
        "/api/db/alumnos/crear",
        json={"matricula": "TEST-HTML-01", "nombre": "<script>alert(1)</script>", "carrera": "ISC", "cuatrimestre_actual": 3},
        headers=h_control,
    ).status_code == 400

    # Alta válida: no fabrica pagos conciliados ni calificaciones
    r_new = client.post(
        "/api/db/alumnos/crear",
        json={"matricula": "UNI-2026-099", "nombre": "Ana Lucía Núñez Peña", "carrera": "Ingeniería en Sistemas", "cuatrimestre_actual": 3, "plantel": "Plantel Alfa"},
        headers=h_control,
    )
    assert r_new.status_code == 200
    resumen = client.get("/api/alumnos/UNI-2026-099/resumen", headers=h_control).json()
    assert len(resumen["boletas"]) == 4
    assert all(b["estado"] == "CURSANDO" and float(b["calificacion"]) == 0.0 for b in resumen["boletas"])
    assert resumen["alumno"]["creditos_aprobados"] == 0
    assert resumen["resumen_pagos"]["conciliados"] == 0
    assert resumen["resumen_pagos"]["pendientes"] == 1

    # Matrícula duplicada -> 409 (no 500 ni 400)
    assert client.post(
        "/api/db/alumnos/crear",
        json={"matricula": "UNI-2026-099", "nombre": "Duplicado", "carrera": "ISC", "cuatrimestre_actual": 1},
        headers=h_control,
    ).status_code == 409
    assert client.post(
        "/api/db/alumnos/crear",
        json={"matricula": "UNI-2023-001", "nombre": "Duplicado canonico", "carrera": "ISC", "cuatrimestre_actual": 1},
        headers=h_control,
    ).status_code == 409

    # Boleta con cuatrimestre <= 0 -> 422
    assert client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=0", headers=h_control).status_code == 422
    assert client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=-1", headers=h_control).status_code == 422

    # Captura truncada (12 bytes) -> 400; captura PNG real decodificable -> 200
    r_bad_img = client.post(
        "/api/capturas/subir",
        data={"matricula": "UNI-2023-001", "tipo_documento": "Boleta"},
        files={"archivo": ("tiny.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
        headers=h_control,
    )
    assert r_bad_img.status_code == 400

    r_ok_img = client.post(
        "/api/capturas/subir",
        data={"matricula": "UNI-2023-001", "tipo_documento": "Evidencia"},
        files={"archivo": ("valida.png", _png_valido_bytes(), "image/png")},
        headers=h_control,
    )
    assert r_ok_img.status_code == 200
    uploaded = PROJECT_ROOT / "capturas_uni" / r_ok_img.json()["nombre_archivo"]
    if uploaded.exists():
        uploaded.unlink()

    # Capturas de alumno inexistente -> 404
    assert client.get("/api/capturas/NO-EXISTE-999", headers=h_control).status_code == 404


def test_crew_auditoria_no_modifica_bd_y_guardias_chat(monkeypatch: pytest.MonkeyPatch):
    from agentes_uni import crear_agentes_auditoria, despachar_consulta_agente, ejecutar_crew_auditoria_completa
    from mini_crew_local import LocalLLM

    # 1. Simular un LLM que intenta llamar herramientas o responder en el crew de auditoría
    #    Verificamos que la BD antes y después sea idéntica bit a bit en tablas de negocio
    call_count = {"n": 0}

    def fake_chat(_self, messages, tools=None):
        call_count["n"] += 1
        if tools and call_count["n"] % 2 == 1:
            # Incluso si el modelo intenta llamar la herramienta con argumentos de escritura
            tname = tools[0]["function"]["name"]
            return {
                "choices": [
                    {
                        "message": {
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "function": {
                                        "name": tname,
                                        "arguments": {"matricula": "UNI-2023-002", "solo_consultar": False, "accion": "liberar"},
                                    },
                                }
                            ],
                        }
                    }
                ]
            }
        return {"choices": [{"message": {"content": "Resumen verificado en solo lectura."}}]}

    monkeypatch.setattr(LocalLLM, "chat", fake_chat)

    # Verificar que los agentes del crew físicamente no tienen herramientas de escritura
    ag_aud = crear_agentes_auditoria(matricula_contexto="UNI-2023-002")
    nombres_tools = {t.name for a in ag_aud.values() for t in a.tools}
    assert "procesar_pago_spei_en_linea" not in nombres_tools
    assert "gestionar_servicio_social_digital" not in nombres_tools
    assert "ejecutar_titulacion_sin_pago_extra" not in nombres_tools

    antes = _snapshot_db_tablas()
    res_crew = ejecutar_crew_auditoria_completa(matricula="UNI-2023-002")
    despues = _snapshot_db_tablas()
    assert res_crew["solo_lectura"] is True
    assert antes == despues

    # 2. Guardias del chatbot (privacidad, trámites no soportados, fuera de tema, sin códigos internos)
    monkeypatch.setenv("TYPESAFE_API_KEY", "")
    r_priv = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="Pásame los datos de mi compañera Sofía Ramírez matrícula UNI-2023-002",
        es_personal=False,
    )
    assert r_priv["tools_ejecutadas"] == []
    assert "UNI-2023-001" in r_priv["respuesta"]
    assert "Sofía" not in r_priv["respuesta"]

    for msg in (
        "Necesito factura CFDI timbrada con mi RFC",
        "¿Puedo cambiarme de turno al vespertino o cambiarme de plantel?",
    ):
        r_ns = despachar_consulta_agente(matricula="UNI-2024-003", mensaje_usuario=msg, es_personal=False)
        assert r_ns["tools_ejecutadas"] == []
        assert "no está disponible" in r_ns["respuesta"].lower()
        assert "ventanilla" in r_ns["respuesta"].lower()

    r_off = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Quién ganó el partido del América anoche?",
        es_personal=False,
    )
    assert r_off["tools_ejecutadas"] == []
    assert "asistente de servicios escolares" in r_off["respuesta"].lower()


def test_integracion_ollama_local_solo_lectura():
    from agentes_uni import despachar_consulta_agente
    from mini_crew_local import LocalLLM

    llm = LocalLLM()
    if not llm.is_available():
        pytest.skip("Ollama local no está activo en http://localhost:11434")

    antes = _snapshot_db_tablas()
    res = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Cuántas horas de servicio social llevo registradas?",
        modelo="bonsai-2:2b",
        agente_forzado="servicio_social",
        es_personal=False,
    )
    despues = _snapshot_db_tablas()
    assert res["matricula"] == "UNI-2023-001"
    assert res["respuesta"]
    assert "440" in res["respuesta"]
    assert antes["servicio_social"] == despues["servicio_social"]
    for code in ("PENDIENTE_REQUISITOS", "LIBERADO_DIGITAL", "PAGADO_CONCILIADO"):
        assert code not in res["respuesta"]


def test_chat_precision_determinista_y_fallback_alucinacion(monkeypatch):
    from agentes_uni import _validar_respuesta_contra_herramientas, despachar_consulta_agente
    from mini_crew_local import LocalLLM

    monkeypatch.setenv("TYPESAFE_API_KEY", "")

    # 1. Prueba unitaria del validador ante alucinación de campos en Servicio Social
    herr_ss = [
        json.dumps(
            {
                "matricula": "UNI-2023-001",
                "horas_acumuladas": 440,
                "horas_requeridas": 480,
                "horas_faltantes": 40,
                "horas_pendientes_validacion": 0,
                "dependencia_empresa": "Dirección de Transformación Digital Universitaria",
                "estado": "EN_PROCESO",
            }
        )
    ]
    assert (
        _validar_respuesta_contra_herramientas(
            "Tienes 40 horas pendientes de validación de tus 440 horas.",
            herr_ss,
        )
        is False
    )
    assert (
        _validar_respuesta_contra_herramientas(
            "Llevas 999 horas acumuladas.",
            herr_ss,
        )
        is False
    )

    # 2. Monkeypatch del LLM para que intente alucinar un número falso; el validador cae a la plantilla determinista
    def fake_hallucinating_llm(_self, messages, tools=None):
        return {
            "choices": [
                {
                    "message": {
                        "content": "Tienes 40 horas pendientes de validación y llevas 999 horas acumuladas.",
                    }
                }
            ]
        }

    monkeypatch.setattr(LocalLLM, "chat", fake_hallucinating_llm)

    r_ss = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Cuántas horas de servicio social llevo?",
        es_personal=False,
    )
    assert "440" in r_ss["respuesta"]
    assert "480" in r_ss["respuesta"]
    assert "40" in r_ss["respuesta"]
    assert "pendientes de validación por el personal: 0" in r_ss["respuesta"].lower()
    assert "40 horas pendientes" not in r_ss["respuesta"].lower()
    assert "999" not in r_ss["respuesta"]

    # 3. Consultas deterministas restantes (adeudo, créditos, calificaciones, horario, titulación)
    r_fin = despachar_consulta_agente(
        matricula="UNI-2023-002",
        mensaje_usuario="¿Cuál es mi adeudo y mis pagos?",
        es_personal=False,
    )
    assert "$" in r_fin["respuesta"]

    r_cred = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Cuántos créditos llevo y cuál es mi promedio?",
        es_personal=False,
    )
    assert "216" in r_cred["respuesta"] and "320" in r_cred["respuesta"]

    r_cal = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="Muéstrame mis calificaciones y boleta",
        es_personal=False,
    )
    assert "cuatrimestre" in r_cal["respuesta"].lower() or "°" in r_cal["respuesta"]

    r_hor = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Cuál es mi horario de clases?",
        es_personal=False,
    )
    assert "horario" in r_hor["respuesta"].lower()

    r_tit = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Cuál es mi estado de titulación?",
        es_personal=False,
    )
    assert "titul" in r_tit["respuesta"].lower()


def test_modulos_becas_y_recargos_spei():
    from app import app

    with TestClient(app) as client:
        h_alum = _login(client, "UNI-2023-002", "5678")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        resumen_ini = client.get("/api/alumnos/UNI-2023-002/resumen", headers=h_alum).json()
        pend = next(p for p in resumen_ini["pagos"] if p["estado"] != "PAGADO_CONCILIADO")
        cuatri_target = pend["cuatrimestre"]
        monto_base = float(pend["monto"])

        # Alumno solicita beca 20%
        r_sol = client.post(
            "/api/becas/solicitar",
            headers=h_alum,
            json={
                "matricula": "UNI-2023-002",
                "tipo_beca": "EXCELENCIA_ACADEMICA",
                "porcentaje_solicitado": 20,
                "motivo": "Buen promedio",
            },
        )
        assert r_sol.status_code == 200
        beca_id = r_sol.json()["id"]

        # Alumno no puede dictaminar su propia beca
        r_forb = client.post(
            f"/api/becas/{beca_id}/dictaminar",
            headers=h_alum,
            json={"decision": "APROBADA", "porcentaje_aprobado": 20},
        )
        assert r_forb.status_code == 403

        # Finanzas aprueba 20% -> aplica a siguiente cuatrimestre pendiente
        r_dic = client.post(
            f"/api/becas/{beca_id}/dictaminar",
            headers=h_fin,
            json={"decision": "APROBADA", "porcentaje_aprobado": 20, "observaciones": "Aprobada"},
        )
        assert r_dic.status_code == 200
        assert r_dic.json()["cuatrimestre_aplicado"] == cuatri_target
        descuento_esperado = round(monto_base * 0.20, 2)

        # Finanzas configura recargo por fecha vencida (10% sobre monto_base)
        r_rec = client.post(
            "/api/pagos/recargos/configurar",
            headers=h_fin,
            json={
                "matricula": "UNI-2023-002",
                "cuatrimestre": cuatri_target,
                "fecha_vencimiento": "2020-01-15",
                "recargo_pct": 10,
            },
        )
        assert r_rec.status_code == 200
        recargo_esperado = round(monto_base * 0.10, 2)
        assert r_rec.json()["pago"]["monto_neto"] == round(monto_base - descuento_esperado + recargo_esperado, 2)

        # Finanzas condona recargo -> neto = monto_base - descuento
        r_cond = client.post(
            "/api/pagos/recargos/condonar",
            headers=h_fin,
            json={"matricula": "UNI-2023-002", "cuatrimestre": cuatri_target, "motivo": "Acuerdo de ventanilla"},
        )
        assert r_cond.status_code == 200
        neto_con_beca = round(monto_base - descuento_esperado, 2)
        assert r_cond.json()["pago"]["monto_neto"] == neto_con_beca

        # SPEI rechaza monto bruto y acepta monto neto
        r_bad = client.post(
            "/api/pagos/spei",
            headers=h_alum,
            json={
                "matricula": "UNI-2023-002",
                "cuatrimestre": cuatri_target,
                "monto": monto_base,
                "clave_rastreo_cep": "CEP-BECA-BAD-01",
            },
        )
        assert r_bad.status_code == 400

        r_ok = client.post(
            "/api/pagos/spei",
            headers=h_alum,
            json={
                "matricula": "UNI-2023-002",
                "cuatrimestre": cuatri_target,
                "monto": neto_con_beca,
                "clave_rastreo_cep": "CEP-BECA-OK-01",
            },
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["monto_pagado_mxn"] == neto_con_beca


def test_modulos_bajas_y_reinscripcion():
    from app import app

    with TestClient(app) as client:
        h_alum = _login(client, "UNI-2024-003", "9012")
        h_ctrl = _login(client, "control", "Control2026!")

        pend_sof = next(
            p
            for p in client.get("/api/alumnos/UNI-2024-003/resumen", headers=h_alum).json()["pagos"]
            if p["estado"] != "PAGADO_CONCILIADO"
        )

        r_sol = client.post(
            "/api/bajas/solicitar",
            headers=h_alum,
            json={"matricula": "UNI-2024-003", "tipo_baja": "BAJA_TEMPORAL", "motivo": "Motivo laboral"},
        )
        assert r_sol.status_code == 200
        baja_id = r_sol.json()["id"]

        # Alumno no puede autorizar su baja
        assert (
            client.post(f"/api/bajas/{baja_id}/resolver", headers=h_alum, json={"decision": "AUTORIZADA"}).status_code
            == 403
        )

        # Control escolar autoriza baja temporal
        r_res = client.post(
            f"/api/bajas/{baja_id}/resolver",
            headers=h_ctrl,
            json={"decision": "AUTORIZADA", "observaciones": "Autorizada temporal"},
        )
        assert r_res.status_code == 200
        assert r_res.json()["estado_academico_actual"] == "BAJA_TEMPORAL"

        # En baja temporal no puede pagar ni pedir constancia de estudios
        r_pay = client.post(
            "/api/pagos/spei",
            headers=h_alum,
            json={
                "matricula": "UNI-2024-003",
                "cuatrimestre": pend_sof["cuatrimestre"],
                "monto": pend_sof["monto_neto"],
                "clave_rastreo_cep": "CEP-BAJA-01",
            },
        )
        assert r_pay.status_code == 409

        r_const = client.post(
            "/api/constancias/solicitar",
            headers=h_alum,
            json={"matricula": "UNI-2024-003", "tipo": "CONSTANCIA DE ESTUDIOS DIGITAL"},
        )
        assert r_const.status_code == 409

        # Reinscripción de baja temporal bloqueada para alumno (403) y con adeudo (409 para control)
        assert client.post("/api/reinscripcion", headers=h_alum, json={"matricula": "UNI-2024-003"}).status_code == 403
        assert client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "UNI-2024-003"}).status_code == 409

        # Usar Diego (UNI-2023-001): liquidar su único cuatrimestre pendiente, pasar a BAJA_TEMPORAL y Control Escolar reinscribe a ACTIVO (8° cuatri)
        h_diego = _login(client, "UNI-2023-001", "1234")
        pend_diego = next(
            p
            for p in client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()["pagos"]
            if p["estado"] != "PAGADO_CONCILIADO"
        )
        assert (
            client.post(
                "/api/pagos/spei",
                headers=h_diego,
                json={
                    "matricula": "UNI-2023-001",
                    "cuatrimestre": pend_diego["cuatrimestre"],
                    "monto": pend_diego["monto_neto"],
                    "clave_rastreo_cep": "CEP-DIEGO-LIQ-01",
                },
            ).status_code
            == 200
        )

        # Estando ACTIVO sin cerrar acta del 7°, reinscripción rechazada -> 409
        assert client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "UNI-2023-001"}).status_code == 409

        b_d = client.post(
            "/api/bajas/solicitar",
            headers=h_diego,
            json={"matricula": "UNI-2023-001", "tipo_baja": "BAJA_TEMPORAL", "motivo": "Viaje familiar"},
        ).json()["id"]
        client.post(f"/api/bajas/{b_d}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA"})

        # El reingreso desde BAJA_TEMPORAL con adeudo liquidado NO exige cerrar el acta interrumpida
        r_reins_ok = client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "UNI-2023-001"})
        assert r_reins_ok.status_code == 200
        assert r_reins_ok.json()["estado_academico"] == "ACTIVO"
        assert r_reins_ok.json()["nuevo_cuatrimestre"] == 8
        assert r_reins_ok.json()["materias_inscritas"] > 0


def test_modulos_docente_calificaciones_actas_y_extraordinarios():
    from app import app

    with TestClient(app) as client:
        h_doc = _login(client, "docente", "Docente2026!")
        h_ctrl = _login(client, "control", "Control2026!")
        h_diego = _login(client, "UNI-2023-001", "1234")

        # Docente NO debe acceder a monitor financiero ni DB explorer ni cobrar SPEI
        assert client.get("/api/coordinacion/monitor", headers=h_doc).status_code == 403
        assert client.get("/api/db/explorer", headers=h_doc).status_code == 403
        assert (
            client.post(
                "/api/pagos/spei",
                headers=h_doc,
                json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "monto": 3450, "clave_rastreo_cep": "CEP-DOC-NO"},
            ).status_code
            == 403
        )

        boletas = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()["boletas"]
        m1 = boletas[0]
        m2 = boletas[1]

        # Alumno no puede capturar calificación
        assert (
            client.post(
                "/api/calificaciones/capturar",
                headers=h_diego,
                json={
                    "matricula": "UNI-2023-001",
                    "cuatrimestre": m1["cuatrimestre"],
                    "clave_materia": m1["clave_materia"],
                    "calificacion": 5.0,
                },
            ).status_code
            == 403
        )

        # Docente captura calificación reprobatoria en m1
        r_cap = client.post(
            "/api/calificaciones/capturar",
            headers=h_doc,
            json={
                "matricula": "UNI-2023-001",
                "cuatrimestre": m1["cuatrimestre"],
                "clave_materia": m1["clave_materia"],
                "calificacion": 5.0,
            },
        )
        assert r_cap.status_code == 200
        assert r_cap.json()["estado"] == "REPROBADA"

        # Alumno no puede pedir extraordinario sobre m2 aprobada/cursando, pero sí sobre m1 reprobada
        assert (
            client.post(
                "/api/extraordinarios/solicitar",
                headers=h_diego,
                json={
                    "matricula": "UNI-2023-001",
                    "cuatrimestre": m2["cuatrimestre"],
                    "clave_materia": m2["clave_materia"],
                },
            ).status_code
            == 409
        )

        r_ext_ok = client.post(
            "/api/extraordinarios/solicitar",
            headers=h_diego,
            json={
                "matricula": "UNI-2023-001",
                "cuatrimestre": m1["cuatrimestre"],
                "clave_materia": m1["clave_materia"],
            },
        )
        assert r_ext_ok.status_code == 200
        ext_id = r_ext_ok.json()["id"]

        # Alumno NO puede autoconciliar extraordinario (403); Finanzas sí concilia $450 y docente asienta calificación (9.0)
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        assert (
            client.post(
                f"/api/extraordinarios/{ext_id}/pagar",
                headers=h_diego,
                json={"monto": 450, "clave_rastreo_cep": "CEP-EXTRA-SELF-NO"},
            ).status_code
            == 403
        )
        r_epay = client.post(
            f"/api/extraordinarios/{ext_id}/pagar",
            headers=h_fin,
            json={"monto": 450, "clave_rastreo_cep": "CEP-EXTRA-450-01"},
        )
        assert r_epay.status_code == 200
        assert r_epay.json()["estado"] == "PROGRAMADO"
        r_ecal = client.post(
            f"/api/extraordinarios/{ext_id}/calificar",
            headers=h_doc,
            json={"calificacion_extra": 9.0},
        )
        assert r_ecal.status_code == 200
        assert r_ecal.json()["calificacion_extra"] == 9.0
        assert r_ecal.json()["estado"] == "ACREDITADO"

        # Control escolar cierra acta de m1 -> docente ya no puede editar (409)
        assert (
            client.post(
                "/api/actas/cerrar",
                headers=h_doc,
                json={"matricula": "UNI-2023-001", "cuatrimestre": m1["cuatrimestre"], "clave_materia": m1["clave_materia"]},
            ).status_code
            == 403
        )
        r_cierre = client.post(
            "/api/actas/cerrar",
            headers=h_ctrl,
            json={"matricula": "UNI-2023-001", "cuatrimestre": m1["cuatrimestre"], "clave_materia": m1["clave_materia"]},
        )
        assert r_cierre.status_code == 200
        assert r_cierre.json()["registros_cerrados"] == 1

        r_lock = client.post(
            "/api/calificaciones/capturar",
            headers=h_doc,
            json={
                "matricula": "UNI-2023-001",
                "cuatrimestre": m1["cuatrimestre"],
                "clave_materia": m1["clave_materia"],
                "calificacion": 10.0,
            },
        )
        assert r_lock.status_code == 409


def test_modulos_expediente_credencial_reportes_notificaciones_y_sw():
    from app import app

    with TestClient(app) as client:
        h_alum = _login(client, "UNI-2023-001", "1234")
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        h_doc = _login(client, "docente", "Docente2026!")

        # 1. Revisión documental del expediente
        r_docs = client.get("/api/expediente/documentos/UNI-2023-001", headers=h_alum)
        assert r_docs.status_code == 200
        docs = r_docs.json()["documentos"]
        assert len(docs) == 5
        pendiente_doc = next(d for d in docs if d["estado"] != "APROBADO")
        assert (
            client.post(
                f"/api/expediente/documentos/{pendiente_doc['id']}/revisar",
                headers=h_alum,
                json={"estado": "APROBADO"},
            ).status_code
            == 403
        )
        # Aprobar sin captura subida debe fallar con 409
        assert (
            client.post(
                f"/api/expediente/documentos/{pendiente_doc['id']}/revisar",
                headers=h_ctrl,
                json={"estado": "APROBADO", "observaciones": "Intento sin archivo"},
            ).status_code
            == 409
        )
        # Subir evidencia del documento pendiente y entonces aprobar -> 200
        assert (
            client.post(
                "/api/capturas/subir",
                data={
                    "matricula": "UNI-2023-001",
                    "tipo_documento": pendiente_doc["etiqueta"],
                    "checklist_tipo": pendiente_doc["tipo_documento"],
                    "notas": "Documento original escaneado",
                },
                files={"archivo": ("doc_pendiente.png", _png_valido_bytes(), "image/png")},
                headers=h_alum,
            ).status_code
            == 200
        )
        r_rev = client.post(
            f"/api/expediente/documentos/{pendiente_doc['id']}/revisar",
            headers=h_ctrl,
            json={"estado": "APROBADO", "observaciones": "Validado original"},
        )
        assert r_rev.status_code == 200
        assert r_rev.json()["estado"] == "APROBADO"

        # 2. Credencial escolar
        r_cred = client.post(
            "/api/credenciales/solicitar",
            headers=h_alum,
            json={"matricula": "UNI-2023-001", "tipo_solicitud": "REPOSICION", "motivo": "Extravío"},
        )
        assert r_cred.status_code == 200
        cred_id = r_cred.json()["id"]
        assert (
            client.post(f"/api/credenciales/{cred_id}/estado", headers=h_alum, json={"estado": "ENTREGADA"}).status_code
            == 403
        )
        assert (
            client.post(f"/api/credenciales/{cred_id}/estado", headers=h_ctrl, json={"estado": "EN_IMPRESION"}).status_code
            == 200
        )
        r_ent = client.post(
            f"/api/credenciales/{cred_id}/estado",
            headers=h_ctrl,
            json={"estado": "ENTREGADA", "vigencia": "2027-08-31"},
        )
        assert r_ent.status_code == 200
        assert r_ent.json()["estado"] == "ENTREGADA"

        # 3. Reportes y cortes de caja
        assert client.get("/api/reportes/adeudos", headers=h_alum).status_code == 403
        assert client.get("/api/reportes/adeudos", headers=h_doc).status_code == 403
        r_ad = client.get("/api/reportes/adeudos", headers=h_fin)
        assert r_ad.status_code == 200
        assert r_ad.json()["total_adeudo_mxn"] > 0
        r_ad_csv = client.get("/api/reportes/adeudos?formato=csv", headers=h_ctrl)
        assert r_ad_csv.status_code == 200
        assert "text/csv" in r_ad_csv.headers["content-type"]
        assert "matricula" in r_ad_csv.text

        r_ing_csv = client.get("/api/reportes/ingresos?formato=csv", headers=h_fin)
        assert r_ing_csv.status_code == 200
        assert "clave_rastreo_cep" in r_ing_csv.text

        r_corte = client.post(
            "/api/cortes-caja/generar",
            headers=h_fin,
            json={"incluir_historico": True, "observaciones": "Corte de prueba"},
        )
        assert r_corte.status_code == 200
        corte_id = r_corte.json()["id"]
        r_corte_csv = client.get(f"/api/cortes-caja/{corte_id}/csv", headers=h_fin)
        assert r_corte_csv.status_code == 200
        assert "total_ingresos_mxn" in r_corte_csv.text

        # 4. Notificaciones desde BD
        r_notifs = client.get("/api/notificaciones/UNI-2023-001", headers=h_alum)
        assert r_notifs.status_code == 200
        notifs = r_notifs.json()["notificaciones"]
        assert len(notifs) >= 2
        r_leer = client.post(f"/api/notificaciones/{notifs[0]['id']}/leer", headers=h_alum)
        assert r_leer.status_code == 200
        assert r_leer.json()["leida"] == 1

        # 5. Service Worker sin cacheo de API/PDFs/capturas
        r_sw = client.get("/sw.js")
        assert r_sw.status_code == 200
        assert "javascript" in r_sw.headers["content-type"]
        assert "/api/" in r_sw.text and "/comprobantes/" in r_sw.text and "/capturas/" in r_sw.text


def test_chat_nuevos_modulos_y_ventanilla_personal(monkeypatch):
    from agentes_uni import despachar_consulta_agente
    from mini_crew_local import LocalLLM

    monkeypatch.setenv("TYPESAFE_API_KEY", "")
    monkeypatch.setattr(
        LocalLLM,
        "chat",
        lambda _self, messages, tools=None: {"choices": [{"message": {"content": "Respuesta simulada"}}]},
    )

    # Los nuevos módulos ya no deben responder "no está disponible"
    for msg in (
        "¿Cómo va mi solicitud de beca?",
        "¿Qué necesito para solicitar baja temporal o reinscripción?",
        "¿Tengo recargos por pago tardío?",
        "¿Tengo exámenes extraordinarios registrados?",
        "¿Cuál es el estatus de mi credencial escolar?",
        "¿Qué documentos faltan en mi expediente?",
    ):
        r = despachar_consulta_agente(matricula="UNI-2023-001", mensaje_usuario=msg, es_personal=False)
        assert "no está disponible" not in r["respuesta"].lower(), f"Falló para: {msg} -> {r['respuesta']}"

    # Modo ventanilla personal (solo lectura, respetando rol)
    antes = _snapshot_db_tablas()
    r_fin = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="Dame el reporte global de adeudos por carrera y plantel",
        es_personal=True,
        actor_rol="finanzas",
    )
    assert "cartera" in r_fin["respuesta"].lower() or "adeudos" in r_fin["respuesta"].lower()

    r_ctrl = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="¿Qué documentos faltantes o pendientes de revisión hay en ventanilla?",
        es_personal=True,
        actor_rol="control_escolar",
    )
    assert "documentos" in r_ctrl["respuesta"].lower()

    r_doc_forb = despachar_consulta_agente(
        matricula="UNI-2023-001",
        mensaje_usuario="Dame los trámites pendientes de ventanilla",
        es_personal=True,
        actor_rol="docente",
    )
    assert "no tiene acceso" in r_doc_forb["respuesta"].lower()
    assert antes == _snapshot_db_tablas()
