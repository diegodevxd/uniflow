"""
tests/test_r6_core.py — Suite de regresión Ronda 6 (AGY núcleo + UI).

Verifica los requisitos A-L de Ronda 6:
A. Inscripciones por (matricula, cuatrimestre) + materias plan CURSANDO 0.0 al alta y reinscripción.
B. Validación estricta de grupo (carrera, plantel, turno salvo autorización con motivo, cuatrimestre, cupo,
   capacidad aula >= cupo grupo), sin sobrescribir alumnos.modalidad y sin fallback _carrera_prefijo -> ISC.
C. Boletas históricas preservan snapshot propio (grupo, plantel, aula, turno, modalidad).
D. Captura docente solo sobre filas inscritas en boletas_kardex y control de créditos <= creditos_totales.
E. Cierre de acta solo con todas las materias calificadas (y sin vacíos activos), estado parcial ABIERTA real
   con abiertas_restantes, y POST /api/actas/reabrir con motivo obligatorio y protección de extraordinario.
F. BAJA_DEFINITIVA bloquea con 409 docente/asignaciones, capturar, cerrar acta, asignar grupo y toggle pago/SPEI.
G. Roster acotado por rol en GET /api/grupos (docente solo sus grupos, finanzas sin lista nominal) y /api/alumnos.
H. CUBIERTO_POR_BECA con saldado/cubierto_por_beca/es_adeudo_pendiente y tipo EXENCION_BECA verificable.
I. Pagos en caja: /api/verificar etiqueta PAGO_CAJA/VENTANILLA, PDF sin truncar folio CAJA-UNI de 25+ chars,
   y SPEI sobre pago en caja muestra folio de caja (no "CEP: None").
J. Documentos del expediente nunca en EN_REVISION sin captura_id (ni en seed ni en /revisar).
K. Fixture observable TITULADO UNI-2022-004 (Valeria Soto Mendoza, NIP 7890) con PDFs reales verificables.
L. Bitácora explícita cerrar_acta al reingresar desde BAJA_TEMPORAL y controles UI (cambio turno, reabrir acta, turno alta).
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
    db_file = tmp_path / "test_r6_core.db"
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


def test_r6_A_inscripciones_cuatrimestre_y_materias_al_crear_y_reinscribir():
    from app import app
    from database import get_connection

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")

        r_crea = client.post(
            "/api/db/alumnos/crear",
            headers=h_ctrl,
            json={
                "matricula": "R6-INS-01",
                "nombre": "Alumno Inscripción Única",
                "carrera": "ISC",
                "cuatrimestre_actual": 1,
                "plantel": "Plantel Alfa",
                "turno": "VESPERTINO",
            },
        )
        assert r_crea.status_code == 200
        d_crea = r_crea.json()
        assert d_crea["turno"] == "VESPERTINO"
        assert d_crea["materias_inscritas"] == 4

        res1 = client.get("/api/alumnos/R6-INS-01/resumen", headers=h_ctrl).json()
        assert res1["alumno"]["turno"] == "VESPERTINO"
        mod_orig = res1["alumno"]["modalidad"]
        assert "ISC 1" not in mod_orig
        assert res1["inscripcion_actual"]["cuatrimestre"] == 1
        assert res1["inscripcion_actual"]["turno"] == "VESPERTINO"
        assert res1["inscripcion_actual"]["plantel"].upper() == "PLANTEL ALFA"
        assert res1["inscripcion_actual"]["estado"] == "ACTIVA"
        assert len(res1["boletas"]) == 4
        assert all(b["estado"] == "CURSANDO" and float(b["calificacion"]) == 0.0 for b in res1["boletas"])

        # Liquidar 1°, calificar y cerrar 1° -> reinscribir a 2°
        h_al = _login(client, "R6-INS-01", "1234")
        assert client.post("/api/pagos/spei", headers=h_al, json={"matricula": "R6-INS-01", "cuatrimestre": 1, "monto": 3400.0, "clave_rastreo_cep": "CEP-R6-INS01-C1"}).status_code == 200
        for m in res1["boletas"]:
            assert client.post(
                "/api/calificaciones/capturar",
                headers=h_ctrl,
                json={"matricula": "R6-INS-01", "cuatrimestre": 1, "clave_materia": m["clave_materia"], "calificacion": 9.0},
            ).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R6-INS-01", "cuatrimestre": 1}).status_code == 200

        r_reins = client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "R6-INS-01"})
        assert r_reins.status_code == 200
        assert r_reins.json()["nuevo_cuatrimestre"] == 2
        assert r_reins.json()["materias_inscritas"] == 4

        res2 = client.get("/api/alumnos/R6-INS-01/resumen", headers=h_ctrl).json()
        assert res2["alumno"]["turno"] == "VESPERTINO"
        assert res2["alumno"]["modalidad"] == mod_orig
        ins1 = next(i for i in res2["inscripciones"] if i["cuatrimestre"] == 1)
        ins2 = next(i for i in res2["inscripciones"] if i["cuatrimestre"] == 2)
        assert ins1["estado"] == "CONCLUIDA"
        assert ins2["estado"] == "ACTIVA"
        assert ins2["turno"] == "VESPERTINO"
        assert ins2["plantel"].upper() == "PLANTEL ALFA"
        with get_connection() as conn:
            b2 = conn.execute("SELECT estado, calificacion FROM boletas_kardex WHERE matricula = 'R6-INS-01' AND cuatrimestre = 2").fetchall()
            assert len(b2) == 4 and all(r["estado"] == "CURSANDO" and float(r["calificacion"]) == 0.0 for r in b2)


def test_r6_B_validacion_grupo_carrera_plantel_turno_prefijo_y_capacidad_aula():
    from app import app
    from database import _carrera_prefijo

    assert _carrera_prefijo("CARRERA SIN GRUPO R5") != "ISC"
    assert _carrera_prefijo("DERECHO CORPORATIVO") not in {"ISC", "LCP", "LAD"}

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")

        # Crear carrera nueva -> su grupo NO debe prefijarse ISC
        r_new_car = client.post(
            "/api/db/alumnos/crear",
            headers=h_ctrl,
            json={"matricula": "R6-CAR-01", "nombre": "Alumno Carrera Nueva", "carrera": "CARRERA SIN GRUPO R5", "cuatrimestre_actual": 1, "plantel": "Plantel Sur"},
        )
        assert r_new_car.status_code == 200
        assert not r_new_car.json()["grupo_asignado"].startswith("ISC ")

        # Aula capacidad < cupo grupo -> 409
        a_chica = client.post("/api/aulas", headers=h_ctrl, json={"clave": "PEQ-01", "nombre": "Aula Chica", "plantel": "Plantel Alfa", "capacidad": 10}).json()["aula"]["id"]
        g_grande = client.post("/api/grupos", headers=h_ctrl, json={"clave_grupo": "ISC 7G", "carrera": "ISC", "cuatrimestre": 7, "turno": "VESPERTINO", "plantel": "PLANTEL ALFA", "cupo": 35}).json()["grupo"]["id"]
        r_cap = client.post(
            f"/api/grupos/{g_grande}/horarios",
            headers=h_ctrl,
            json={"clave_materia": "ISC-701", "materia": "Test", "docente_usuario": "prof_santos", "profesor_nombre": "Prof Santos", "aula_id": a_chica, "dia_semana": "Sa", "hora_inicio": "16:00", "hora_fin": "16:50"},
        )
        assert r_cap.status_code == 409

        # Cruces inválidos sobre Diego (ISC, 7°, PLANTEL ALFA, VESPERTINO):
        g_otra_car = client.post("/api/grupos", headers=h_ctrl, json={"clave_grupo": "LAD 7Z", "carrera": "LAD", "cuatrimestre": 7, "turno": "VESPERTINO", "plantel": "PLANTEL ALFA", "cupo": 30}).json()["grupo"]["id"]
        g_otro_cuatri = client.post("/api/grupos", headers=h_ctrl, json={"clave_grupo": "ISC 5Z", "carrera": "ISC", "cuatrimestre": 5, "turno": "VESPERTINO", "plantel": "PLANTEL ALFA", "cupo": 30}).json()["grupo"]["id"]
        g_otro_pla = client.post("/api/grupos", headers=h_ctrl, json={"clave_grupo": "ISC 7P", "carrera": "ISC", "cuatrimestre": 7, "turno": "VESPERTINO", "plantel": "PLANTEL INDEPENDENCIA", "cupo": 30}).json()["grupo"]["id"]
        g_otro_turno = client.post("/api/grupos", headers=h_ctrl, json={"clave_grupo": "ISC 7M", "carrera": "ISC", "cuatrimestre": 7, "turno": "MATUTINO", "plantel": "PLANTEL ALFA", "cupo": 30}).json()["grupo"]["id"]

        for bad_gid in (g_otra_car, g_otro_cuatri, g_otro_pla, g_otro_turno):
            assert client.post(f"/api/grupos/{bad_gid}/asignar-alumno", headers=h_ctrl, json={"matricula": "UNI-2023-001"}).status_code == 409

        # Cambio de turno autorizado con motivo -> 200 y conserva alumnos.modalidad
        mod_antes = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_ctrl).json()["alumno"]["modalidad"]
        r_ok = client.post(
            f"/api/grupos/{g_otro_turno}/asignar-alumno",
            headers=h_ctrl,
            json={"matricula": "UNI-2023-001", "autorizar_cambio_turno": True, "motivo_cambio": "Horario laboral vespertino"},
        )
        assert r_ok.status_code == 200
        res_after = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_ctrl).json()
        assert res_after["alumno"]["turno"] == "MATUTINO"
        assert res_after["alumno"]["modalidad"] == mod_antes


def test_r6_C_boletas_historicas_conservan_snapshot():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")

        # Re-asignar grupo actual de Diego en 7° NO debe contaminar su boleta histórica de 5°
        g_nuevo = client.post("/api/grupos", headers=h_ctrl, json={"clave_grupo": "ISC 7Z", "carrera": "ISC", "cuatrimestre": 7, "turno": "VESPERTINO", "plantel": "PLANTEL ALFA", "cupo": 30}).json()["grupo"]["id"]
        assert client.post(f"/api/grupos/{g_nuevo}/asignar-alumno", headers=h_ctrl, json={"matricula": "UNI-2023-001"}).status_code == 200

        pdf5 = client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=5", headers=h_ctrl)
        pdf7 = client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=7", headers=h_ctrl)
        assert pdf5.status_code == 200 and pdf7.status_code == 200
        txt5 = "\n".join(p.get_text() for p in pymupdf.open(stream=pdf5.content, filetype="pdf"))
        txt7 = "\n".join(p.get_text() for p in pymupdf.open(stream=pdf7.content, filetype="pdf"))
        assert "ISC 5A" in txt5 and "ISC 7Z" not in txt5
        assert "ISC 7Z" in txt7


def test_r6_D_E_captura_cerrar_parcial_reabrir_y_reingreso_bitacora():
    from app import app
    from database import get_connection

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_doc = _login(client, "docente", "Docente2026!")

        # Captura sobre materia inexistente/no inscrita -> 409
        r_ghost = client.post(
            "/api/calificaciones/capturar",
            headers=h_doc,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-999", "calificacion": 9.0},
        )
        assert r_ghost.status_code == 409

        # Cierre parcial de una sola materia (ISC-701) NO debe reportar acta_estado='CERRADA'
        r_par = client.post(
            "/api/actas/cerrar",
            headers=h_ctrl,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701"},
        )
        assert r_par.status_code == 200
        assert r_par.json()["acta_estado"] == "ABIERTA"
        assert r_par.json()["abiertas_restantes"] == 5

        # Cerrar resto de 7° -> CERRADA
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 7}).status_code == 200
        # Reabrir con motivo inválido/corto -> 422
        assert client.post("/api/actas/reabrir", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "motivo": "x"}).status_code == 422
        # Reabrir válido -> 200 y permite editar calificación otra vez
        r_reab = client.post(
            "/api/actas/reabrir",
            headers=h_ctrl,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701", "motivo": "Corrección de evaluación final"},
        )
        assert r_reab.status_code == 200 and r_reab.json()["acta_estado"] == "ABIERTA"
        assert (
            client.post(
                "/api/calificaciones/capturar",
                headers=h_doc,
                json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701", "calificacion": 9.4},
            ).status_code
            == 200
        )

        # Rechazar cierre si alumno tiene materias CURSANDO 0.0
        assert client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R6-ACT-01", "nombre": "Acta Validada", "carrera": "ISC", "cuatrimestre_actual": 1}).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R6-ACT-01", "cuatrimestre": 1}).status_code == 409

        # Reingreso desde BAJA_TEMPORAL registra evento cerrar_acta explícito en bitácora
        h_al = _login(client, "R6-ACT-01", "1234")
        assert client.post("/api/pagos/spei", headers=h_al, json={"matricula": "R6-ACT-01", "cuatrimestre": 1, "monto": 3400.0, "clave_rastreo_cep": "CEP-R6-ACT01-B1"}).status_code == 200
        b_id = client.post("/api/bajas/solicitar", headers=h_al, json={"matricula": "R6-ACT-01", "tipo_baja": "BAJA_TEMPORAL", "motivo": "Permiso temporal"}).json()["id"]
        assert client.post(f"/api/bajas/{b_id}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA"}).status_code == 200
        assert client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "R6-ACT-01"}).status_code == 200
        with get_connection() as conn:
            acciones = [r["herramienta_usada"] for r in conn.execute("SELECT herramienta_usada FROM bitacora_agentes WHERE matricula = 'R6-ACT-01'").fetchall()]
            assert "cerrar_acta" in acciones and "reinscripcion" in acciones


def test_r6_F_G_baja_definitiva_y_roster_por_rol():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_doc = _login(client, "docente", "Docente2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # Roster por rol en /api/grupos y /api/alumnos
        grps_doc = client.get("/api/grupos", headers=h_doc).json()["grupos"]
        assert all(any(b["docente_usuario"] == "docente" for b in g["bloques"]) for g in grps_doc)
        grps_fin = client.get("/api/grupos", headers=h_fin).json()["grupos"]
        assert len(grps_fin) >= 1 and all(g["alumnos"] == [] for g in grps_fin)
        al_fin = client.get("/api/alumnos", headers=h_fin).json()["alumnos"]
        assert all("promedio_general" not in a and "creditos_aprobados" not in a for a in al_fin)

        # Alumno en BAJA_DEFINITIVA bloqueado con 409 en todas las mutaciones académicas y financieras
        assert client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R6-BD-01", "nombre": "Baja Definitiva", "carrera": "ISC", "cuatrimestre_actual": 7, "plantel": "PLANTEL ALFA", "turno": "VESPERTINO"}).status_code == 200
        h_bd = _login(client, "R6-BD-01", "1234")
        bid = client.post("/api/bajas/solicitar", headers=h_bd, json={"matricula": "R6-BD-01", "tipo_baja": "BAJA_DEFINITIVA", "motivo": "Retiro definitivo"}).json()["id"]
        assert client.post(f"/api/bajas/{bid}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA"}).status_code == 200

        assert client.post("/api/docente/asignaciones", headers=h_ctrl, json={"docente_usuario": "docente", "matricula": "R6-BD-01", "cuatrimestre": 7, "clave_materia": "*"}).status_code == 409
        assert client.post("/api/calificaciones/capturar", headers=h_ctrl, json={"matricula": "R6-BD-01", "cuatrimestre": 7, "clave_materia": "ISC-701", "calificacion": 8.0}).status_code == 409
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R6-BD-01", "cuatrimestre": 7}).status_code == 409
        assert client.post("/api/grupos/1/asignar-alumno", headers=h_ctrl, json={"matricula": "R6-BD-01"}).status_code == 409
        assert client.post("/api/db/pagos/toggle", headers=h_fin, json={"matricula": "R6-BD-01", "cuatrimestre": 7, "estado": "PAGADO_CONCILIADO"}).status_code == 409
        assert client.post("/api/pagos/spei", headers=h_fin, json={"matricula": "R6-BD-01", "cuatrimestre": 7, "monto": 3400.0, "clave_rastreo_cep": "CEP-BD-NO-01"}).status_code == 409


def test_r6_H_I_J_beca_caja_folio_y_documento_sin_captura():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # I: Pago en caja -> folio CAJA-UNI completo en PDF, tipo PAGO_CAJA en /api/verificar y mensaje sin "CEP: None"
        r_tog = client.post("/api/db/pagos/toggle", headers=h_fin, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "estado": "PAGADO_CONCILIADO"})
        assert r_tog.status_code == 200
        folio_caja = r_tog.json()["folio_caja"]
        assert folio_caja.startswith("CAJA-UNI-") and len(folio_caja) >= 23

        r_pdf = client.get("/api/comprobantes/pago/UNI-2023-001/7", headers=h_fin)
        assert r_pdf.status_code == 200
        txt_pdf = "\n".join(p.get_text() for p in pymupdf.open(stream=r_pdf.content, filetype="pdf"))
        assert folio_caja in txt_pdf  # Nunca truncado en la columna REFERENCIA / FOLIO

        r_ver = client.get(f"/api/verificar/{folio_caja}")
        assert r_ver.status_code == 200
        assert r_ver.json()["tipo"] == "PAGO_CAJA"
        assert r_ver.json()["metodo_pago"] == "VENTANILLA"

        r_dup = client.post("/api/pagos/spei", headers=h_fin, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "monto": 3450.0, "clave_rastreo_cep": "CEP-CAJA-DUP-01"})
        assert r_dup.status_code == 409
        assert "None" not in r_dup.text and folio_caja in r_dup.text

        # H: Beca 100% -> flags claros + tipo EXENCION_BECA verificable
        assert client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R6-B100-01", "nombre": "Beca Saldada", "carrera": "LAD", "cuatrimestre_actual": 1}).status_code == 200
        h_b = _login(client, "R6-B100-01", "1234")
        bid = client.post("/api/becas/solicitar", headers=h_b, json={"matricula": "R6-B100-01", "tipo_beca": "EXCELENCIA_ACADEMICA", "porcentaje_solicitado": 100, "motivo": "Beca completa"}).json()["id"]
        assert client.post(f"/api/becas/{bid}/dictaminar", headers=h_fin, json={"decision": "APROBADA", "porcentaje_aprobado": 100, "comentario": "Aprobada"}).status_code == 200

        res_b = client.get("/api/alumnos/R6-B100-01/resumen", headers=h_b).json()
        assert res_b["resumen_pagos"]["cubiertos_por_beca"] == 1
        assert res_b["resumen_pagos"]["adeudo_total_neto"] == 0.0
        p1 = res_b["pagos"][0]
        assert p1["saldado"] is True and p1["cubierto_por_beca"] is True and p1["es_adeudo_pendiente"] is False

        r_bpdf = client.get("/api/comprobantes/pago/R6-B100-01/1", headers=h_b)
        assert r_bpdf.status_code == 200
        v_beca = client.get(f"/api/verificar/BECA-EXENTO-R6-B100-01-c1").json()
        assert v_beca["valido"] is True and v_beca["tipo"] == "EXENCION_BECA" and v_beca["metodo_pago"] == "BECA_100"

        # J: Ningún documento sin captura en EN_REVISION (seed Diego ni endpoint revisar)
        res_diego = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_ctrl).json()
        for doc in res_diego["expediente_documentos"]:
            if doc["captura_id"] is None:
                assert doc["estado"] != "EN_REVISION"
        doc_pend = next(d for d in res_diego["expediente_documentos"] if d["captura_id"] is None)
        assert (
            client.post(
                f"/api/expediente/documentos/{doc_pend['id']}/revisar",
                headers=h_ctrl,
                json={"estado": "EN_REVISION", "observaciones": "Intento sin archivo"},
            ).status_code
            == 409
        )


def test_r6_K_L_fixture_valeria_titulado_y_ui():
    from app import app

    with TestClient(app) as client:
        # Login directo con matrícula canónica
        h_val = _login(client, "UNI-2022-004", "7890")

        res = client.get("/api/alumnos/UNI-2022-004/resumen", headers=h_val).json()
        al = res["alumno"]
        assert al["nombre"] == "Valeria Soto Mendoza"
        assert al["estado_academico"] == "TITULADO"
        assert al["creditos_aprobados"] == 320 and al["creditos_totales"] == 320
        assert res["resumen_pagos"]["adeudo_total_neto"] == 0.0
        assert res["resumen_pagos"]["pendientes"] == 0
        assert res["servicio_social"]["estado"] == "LIBERADO_DIGITAL"
        assert res["servicio_social"]["folio_liberacion"] == "SS-UNI-2026-DEMO04"
        assert res["titulacion"]["estado"] == "TITULACION_APROBADA_SIN_COBRO_EXTRA"
        assert res["titulacion"]["folio_acta_digital"] == "TIT-UNI-2026-DEMO04"
        assert res["documentos_faltantes_count"] == 0

        # PDFs reales y verificables
        r_ss = client.get("/api/comprobantes/servicio-social/UNI-2022-004", headers=h_val)
        r_tit = client.get("/api/comprobantes/titulacion/UNI-2022-004", headers=h_val)
        assert r_ss.status_code == 200 and r_tit.status_code == 200

        v_ss = client.get("/api/verificar/SS-UNI-2026-DEMO04").json()
        v_tit = client.get("/api/verificar/TIT-UNI-2026-DEMO04").json()
        assert v_ss["valido"] is True and v_ss["hash_sha256"] == hashlib.sha256(r_ss.content).hexdigest()
        assert v_tit["valido"] is True and v_tit["hash_sha256"] == hashlib.sha256(r_tit.content).hexdigest()

        # Coherencia README + UI controles Ronda 6 (credenciales demo ahora en docs/).
        readme_txt = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
        credenciales_txt = (PROJECT_ROOT / "docs" / "DEMO_CREDENCIALES.md").read_text(encoding="utf-8")
        assert "UNI-2022-004" in credenciales_txt and "7890" in credenciales_txt
        assert "DEMO_CREDENCIALES.md" in readme_txt
        app_js = (PROJECT_ROOT / "static/app.js").read_text(encoding="utf-8")
        index_html = (PROJECT_ROOT / "static/index.html").read_text(encoding="utf-8")
        for marker in ("chk-autorizar-turno", "btn-reabrir-acta-mat", "btn-reabrir-acta-cuatri", "db-new-turno"):
            assert marker in app_js or marker in index_html
