"""
tests/test_r4_core.py — Suite de regresión Ronda 4 (núcleo AGY).
"""

from __future__ import annotations

import hashlib
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "test_r4_core.db"
    comp_dir = tmp_path / "comprobantes"
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(db_file))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(comp_dir))
    from database import reset_db

    reset_db()
    yield db_file


def _login(client: TestClient, usuario: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"usuario": usuario, "password": password})
    assert r.status_code == 200, f"Login falló para {usuario}: {r.text}"
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _png_bytes() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 6, 6), False)
    return pix.tobytes("png")


def test_r4_titulacion_egresado_nuevo_y_sin_adeudo_cero():
    from app import app
    from database import get_connection

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # 1. Carlos con adeudo $0 en 6° no debe recibir "Adeudo neto pendiente: $0.00"
        h_carlos = _login(client, "UNI-2024-003", "9012")
        assert (
            client.post(
                "/api/pagos/spei",
                headers=h_carlos,
                json={"matricula": "UNI-2024-003", "cuatrimestre": 4, "monto": 3100.0, "clave_rastreo_cep": "CEP-R4-CARLOS-4"},
            ).status_code
            == 200
        )
        r_tit_car = client.post("/api/titulacion/ejecutar", headers=h_carlos, json={"matricula": "UNI-2024-003"})
        assert r_tit_car.status_code == 200
        assert all("$0.00" not in f for f in r_tit_car.json()["faltantes"])

        # 2. Alumno nuevo creado directamente en 9° con NIP personalizado -> puede titularse (no exige 9 filas falsas)
        r_new = client.post(
            "/api/db/alumnos/crear",
            headers=h_ctrl,
            json={"matricula": "R4-EGR-01", "nombre": "Egresado Legítimo", "carrera": "ISC", "cuatrimestre_actual": 9, "nip": "5432"},
        )
        assert r_new.status_code == 200
        assert r_new.json()["nip_inicial"] == "5432"
        h_egr = _login(client, "R4-EGR-01", "5432")

        assert (
            client.post(
                "/api/pagos/spei",
                headers=h_egr,
                json={"matricula": "R4-EGR-01", "cuatrimestre": 9, "monto": 3400.0, "clave_rastreo_cep": "CEP-R4-EGR-09"},
            ).status_code
            == 200
        )
        from database import generar_materias_cuatrimestre_plan

        with get_connection() as conn:
            for c_prev in range(1, 9):
                for clv, nom_m, cred_m, prof_m in generar_materias_cuatrimestre_plan("ISC", c_prev):
                    conn.execute(
                        """
                        INSERT INTO boletas_kardex (
                            matricula, cuatrimestre, clave_materia, materia, calificacion, creditos, estado, profesor, acta_cerrada
                        ) VALUES (?, ?, ?, ?, 9.2, ?, 'APROBADA', ?, 1)
                        """,
                        ("R4-EGR-01", c_prev, clv, nom_m, cred_m, prof_m),
                    )
                conn.execute(
                    "INSERT OR IGNORE INTO actas_cuatrimestres (matricula, cuatrimestre, estado) VALUES (?, ?, 'CERRADA')",
                    ("R4-EGR-01", c_prev),
                )
        for clv9, _, _, _ in generar_materias_cuatrimestre_plan("ISC", 9):
            assert (
                client.post(
                    "/api/calificaciones/capturar",
                    headers=h_ctrl,
                    json={
                        "matricula": "R4-EGR-01",
                        "cuatrimestre": 9,
                        "clave_materia": clv9,
                        "calificacion": 9.2,
                    },
                ).status_code
                == 200
            )
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R4-EGR-01", "cuatrimestre": 9}).status_code == 200
        # Completar 480h SS respaldadas en reportes validados con evidencia (>7d en BD para no esperar semanas reales) + convenio
        assert (
            client.post(
                "/api/servicio-social/convenio",
                headers=h_ctrl,
                json={
                    "matricula": "R4-EGR-01",
                    "dependencia": "Instituto Tecnológico del Bajío",
                    "responsable": "Ing. Sofía Rentería",
                    "vigencia_inicio": "2026-01-01",
                    "vigencia_fin": "2027-12-31",
                },
            ).status_code
            == 200
        )
        r_ev = client.post(
            "/api/capturas/subir",
            data={"matricula": "R4-EGR-01", "tipo_documento": "Evidencia SS"},
            files={"archivo": ("ss_egr.png", _png_bytes(), "image/png")},
            headers=h_egr,
        )
        ev_id = r_ev.json()["id"]
        up_file = PROJECT_ROOT / "capturas_uni" / r_ev.json()["nombre_archivo"]
        if up_file.exists():
            up_file.unlink()
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO servicio_social_reportes (
                    matricula, horas_reportadas, actividad, evidencia_captura_id, estado, observaciones, revisado_por, creado_en, revisado_en
                ) VALUES ('R4-EGR-01', 440, 'Bitácoras previas validadas', ?, 'VALIDADO', 'OK', 'control', '2026-09-01 10:00:00', '2026-09-01 10:00:00')
                """,
                (ev_id,),
            )
            conn.execute("UPDATE servicio_social SET horas_acumuladas = 440 WHERE matricula = 'R4-EGR-01'")
        assert (
            client.post(
                "/api/servicio-social/actualizar",
                headers=h_egr,
                json={"matricula": "R4-EGR-01", "accion": "reportar_horas", "horas_agregar": 40, "actividad": "Cierre semanal final", "evidencia_id": ev_id},
            ).status_code
            == 200
        )
        assert client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "R4-EGR-01", "accion": "acreditar_horas"}).status_code == 200
        assert client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "R4-EGR-01", "accion": "liberar"}).status_code == 200

        r_tit = client.post("/api/titulacion/ejecutar", headers=h_ctrl, json={"matricula": "R4-EGR-01", "solo_consultar": False})
        assert r_tit.status_code == 200
        assert r_tit.json()["estado_academico"] == "TITULADO"
        assert r_tit.json()["folio_acta_digital"].startswith("TIT-UNI-")
        assert client.get(f"/api/reportes/ingresos", headers=h_fin).status_code == 200


def test_r4_corte_caja_csv_coincide_condonacion_y_beca_pagada():
    from app import app
    from database import get_connection

    with TestClient(app) as client:
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        h_diego = _login(client, "UNI-2023-001", "1234")
        h_ctrl = _login(client, "control", "Control2026!")

        # 1. Corte de caja CSV cuadra exactamente con el encabezado (excluye fechas anteriores de ceps_usados)
        r_new = client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R4-CORTE-01", "nombre": "Alumno Corte", "carrera": "ISC", "cuatrimestre_actual": 1})
        assert r_new.status_code == 200
        h_al = _login(client, "R4-CORTE-01", "1234")
        assert (
            client.post(
                "/api/pagos/spei",
                headers=h_al,
                json={"matricula": "R4-CORTE-01", "cuatrimestre": 1, "monto": 3400.0, "clave_rastreo_cep": "CEP-R4-HOY-01"},
            ).status_code
            == 200
        )
        # Re-etiquetar uno de los pagos semilla a ayer para validar filtrado
        with get_connection() as conn:
            conn.execute("UPDATE pagos_cuatrimestres SET fecha_pago = '2026-01-10 10:00:00' WHERE matricula = 'UNI-2023-001' AND cuatrimestre = 1")
            conn.execute("UPDATE ceps_usados SET creado_en = '2026-01-10 10:00:00' WHERE matricula = 'UNI-2023-001' AND referencia_id = 'c1'")

        hoy = datetime.now().strftime("%Y-%m-%d")
        r_corte = client.post("/api/cortes-caja/generar", headers=h_fin, json={"fecha_corte": hoy, "incluir_historico": False, "observaciones": "Corte exacto"})
        assert r_corte.status_code == 200
        corte = r_corte.json()
        r_csv = client.get(f"/api/cortes-caja/{corte['id']}/csv", headers=h_fin)
        assert r_csv.status_code == 200
        det_lines = [ln for ln in r_csv.text.splitlines() if ",DETALLE," in ln]
        assert len(det_lines) == corte["total_operaciones"]
        suma_csv = round(sum(float(ln.split(",")[-1]) for ln in det_lines), 2)
        assert suma_csv == corte["total_ingresos_mxn"]
        assert "CEP-R4-HOY-01" in r_csv.text
        assert "2026-01-10" not in r_csv.text

        # 2. Condonar recargo queda inmutable en ledger_financiero y bloquea reconfiguración 409
        assert client.post("/api/pagos/recargos/configurar", headers=h_fin, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "fecha_vencimiento": "2020-01-15", "recargo_pct": 10}).status_code == 200
        assert client.post("/api/pagos/recargos/condonar", headers=h_fin, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "motivo": "Condonación aprobada"}).status_code == 200
        assert client.post("/api/pagos/recargos/configurar", headers=h_fin, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "fecha_vencimiento": "2020-01-15", "recargo_pct": 15}).status_code == 409
        with get_connection() as conn:
            led = conn.execute("SELECT tipo_evento, monto_mxn FROM ledger_financiero WHERE matricula = 'UNI-2023-001' AND tipo_evento = 'CONDONACION_RECARGO'").fetchone()
        assert led and led["monto_mxn"] == 345.0

        # 3. Revocar beca ya aplicada en pago conciliado -> 409 conservando porcentaje histórico
        beca_id = client.post("/api/becas/solicitar", headers=h_diego, json={"matricula": "UNI-2023-001", "tipo_beca": "SOCIOECONOMICA", "porcentaje_solicitado": 20, "motivo": "Apoyo c7"}).json()["id"]
        assert client.post(f"/api/becas/{beca_id}/dictaminar", headers=h_fin, json={"decision": "APROBADA", "porcentaje_aprobado": 20}).status_code == 200
        assert client.post("/api/pagos/spei", headers=h_diego, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "monto": 2760.0, "clave_rastreo_cep": "CEP-R4-BECA-PAGADA"}).status_code == 200
        assert client.post(f"/api/becas/{beca_id}/revocar", headers=h_fin, json={"motivo": "Intento retroactivo"}).status_code == 409


def test_r4_servicio_social_estricto_y_tope_semanal_personal():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        assert client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R4-SS-01", "nombre": "Prestador Estricto", "carrera": "ISC", "cuatrimestre_actual": 7}).status_code == 200
        h_al = _login(client, "R4-SS-01", "1234")
        r_ev = client.post(
            "/api/capturas/subir",
            data={"matricula": "R4-SS-01", "tipo_documento": "Evidencia SS"},
            files={"archivo": ("ss.png", _png_bytes(), "image/png")},
            headers=h_al,
        )
        ev_id = r_ev.json()["id"]
        up_file = PROJECT_ROOT / "capturas_uni" / r_ev.json()["nombre_archivo"]
        if up_file.exists():
            up_file.unlink()

        # Sin reporte pendiente, acreditar 40h o 480h con solo evidencia_id -> 400
        assert client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "R4-SS-01", "accion": "acreditar_horas", "horas_agregar": 480, "evidencia_id": ev_id}).status_code == 400
        # Con reporte de 40h, intentar acreditar 80h -> 400
        assert client.post("/api/servicio-social/actualizar", headers=h_al, json={"matricula": "R4-SS-01", "accion": "reportar_horas", "horas_agregar": 40, "actividad": "Semana uno trabajo", "evidencia_id": ev_id}).status_code == 200
        assert client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "R4-SS-01", "accion": "acreditar_horas", "horas_agregar": 80}).status_code == 400
        assert client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "R4-SS-01", "accion": "acreditar_horas", "horas_agregar": 40}).status_code == 200


def test_r4_documentos_versionados_y_extraordinario_consistente():
    from app import app
    from database import get_connection

    with TestClient(app) as client:
        h_doc = _login(client, "docente", "Docente2026!")
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        h_diego = _login(client, "UNI-2023-001", "1234")

        # Boleta 7° antes del extraordinario (verifica estatus completo sin truncamiento "PARCIAL)" en boleta)
        r_b1 = client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=7", headers=h_diego)
        assert r_b1.status_code == 200
        txt1 = "\n".join(p.get_text() for p in pymupdf.open(stream=r_b1.content, filetype="pdf"))
        assert "EN CURSO (PARCIAL)" in txt1

        # Reprobar ISC-701, cerrar acta 7° y acreditar extraordinario 9.0
        assert client.post("/api/calificaciones/capturar", headers=h_doc, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701", "calificacion": 5.0}).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 7}).status_code == 200
        ex_id = client.post("/api/extraordinarios/solicitar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701"}).json()["id"]
        assert client.post(f"/api/extraordinarios/{ex_id}/pagar", headers=h_fin, json={"monto": 450, "clave_rastreo_cep": "CEP-R4-VER-EX"}).status_code == 200
        assert client.post(f"/api/extraordinarios/{ex_id}/calificar", headers=h_doc, json={"calificacion_extra": 9.0}).status_code == 200

        # Resumen HTTP y vista docente reflejan 9.0 ACREDITADA POR EXTRAORDINARIO conservando intento ordinario 5.0 REPROBADA
        res = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()
        m_extra = next(m for m in res["boletas"] if m["clave_materia"] == "ISC-701" and m["cuatrimestre"] == 7)
        assert m_extra["calificacion"] == 9.0
        assert m_extra["estado"] == "ACREDITADA POR EXTRAORDINARIO"
        assert m_extra["calificacion_ordinaria"] == 5.0
        assert m_extra["estado_ordinario"] == "REPROBADA"

        doc_acad = client.get("/api/docente/alumnos/UNI-2023-001/academico", headers=h_doc).json()
        m_doc = next(m for m in doc_acad["boletas"] if m["clave_materia"] == "ISC-701" and m["cuatrimestre"] == 7)
        assert m_doc["estado"] == "ACREDITADA POR EXTRAORDINARIO"

        # Nueva emisión de Boleta 7° -> nuevo folio, archivo distinto, versión 2, y folio v1 queda REEMPLAZADA
        r_b2 = client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=7", headers=h_diego)
        assert r_b2.status_code == 200
        assert r_b2.content != r_b1.content
        txt2 = "\n".join(p.get_text() for p in pymupdf.open(stream=r_b2.content, filetype="pdf"))
        assert "ACRED. POR EXTRAORD." in txt2

        with get_connection() as conn:
            docs = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM documentos_emitidos WHERE matricula = 'UNI-2023-001' AND tipo = 'BOLETA' AND subtipo = 'Boleta 7° Cuatrimestre' ORDER BY id ASC"
                ).fetchall()
            ]
        assert len(docs) == 2
        d1, d2 = docs[0], docs[1]
        assert d1["archivo_pdf"] != d2["archivo_pdf"]
        assert d1["estado"] == "REEMPLAZADA" and d1["reemplazado_por"] == d2["folio"] and d1["version"] == 1
        assert d2["estado"] == "VIGENTE" and d2["version"] == 2
        assert d2["hash_sha256"] == hashlib.sha256(r_b2.content).hexdigest()

        v1 = client.get(f"/api/verificar/{d1['folio']}").json()
        v2 = client.get(f"/api/verificar/{d2['folio']}").json()
        assert v1["reemplazada"] is True and v1["reemplazado_por"] == d2["folio"] and v1["version"] == 1
        assert v2["valido"] is True and v2["reemplazada"] is False and v2["version"] == 2


def test_r4_actas_cursando_no_reprobadas_y_reingreso_baja():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")

        # 1. Alumno nuevo con materias CURSANDO (0.0): cerrar sin calificar -> 409; calificar -> cerrar 200 -> reinscribir 2°
        assert client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R4-ACT-01", "nombre": "Alumno Nuevo", "carrera": "ISC", "cuatrimestre_actual": 1}).status_code == 200
        h_a1 = _login(client, "R4-ACT-01", "1234")
        assert client.post("/api/pagos/spei", headers=h_a1, json={"matricula": "R4-ACT-01", "cuatrimestre": 1, "monto": 3400.0, "clave_rastreo_cep": "CEP-R4-ACT01-C1"}).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R4-ACT-01", "cuatrimestre": 1}).status_code == 409
        for m in client.get("/api/alumnos/R4-ACT-01/resumen", headers=h_ctrl).json()["boletas"]:
            assert client.post(
                "/api/calificaciones/capturar",
                headers=h_ctrl,
                json={"matricula": "R4-ACT-01", "cuatrimestre": 1, "clave_materia": m["clave_materia"], "calificacion": 8.5},
            ).status_code == 200
        r_cierre1 = client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R4-ACT-01", "cuatrimestre": 1})
        assert r_cierre1.status_code == 200 and r_cierre1.json()["registros_cerrados"] == 4
        r_reins = client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "R4-ACT-01"})
        assert r_reins.status_code == 200 and r_reins.json()["nuevo_cuatrimestre"] == 2

        # 2. En 2° con materias 0.0 CURSANDO en estado ACTIVO: cerrar acta bloqueado 409 (no fabrica 0.0 REPROBADA)
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R4-ACT-01", "cuatrimestre": 2}).status_code == 409

        # 3. En BAJA_TEMPORAL: reingreso procede SIN cerrar el acta del 2°, dejando las materias inconclusas en estado neutro 'BAJA'
        assert client.post("/api/pagos/spei", headers=h_a1, json={"matricula": "R4-ACT-01", "cuatrimestre": 2, "monto": 3400.0, "clave_rastreo_cep": "CEP-R4-ACT01-C2"}).status_code == 200
        b_id = client.post("/api/bajas/solicitar", headers=h_a1, json={"matricula": "R4-ACT-01", "tipo_baja": "BAJA_TEMPORAL", "motivo": "Permiso laboral"}).json()["id"]
        assert client.post(f"/api/bajas/{b_id}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA"}).status_code == 200

        r_reing = client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "R4-ACT-01"})
        assert r_reing.status_code == 200 and r_reing.json()["nuevo_cuatrimestre"] == 3 and r_reing.json()["estado_academico"] == "ACTIVO"
        res_a1 = client.get("/api/alumnos/R4-ACT-01/resumen", headers=h_a1).json()
        c2_mats = [b for b in res_a1["boletas"] if b["cuatrimestre"] == 2]
        assert all(m["estado"] == "BAJA" and m["calificacion"] is None and m["creditos"] == 0 for m in c2_mats)
        assert res_a1["alumno"]["promedio_general"] == 8.5  # BAJA en 2° es neutra y conserva promedio de 1°


def test_r4_unicidad_concurrente_system_info_docente_asignacion_y_bitacora(monkeypatch: pytest.MonkeyPatch):
    import app as app_mod
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_doc = _login(client, "docente", "Docente2026!")
        assert client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R4-CONC-01", "nombre": "Prueba Concurrencia", "carrera": "ISC", "cuatrimestre_actual": 1}).status_code == 200
        h_al = _login(client, "R4-CONC-01", "1234")

        # 1. Unicidad atómica en concurrencia (5 hilos -> 1x200 + 4x409) en becas, credenciales y bajas
        with ThreadPoolExecutor(max_workers=5) as pool:
            beca_codes = list(
                pool.map(
                    lambda i: client.post(
                        "/api/becas/solicitar",
                        headers=h_al,
                        json={"matricula": "R4-CONC-01", "tipo_beca": "SOCIOECONOMICA", "porcentaje_solicitado": 20, "motivo": f"Concurrente {i}"},
                    ).status_code,
                    range(5),
                )
            )
            cred_codes = list(
                pool.map(
                    lambda i: client.post(
                        "/api/credenciales/solicitar",
                        headers=h_ctrl,
                        json={"matricula": "R4-CONC-01", "tipo_solicitud": "NUEVA", "motivo": f"Cred {i}"},
                    ).status_code,
                    range(5),
                )
            )
            baja_codes = list(
                pool.map(
                    lambda i: client.post(
                        "/api/bajas/solicitar",
                        headers=h_al,
                        json={"matricula": "R4-CONC-01", "tipo_baja": "BAJA_TEMPORAL", "motivo": f"Baja concurrente {i}"},
                    ).status_code,
                    range(5),
                )
            )
        assert sorted(beca_codes) == [200, 409, 409, 409, 409]
        assert sorted(cred_codes) == [200, 409, 409, 409, 409]
        assert sorted(baja_codes) == [200, 409, 409, 409, 409]

        # 2. /api/system-info acotado a estado mínimo para alumno/docente; hardware/modelos solo personal admin
        si_al = client.get("/api/system-info", headers=h_al).json()
        si_doc = client.get("/api/system-info", headers=h_doc).json()
        si_ctrl = client.get("/api/system-info", headers=h_ctrl).json()
        assert "hardware_objetivo" not in si_al and "modelos_locales" not in si_al and "jev_configurado" not in si_al
        assert "hardware_objetivo" not in si_doc and "modelos_locales" not in si_doc
        assert "hardware_objetivo" in si_ctrl and "modelos_locales" in si_ctrl

        # 3. Docente no ve alumno nuevo sin asignación explícita; tras asignarlo Control, sí puede
        assert client.get("/api/docente/alumnos/R4-CONC-01/academico", headers=h_doc).status_code == 403
        assert (
            client.post(
                "/api/docente/asignaciones",
                headers=h_ctrl,
                json={"docente_usuario": "docente", "matricula": "R4-CONC-01", "cuatrimestre": 1, "clave_materia": "*"},
            ).status_code
            == 200
        )
        assert client.get("/api/docente/alumnos/R4-CONC-01/academico", headers=h_doc).status_code == 200

        # 4. Bitácora registra ip_origen, sesion_id y folio_documento
        r_const = client.post(
            "/api/constancias/solicitar",
            headers=h_al,
            json={"matricula": "R4-CONC-01", "tipo": "CONSTANCIA DE ESTUDIOS DIGITAL"},
        )
        assert r_const.status_code == 200
        res_b = client.get("/api/alumnos/R4-CONC-01/resumen", headers=h_al).json()
        ev_c = next(b for b in res_b["bitacora"] if b["herramienta_usada"] == "constancia_digital")
        assert ev_c["ip_origen"] is not None
        assert ev_c["sesion_id"] is not None
        assert ev_c["folio_documento"] == r_const.json()["folio"]

        # 5. crew-auditoria para alumno propio permitido con rate-limit (máx 5 / 15 min -> 429) y docente bloqueado 403
        assert client.post("/api/agentes/crew-auditoria", headers=h_doc, json={"matricula": "R4-CONC-01"}).status_code == 403
        monkeypatch.setattr(app_mod, "ejecutar_crew_auditoria_completa", lambda matricula, modelo="bonsai-2:2b": {"ok": True, "solo_lectura": True, "matricula": matricula})
        for _ in range(5):
            assert client.post("/api/agentes/crew-auditoria", headers=h_al, json={"matricula": "R4-CONC-01"}).status_code == 200
        assert client.post("/api/agentes/crew-auditoria", headers=h_al, json={"matricula": "R4-CONC-01"}).status_code == 429
