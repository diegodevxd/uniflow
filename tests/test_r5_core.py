"""
tests/test_r5_core.py — Suite de regresión Ronda 5 (núcleo AGY + UI).

Cubre todos los hallazgos AGY de los 4 reportes de ronda 4:
1. Beca 100% salda automáticamente cargo $0 (CUBIERTO_POR_BECA), desbloquea reinscripción y No Adeudo,
   bloquea solicitudes de beca sobre periodos ya saldados (NB6) y alinea estados SOLICITADA/CONCLUIDA en UI.
2. Captura/cierre docente y asignaciones validan plan/cuatrimestre/inscripción (sin materias fantasma ni comodín 0)
   y bloquean cierre de actas futuras.
3. Condonación idempotente (re-condonar -> 409 conservando monto), rechazo de condonar $0 sin bloquear recargos
   y validación calendario de fechas (fecha_vencimiento '2026-13-45' -> 422, corte, convenio, periodo).
4. Reingreso desde BAJA_TEMPORAL cierra el acta interrumpida; reinscripción genera materias reales distintas
   por cuatrimestre cuyos créditos cuadran exactamente con creditos_totales (sin 344/320 ni nombres repetidos).
5. Hash de /api/verificar coincide byte a byte con el PDF servido (SS incluso si se regenera y desde su liberación),
   y toggle de caja/efectivo emite folio de ventanilla CAJA-UNI-... sin inventar CEP-ADMIN.
"""

from __future__ import annotations

import hashlib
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
    db_file = tmp_path / "test_r5_core.db"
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


def test_r5_beca_100_cubre_cargo_no_adeudo_reinscripcion_y_ui_estados():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # Crear alumno limpio en 1° y cerrar su acta vacía para probar reinscripción tras beca 100%
        assert (
            client.post(
                "/api/db/alumnos/crear",
                headers=h_ctrl,
                json={"matricula": "R5-B100-01", "nombre": "Beca Cien", "carrera": "LAD", "cuatrimestre_actual": 1},
            ).status_code
            == 200
        )
        h_al = _login(client, "R5-B100-01", "1234")
        for m in client.get("/api/alumnos/R5-B100-01/resumen", headers=h_ctrl).json()["boletas"]:
            assert client.post(
                "/api/calificaciones/capturar",
                headers=h_ctrl,
                json={"matricula": "R5-B100-01", "cuatrimestre": 1, "clave_materia": m["clave_materia"], "calificacion": 9.0},
            ).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R5-B100-01", "cuatrimestre": 1}).status_code == 200

        # Solicitar beca 100% y dictaminar APROBADA -> cargo 1° pasa a CUBIERTO_POR_BECA ($0.00 neto, 0 pendientes)
        r_sol = client.post(
            "/api/becas/solicitar",
            headers=h_al,
            json={"matricula": "R5-B100-01", "tipo_beca": "EXCELENCIA_ACADEMICA", "porcentaje_solicitado": 100, "motivo": "Excelencia total"},
        )
        assert r_sol.status_code == 200
        beca_id = r_sol.json()["id"]

        r_dic = client.post(
            f"/api/becas/{beca_id}/dictaminar",
            headers=h_fin,
            json={"decision": "APROBADA", "porcentaje_aprobado": 100, "observaciones": "Exención 100%"},
        )
        assert r_dic.status_code == 200
        assert r_dic.json()["cargo_estado"] == "CUBIERTO_POR_BECA"
        assert r_dic.json()["monto_neto_cuatrimestre"] == 0.0

        res = client.get("/api/alumnos/R5-B100-01/resumen", headers=h_al).json()
        assert res["resumen_pagos"]["pendientes"] == 0
        assert res["resumen_pagos"]["adeudo_total_neto"] == 0.0
        assert res["pagos"][0]["estado"] == "CUBIERTO_POR_BECA"

        # Constancia de No Adeudo y Reinscripción deben proceder sin bloqueo "$0.00"
        r_no_ad = client.post(
            "/api/constancias/solicitar",
            headers=h_al,
            json={"matricula": "R5-B100-01", "tipo": "CONSTANCIA DE NO ADEUDO"},
        )
        assert r_no_ad.status_code == 200

        r_pdf = client.get("/api/comprobantes/pago/R5-B100-01/1", headers=h_al)
        assert r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF-")

        # Solicitar otra beca sobre periodo ya saldado (c1) debe rechazarse -> 409
        r_reins = client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "R5-B100-01"})
        assert r_reins.status_code == 200 and r_reins.json()["nuevo_cuatrimestre"] == 2
        assert (
            client.post(
                "/api/becas/solicitar",
                headers=h_al,
                json={"matricula": "R5-B100-01", "tipo_beca": "SOCIOECONOMICA", "porcentaje_solicitado": 20, "periodo_cuatrimestre": 1, "motivo": "Periodo ya pagado"},
            ).status_code
            == 409
        )

        # Solicitar beca 100% en c2 y revocarla antes de cualquier cobro restaura el cargo a PENDIENTE
        b2 = client.post(
            "/api/becas/solicitar",
            headers=h_al,
            json={"matricula": "R5-B100-01", "tipo_beca": "CONVENIO_EMPRESARIAL", "porcentaje_solicitado": 100, "motivo": "Convenio 100%"},
        ).json()["id"]
        assert client.post(f"/api/becas/{b2}/dictaminar", headers=h_fin, json={"decision": "APROBADA", "porcentaje_aprobado": 100}).status_code == 200
        r_rev = client.post(f"/api/becas/{b2}/revocar", headers=h_fin, json={"motivo": "Revisión administrativa de beca 100"})
        assert r_rev.status_code == 200 and r_rev.json()["adeudo_total_neto"] == 3400.0
        res_after = client.get("/api/alumnos/R5-B100-01/resumen", headers=h_al).json()
        assert res_after["pagos"][1]["estado"] == "PENDIENTE"

        # UI (static/app.js) alinea SOLICITADA/CONCLUIDA/CUBIERTO_POR_BECA
        app_js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
        assert '["SOLICITADA", "PENDIENTE", "APROBADA"]' in app_js
        assert "CONCLUIDA:" in app_js and "CUBIERTO_POR_BECA:" in app_js


def test_r5_captura_cierre_validan_plan_y_sin_materias_fantasma():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_doc = _login(client, "docente", "Docente2026!")

        assert (
            client.post(
                "/api/db/alumnos/crear",
                headers=h_ctrl,
                json={"matricula": "R5-SEG-02", "nombre": "Segundo Cuatri", "carrera": "ISC", "cuatrimestre_actual": 2},
            ).status_code
            == 200
        )

        # Asignar docente sin periodo (0) hereda cuatrimestre_actual (2), no almacena comodín 0
        r_asg = client.post(
            "/api/docente/asignaciones",
            headers=h_ctrl,
            json={"docente_usuario": "docente", "matricula": "R5-SEG-02", "clave_materia": "ISC-201"},
        )
        assert r_asg.status_code == 200 and r_asg.json()["cuatrimestre"] == 2

        # Asignar en cuatrimestre futuro (9) o materia inexistente en carga -> 409
        assert (
            client.post(
                "/api/docente/asignaciones",
                headers=h_ctrl,
                json={"docente_usuario": "docente", "matricula": "R5-SEG-02", "cuatrimestre": 9, "clave_materia": "ISC-201"},
            ).status_code
            == 409
        )

        # Docente NO puede capturar en 9° ni 12° ni crear materia fantasma en 2°
        assert (
            client.post(
                "/api/calificaciones/capturar",
                headers=h_doc,
                json={"matricula": "R5-SEG-02", "cuatrimestre": 9, "clave_materia": "ISC-201", "materia": "Fantasma 9", "calificacion": 10.0},
            ).status_code
            in (403, 409)
        )
        assert (
            client.post(
                "/api/calificaciones/capturar",
                headers=h_ctrl,
                json={"matricula": "R5-SEG-02", "cuatrimestre": 12, "clave_materia": "ISC-999", "materia": "Fantasma 12", "calificacion": 10.0},
            ).status_code
            == 409
        )
        assert (
            client.post(
                "/api/calificaciones/capturar",
                headers=h_ctrl,
                json={"matricula": "R5-SEG-02", "cuatrimestre": 2, "clave_materia": "ISC-FANT", "materia": "Materia Inventada", "calificacion": 9.0},
            ).status_code
            == 409
        )

        # Captura legítima sobre materia del grupo real en el cuatrimestre en curso (ISC-201 en 2°) -> 200
        r_ok = client.post(
            "/api/calificaciones/capturar",
            headers=h_doc,
            json={"matricula": "R5-SEG-02", "cuatrimestre": 2, "clave_materia": "ISC-201", "calificacion": 9.4},
        )
        assert r_ok.status_code == 200 and r_ok.json()["estado"] == "APROBADA"

        # Control NO puede cerrar un acta de cuatrimestre futuro (9° cuando cursa 2°) -> 409
        assert (
            client.post(
                "/api/actas/cerrar",
                headers=h_ctrl,
                json={"matricula": "R5-SEG-02", "cuatrimestre": 9},
            ).status_code
            == 409
        )


def test_r5_condonacion_idempotente_sin_cero_y_fechas_calendario_validas():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        assert (
            client.post(
                "/api/db/alumnos/crear",
                headers=h_ctrl,
                json={"matricula": "R5-FIN-01", "nombre": "Prueba Finanzas", "carrera": "ISC", "cuatrimestre_actual": 1},
            ).status_code
            == 200
        )

        # Condonar sin recargo vigente ($0) -> 409 sin bloquear recargo futuro
        assert (
            client.post(
                "/api/pagos/recargos/condonar",
                headers=h_fin,
                json={"matricula": "R5-FIN-01", "cuatrimestre": 1, "motivo": "Sin recargo aún"},
            ).status_code
            == 409
        )

        # Fechas imposibles en recargo, corte de caja, convenio SS y filtro periodo -> 422
        assert (
            client.post(
                "/api/pagos/recargos/configurar",
                headers=h_fin,
                json={"matricula": "R5-FIN-01", "cuatrimestre": 1, "fecha_vencimiento": "2026-13-45", "recargo_pct": 10},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/cortes-caja/generar",
                headers=h_fin,
                json={"fecha_corte": "2026-02-30"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/api/servicio-social/convenio",
                headers=h_ctrl,
                json={"matricula": "R5-FIN-01", "dependencia": "Dependencia Real", "responsable": "Ing. Prueba", "vigencia_fin": "2026-13-45"},
            ).status_code
            == 422
        )
        assert client.get("/api/reportes/ingresos?periodo=2026-13", headers=h_fin).status_code == 422

        # Ahora configurar recargo real (10% = $340), condonar una vez -> 200 ($340), re-condonar -> 409 conservando $340
        assert (
            client.post(
                "/api/pagos/recargos/configurar",
                headers=h_fin,
                json={"matricula": "R5-FIN-01", "cuatrimestre": 1, "fecha_vencimiento": "2025-10-01", "recargo_pct": 10},
            ).status_code
            == 200
        )
        r_c1 = client.post(
            "/api/pagos/recargos/condonar",
            headers=h_fin,
            json={"matricula": "R5-FIN-01", "cuatrimestre": 1, "motivo": "Apoyo único"},
        )
        assert r_c1.status_code == 200 and r_c1.json()["recargo_condonado_mxn"] == 340.0

        r_c2 = client.post(
            "/api/pagos/recargos/condonar",
            headers=h_fin,
            json={"matricula": "R5-FIN-01", "cuatrimestre": 1, "motivo": "Segunda condonación"},
        )
        assert r_c2.status_code == 409

        h_al = _login(client, "R5-FIN-01", "1234")
        res = client.get("/api/alumnos/R5-FIN-01/resumen", headers=h_al).json()
        assert res["pagos"][0]["recargo_condonado"] == 1
        assert res["pagos"][0]["recargo_condonado_mxn"] == 340.0


def test_r5_reingreso_cierra_acta_y_planes_creditos_cuadran_exactos():
    from app import app
    from database import creditos_totales_plan, generar_materias_cuatrimestre_plan

    # Planes distintos por cuatrimestre (sin nombres repetidos en 5°-9°) y suma == creditos_totales
    assert creditos_totales_plan("ISC", 9) == 320
    assert creditos_totales_plan("LCP", 9) == 310
    assert creditos_totales_plan("LAD", 9) == 300

    lad_nombres_5_8 = [nom for c in range(5, 9) for _, nom, _, _ in generar_materias_cuatrimestre_plan("LAD", c)]
    assert len(lad_nombres_5_8) == len(set(lad_nombres_5_8)), "LAD 5°-8° no debe repetir nombres de materias"

    isc_nombres_1_9 = [nom for c in range(1, 10) for _, nom, _, _ in generar_materias_cuatrimestre_plan("ISC", c)]
    assert len(isc_nombres_1_9) == len(set(isc_nombres_1_9)), "ISC 1°-9° no debe repetir nombres de materias"

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # Reingreso desde BAJA_TEMPORAL deja acta interrumpida CERRADA en actas_cuatrimestres
        assert (
            client.post(
                "/api/db/alumnos/crear",
                headers=h_ctrl,
                json={"matricula": "R5-REING-01", "nombre": "Reingreso Acta", "carrera": "LAD", "cuatrimestre_actual": 4},
            ).status_code
            == 200
        )
        h_r = _login(client, "R5-REING-01", "1234")
        assert client.get("/api/alumnos/R5-REING-01/resumen", headers=h_r).json()["alumno"]["creditos_totales"] == 300
        assert client.post("/api/pagos/spei", headers=h_r, json={"matricula": "R5-REING-01", "cuatrimestre": 4, "monto": 3400.0, "clave_rastreo_cep": "CEP-R5-REING-04"}).status_code == 200
        for m in client.get("/api/alumnos/R5-REING-01/resumen", headers=h_ctrl).json()["boletas"]:
            assert client.post(
                "/api/calificaciones/capturar",
                headers=h_ctrl,
                json={"matricula": "R5-REING-01", "cuatrimestre": 4, "clave_materia": m["clave_materia"], "calificacion": 8.5},
            ).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R5-REING-01", "cuatrimestre": 4}).status_code == 200
        assert client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "R5-REING-01"}).status_code == 200

        baja_id = client.post("/api/bajas/solicitar", headers=h_r, json={"matricula": "R5-REING-01", "tipo_baja": "BAJA_TEMPORAL", "motivo": "Motivo temporal"}).json()["id"]
        assert client.post(f"/api/bajas/{baja_id}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA"}).status_code == 200
        assert client.post("/api/db/pagos/toggle", headers=h_fin, json={"matricula": "R5-REING-01", "cuatrimestre": 5, "estado": "PAGADO_CONCILIADO"}).status_code == 200
        assert client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "R5-REING-01"}).status_code == 200

        res_re = client.get("/api/alumnos/R5-REING-01/resumen", headers=h_r).json()
        acta_5 = next(a for a in res_re["actas_cuatrimestres"] if a["cuatrimestre"] == 5)
        assert acta_5["estado"] == "CERRADA"
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R5-REING-01", "cuatrimestre": 5}).status_code == 409

        # Diego (UNI-2023-001): 7° -> 8° -> 9° suma 264 + 32 + 24 == 320/320 exacto
        h_diego = _login(client, "UNI-2023-001", "1234")
        h_doc = _login(client, "docente", "Docente2026!")
        assert client.post("/api/pagos/spei", headers=h_diego, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "monto": 3450.0, "clave_rastreo_cep": "CEP-R5-DIEGO-07"}).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 7}).status_code == 200
        assert client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "UNI-2023-001"}).status_code == 200

        res8 = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()
        mats8 = [b for b in res8["boletas"] if b["cuatrimestre"] == 8]
        assert sum(m["creditos"] for m in mats8) == 32
        for m in mats8:
            assert client.post("/api/calificaciones/capturar", headers=h_doc, json={"matricula": "UNI-2023-001", "cuatrimestre": 8, "clave_materia": m["clave_materia"], "calificacion": 9.0}).status_code == 200
        assert client.post("/api/pagos/spei", headers=h_diego, json={"matricula": "UNI-2023-001", "cuatrimestre": 8, "monto": 3450.0, "clave_rastreo_cep": "CEP-R5-DIEGO-08"}).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 8}).status_code == 200
        assert client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "UNI-2023-001"}).status_code == 200

        res9 = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()
        mats9 = [b for b in res9["boletas"] if b["cuatrimestre"] == 9]
        assert sum(m["creditos"] for m in mats9) == 24
        for m in mats9:
            assert client.post("/api/calificaciones/capturar", headers=h_doc, json={"matricula": "UNI-2023-001", "cuatrimestre": 9, "clave_materia": m["clave_materia"], "calificacion": 9.0}).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 9}).status_code == 200
        res_fin = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()["alumno"]
        assert res_fin["creditos_aprobados"] == 320 and res_fin["creditos_totales"] == 320


def test_r5_hash_verificar_ss_inmediato_y_folio_caja_sin_cep_admin():
    from app import app
    from comprobantes_pdf import get_comprobantes_dir
    from database import get_connection

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        h_diego = _login(client, "UNI-2023-001", "1234")

        # 1. SS: folio verificable INMEDIATAMENTE al liberar + hash coincide aunque se invalide cache en disco
        r_ev = client.post(
            "/api/capturas/subir",
            data={"matricula": "UNI-2023-001", "tipo_documento": "Evidencia SS"},
            files={"archivo": ("ss5.png", _png_bytes(), "image/png")},
            headers=h_diego,
        )
        ev_id = r_ev.json()["id"]
        up_file = PROJECT_ROOT / "capturas_uni" / r_ev.json()["nombre_archivo"]
        if up_file.exists():
            up_file.unlink()
        assert client.post("/api/servicio-social/actualizar", headers=h_diego, json={"matricula": "UNI-2023-001", "accion": "reportar_horas", "horas_agregar": 40, "actividad": "Cierre SS", "evidencia_id": ev_id}).status_code == 200
        assert client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "accion": "acreditar_horas", "horas_agregar": 40, "observaciones": "Validadas"}).status_code == 200

        r_lib = client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "accion": "liberar"})
        assert r_lib.status_code == 200
        folio_ss = r_lib.json()["folio_liberacion"]
        assert folio_ss.startswith("SS-UNI-")

        # Sin descargar PDF manualmente antes, /api/verificar/{folio_ss} ya responde 200 con el hash exacto
        v_ss1 = client.get(f"/api/verificar/{folio_ss}")
        assert v_ss1.status_code == 200 and v_ss1.json()["valido"] is True
        pdf_ss1 = client.get("/api/comprobantes/servicio-social/UNI-2023-001", headers=h_diego)
        assert pdf_ss1.status_code == 200
        assert hashlib.sha256(pdf_ss1.content).hexdigest() == v_ss1.json()["hash_sha256"]

        # Si el archivo en disco desaparece/se regenera, DB actualiza hash_sha256 para coincidir byte a byte
        for f in get_comprobantes_dir().glob("servicio_social_*.pdf"):
            f.unlink(missing_ok=True)
        pdf_ss2 = client.get("/api/comprobantes/servicio-social/UNI-2023-001", headers=h_diego)
        assert pdf_ss2.status_code == 200
        v_ss2 = client.get(f"/api/verificar/{folio_ss}")
        assert v_ss2.status_code == 200
        assert hashlib.sha256(pdf_ss2.content).hexdigest() == v_ss2.json()["hash_sha256"]

        # 2. Toggle de caja/efectivo: genera folio CAJA-UNI-... y nunca CEP-ADMIN-... ni registro en ceps_usados
        r_tog = client.post(
            "/api/db/pagos/toggle",
            headers=h_fin,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "estado": "PAGADO_CONCILIADO"},
        )
        assert r_tog.status_code == 200
        tog_data = r_tog.json()
        assert tog_data["metodo_pago"] == "VENTANILLA"
        assert tog_data["folio_caja"].startswith("CAJA-UNI-")
        assert tog_data["clave_rastreo_cep"] is None
        assert "CEP-ADMIN-" not in str(tog_data)

        with get_connection() as conn:
            ceps = [r["clave_rastreo_cep"] for r in conn.execute("SELECT clave_rastreo_cep FROM ceps_usados").fetchall()]
            assert not any("CEP-ADMIN-" in c for c in ceps)

        r_ing = client.get("/api/reportes/ingresos", headers=h_fin).json()
        assert not any("CEP-ADMIN-" in str(op.get("clave_rastreo_cep") or "") for op in r_ing["operaciones"])

        r_rec = client.get("/api/comprobantes/pago/UNI-2023-001/7", headers=h_fin)
        assert r_rec.status_code == 200 and r_rec.content.startswith(b"%PDF-")
        v_caja = client.get(f"/api/verificar/{tog_data['folio_caja']}")
        assert v_caja.status_code == 200 and v_caja.json()["valido"] is True
        assert hashlib.sha256(r_rec.content).hexdigest() == v_caja.json()["hash_sha256"]
