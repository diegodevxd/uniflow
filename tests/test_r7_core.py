"""
tests/test_r7_core.py — Regresiones y garantías finales de Ronda 7 (AGY + Cambio de Marca).

Cubre:
1. Cambio de marca institucional (sin textos/folios/alias heredados visibles al usuario; folios -UNI-).
2. Documentos históricos (boletas y recibos con GRADO/MODALIDAD/PLANTEL del cuatrimestre),
   actas históricas concluidas en seed, alumnos.modalidad limpia y aula_principal limpia al reasignar.
3. BAJA_DEFINITIVA bloqueando con 409 becas (solicitud y dictamen), recargos (configurar/condonar)
   y todas las constancias/kárdex.
4. Auth RBAC antes de validación Pydantic (403 sobre 422) en alta de alumno y creación de grupo,
   y respuesta/toast de reinscripción con plantel y turno.
5. sesion_id independiente del token Bearer y visor global GET /api/bitacora con filtros y RBAC.
6. Hallazgos de ronda 6: periodo_cuatrimestre conservado en beca rechazada, conciliados vs saldados,
   y columna separada folio_caja en CSV de corte de caja.
"""

from __future__ import annotations

import csv
import io
import os
import sys
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_file = tmp_path / "r7_core.db"
    comp_dir = tmp_path / "comprobantes"
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(db_file))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(comp_dir))
    monkeypatch.setenv("UNIFLOW_SKIP_SEED_PDFS", "1")
    from database import reset_db

    reset_db()
    yield


def _login(client: TestClient, usuario: str, secreto: str) -> tuple[dict[str, str], dict]:
    r = client.post("/api/auth/login", json={"usuario": usuario, "password": secreto})
    assert r.status_code == 200, r.text
    data = r.json()
    return {"Authorization": f"Bearer {data['token']}"}, data


def _pdf_text(content: bytes) -> str:
    return "\n".join(p.get_text() for p in pymupdf.open(stream=content, filetype="pdf"))


def test_r7_rebranding_sin_acronimo_y_folios_uni():
    from app import app
    from database import normalizar_matricula

    acronimo = "ep" + "ca"
    alias_legacy = f"{acronimo.upper()}-2023-001"
    assert normalizar_matricula(alias_legacy) == alias_legacy
    assert normalizar_matricula("UNI-2023-001") == "UNI-2023-001"

    with TestClient(app) as client:
        # Alias legado eliminado en login
        assert client.post("/api/auth/login", json={"usuario": alias_legacy, "password": "1234"}).status_code == 401
        h_doc, _ = _login(client, "docente", "Docente2026!")
        sys_info_doc = client.get("/api/system-info", headers=h_doc).json()
        assert sys_info_doc["sistema"] == "UniFlow · Sistema Universitario"
        h_ctrl, _ = _login(client, "control", "Control2026!")
        sys_info = client.get("/api/system-info", headers=h_ctrl).json()
        assert acronimo not in str(sys_info).lower()

        val_res = client.get("/api/alumnos/UNI-2022-004/resumen", headers=h_ctrl).json()
        assert val_res["servicio_social"]["folio_liberacion"] == "SS-UNI-2026-DEMO04"
        assert val_res["titulacion"]["folio_acta_digital"] == "TIT-UNI-2026-DEMO04"

        for ruta in ("/", "/static/app.js", "/static/styles.css", "/static/manifest.json", "/sw.js"):
            resp = client.get(ruta)
            assert resp.status_code == 200
            assert acronimo not in resp.text.lower(), f"Referencia residual a marca previa en {ruta}"

    readme_txt = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert acronimo not in readme_txt.lower()
    assert "UniFlow" in readme_txt


def test_r7_documentos_historicos_actas_modalidad_y_aula_limpia():
    from app import app
    from database import get_connection

    with TestClient(app) as client:
        h_ctrl, _ = _login(client, "control", "Control2026!")
        h_fin, _ = _login(client, "finanzas", "Finanzas2026!")
        h_diego, _ = _login(client, "UNI-2023-001", "1234")

        res_d = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()
        assert res_d["alumno"]["modalidad"] == "Plan Cuatrimestral Escolarizada"
        assert "ISC 7A" not in res_d["alumno"]["modalidad"]

        # Actas históricas ya concluidas (Diego 1°-6°, Carlos 1°-3°) cerradas desde el seed
        assert client.post(
            "/api/calificaciones/capturar",
            headers=h_ctrl,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 1, "clave_materia": "ISC-101", "calificacion": 10.0},
        ).status_code == 409
        assert client.post(
            "/api/calificaciones/capturar",
            headers=h_ctrl,
            json={"matricula": "UNI-2024-003", "cuatrimestre": 1, "clave_materia": "LAD-101", "calificacion": 10.0},
        ).status_code == 409

        # Boleta histórica 1° y recibo histórico 1° imprimen GRADO: 1° CUATRIMESTRE (no 7°)
        pdf_b1 = client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=1", headers=h_diego)
        assert pdf_b1.status_code == 200
        txt_b1 = _pdf_text(pdf_b1.content)
        assert "GRADO: 1° CUATRIMESTRE" in txt_b1
        assert "GRADO: 7° CUATRIMESTRE" not in txt_b1
        assert "UNIFLOW · SISTEMA UNIVERSITARIO" in txt_b1

        pdf_p1 = client.get("/api/comprobantes/pago/UNI-2023-001/1", headers=h_diego)
        assert pdf_p1.status_code == 200
        txt_p1 = _pdf_text(pdf_p1.content)
        assert "GRADO: 1° CUATRIMESTRE" in txt_p1
        assert "GRADO: 7° CUATRIMESTRE" not in txt_p1

        # Reasignación de grupo sin bloques limpia aula_principal (no hereda aula anterior)
        r_grp = client.post(
            "/api/grupos",
            headers=h_ctrl,
            json={
                "clave_grupo": "ISC 7Z",
                "carrera": "INGENIERÍA EN SISTEMAS COMPUTACIONALES",
                "cuatrimestre": 7,
                "turno": "VESPERTINO",
                "plantel": "PLANTEL ALFA",
                "cupo": 30,
            },
        )
        assert r_grp.status_code == 200
        gid_vacio = r_grp.json()["grupo"]["id"]
        assert client.post(f"/api/grupos/{gid_vacio}/asignar-alumno", headers=h_ctrl, json={"matricula": "UNI-2023-001"}).status_code == 200

        res_re = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()
        assert res_re["horario"]["grupo"] == "ISC 7Z"
        assert res_re["horario"]["aula"] is None
        assert res_re["inscripcion_actual"]["aula_principal"] is None

        # Al agregar bloque al nuevo grupo se actualiza su aula en horario e inscripción
        with get_connection() as conn:
            aula_n = conn.execute("SELECT id FROM aulas WHERE clave = 'A-L201'").fetchone()["id"]
        assert client.post(
            f"/api/grupos/{gid_vacio}/horarios",
            headers=h_ctrl,
            json={
                "clave_materia": "ISC-701",
                "materia": "Tecnologías de la Información II",
                "docente_usuario": "docente",
                "profesor_nombre": "Docente Prueba",
                "aula_id": aula_n,
                "dia_semana": "Sa",
                "hora_inicio": "15:00",
                "hora_fin": "15:50",
            },
        ).status_code == 200
        res_blq = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()
        assert res_blq["horario"]["aula"] == "A-L201"
        assert res_blq["inscripcion_actual"]["aula_principal"] == "A-L201"

        # Folio de constancia usa CONST-UNI- y boleta usa BOL-UNI-
        r_const = client.post(
            "/api/constancias/solicitar",
            headers=h_diego,
            json={"matricula": "UNI-2023-001", "tipo": "KÁRDEX DIGITAL CON CALIFICACIONES"},
        )
        assert r_const.status_code == 200
        assert r_const.json()["folio"].startswith("CONST-UNI-")
        assert client.post("/api/db/pagos/toggle", headers=h_fin, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "estado": "PAGADO_CONCILIADO"}).json()["folio_caja"].startswith("CAJA-UNI-")


def test_r7_baja_definitiva_bloquea_becas_recargos_y_constancias():
    from app import app

    with TestClient(app) as client:
        h_ctrl, _ = _login(client, "control", "Control2026!")
        h_fin, _ = _login(client, "finanzas", "Finanzas2026!")

        # Crear alumno con solicitud de beca previa y recargo configurado antes de baja definitiva
        assert client.post(
            "/api/db/alumnos/crear",
            headers=h_ctrl,
            json={"matricula": "R7-BD-01", "nombre": "Alumno Baja R7", "carrera": "ISC", "cuatrimestre_actual": 3, "plantel": "Plantel Alfa"},
        ).status_code == 200
        h_al, _ = _login(client, "R7-BD-01", "1234")
        r_bprev = client.post(
            "/api/becas/solicitar",
            headers=h_al,
            json={"matricula": "R7-BD-01", "tipo_beca": "EXCELENCIA_ACADEMICA", "porcentaje_solicitado": 25, "motivo": "Solicitud previa", "periodo_cuatrimestre": 3},
        )
        assert r_bprev.status_code == 200, r_bprev.text
        beca_prev_id = r_bprev.json()["id"]
        assert client.post(
            "/api/pagos/recargos/configurar",
            headers=h_fin,
            json={"matricula": "R7-BD-01", "cuatrimestre": 3, "fecha_vencimiento": "2020-01-01", "recargo_pct": 10},
        ).status_code == 200

        # En BAJA_TEMPORAL sí permite kárdex pero bloquea constancia de estudios
        baja_t = client.post("/api/bajas/solicitar", headers=h_al, json={"matricula": "R7-BD-01", "tipo_baja": "BAJA_TEMPORAL", "motivo": "Permiso temporal"}).json()["id"]
        assert client.post(f"/api/bajas/{baja_t}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA"}).status_code == 200
        assert client.post("/api/constancias/solicitar", headers=h_al, json={"matricula": "R7-BD-01", "tipo": "KÁRDEX DIGITAL CON CALIFICACIONES"}).status_code == 200
        assert client.post("/api/constancias/solicitar", headers=h_al, json={"matricula": "R7-BD-01", "tipo": "CONSTANCIA DE ESTUDIOS DIGITAL"}).status_code == 409

        # Pasar a BAJA_DEFINITIVA -> todo trámite/mutación financiera/constancia bloqueado con 409
        baja_d = client.post("/api/bajas/solicitar", headers=h_ctrl, json={"matricula": "R7-BD-01", "tipo_baja": "BAJA_DEFINITIVA", "motivo": "Retiro definitivo"}).json()["id"]
        assert client.post(f"/api/bajas/{baja_d}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA"}).status_code == 200

        assert client.post(f"/api/becas/{beca_prev_id}/dictaminar", headers=h_fin, json={"decision": "APROBADA", "porcentaje_aprobado": 25}).status_code == 409
        assert client.post("/api/becas/solicitar", headers=h_ctrl, json={"matricula": "R7-BD-01", "tipo_beca": "SOCIOECONOMICA", "porcentaje_solicitado": 20, "motivo": "Intento en baja"}).status_code == 409
        assert client.post("/api/pagos/recargos/configurar", headers=h_fin, json={"matricula": "R7-BD-01", "cuatrimestre": 3, "fecha_vencimiento": "2020-01-01", "recargo_pct": 15}).status_code == 409
        assert client.post("/api/pagos/recargos/condonar", headers=h_fin, json={"matricula": "R7-BD-01", "cuatrimestre": 3, "motivo": "Condonar en baja"}).status_code == 409

        for tipo_c in (
            "KÁRDEX DIGITAL CON CALIFICACIONES",
            "CONSTANCIA DE ESTUDIOS DIGITAL",
            "CONSTANCIA PARA BECA ACADÉMICA",
            "CONSTANCIA DE NO ADEUDO",
        ):
            r_c = client.post("/api/constancias/solicitar", headers=h_ctrl, json={"matricula": "R7-BD-01", "tipo": tipo_c})
            assert r_c.status_code == 409, f"Esperaba 409 para {tipo_c} en BAJA_DEFINITIVA, recibió {r_c.status_code}"


def test_r7_auth_antes_de_body_y_reinscripcion_meta():
    from app import app

    with TestClient(app) as client:
        # Sin token -> 401 aunque el body esté vacío
        assert client.post("/api/grupos", json={}).status_code == 401
        assert client.post("/api/db/alumnos/crear", json={}).status_code == 401

        # Con rol no autorizado (alumno / docente / finanzas) + body inválido -> 403 antes de 422
        h_al, _ = _login(client, "UNI-2023-001", "1234")
        h_doc, _ = _login(client, "docente", "Docente2026!")
        h_fin, _ = _login(client, "finanzas", "Finanzas2026!")
        for hdrs in (h_al, h_doc, h_fin):
            assert client.post("/api/grupos", headers=hdrs, json={}).status_code == 403
            assert client.post("/api/db/alumnos/crear", headers=hdrs, json={}).status_code == 403

        # Reinscripción retorna plantel y turno además de grupo_asignado
        h_ctrl, _ = _login(client, "control", "Control2026!")
        assert client.post("/api/pagos/spei", headers=h_al, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "monto": 3450.0, "clave_rastreo_cep": "CEP-R7-REINS-07"}).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 7}).status_code == 200
        r_re = client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "UNI-2023-001"})
        assert r_re.status_code == 200
        d_re = r_re.json()
        assert d_re["grupo_asignado"]
        assert d_re["plantel"].upper() == "PLANTEL ALFA"
        assert d_re["turno"] == "VESPERTINO"

    app_js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert "r.grupo_asignado" in app_js and "r.plantel" in app_js and "r.turno" in app_js


def test_r7_sesion_id_opaco_y_visor_global_bitacora():
    from app import app
    from database import get_connection

    with TestClient(app) as client:
        h_ctrl, login_ctrl = _login(client, "control", "Control2026!")
        tok_ctrl = h_ctrl["Authorization"].split(" ", 1)[1]
        sid_ctrl = login_ctrl["sesion_id"]
        assert sid_ctrl.startswith("SES-")
        assert tok_ctrl[:10] not in sid_ctrl

        # Ejecutar acción auditada desde API -> bitácora guarda sesion_id opaco, no prefijo de token
        assert client.post(
            "/api/db/alumnos/crear",
            headers=h_ctrl,
            json={"matricula": "R7-BIT-01", "nombre": "Bitácora Prueba", "carrera": "LAD", "cuatrimestre_actual": 1, "plantel": "Plantel Central"},
        ).status_code == 200

        with get_connection() as conn:
            row = conn.execute(
                "SELECT sesion_id FROM bitacora_agentes WHERE matricula = 'R7-BIT-01' AND herramienta_usada = 'crear_alumno_db' ORDER BY id DESC LIMIT 1"
            ).fetchone()
        assert row and row["sesion_id"] == sid_ctrl
        assert tok_ctrl[:10] not in (row["sesion_id"] or "")

        # Visor global /api/bitacora: RBAC y filtros
        h_al, _ = _login(client, "UNI-2023-001", "1234")
        h_doc, _ = _login(client, "docente", "Docente2026!")
        h_fin, _ = _login(client, "finanzas", "Finanzas2026!")
        h_coord, _ = _login(client, "coordinacion", "Coord2026!")
        h_adm, _ = _login(client, "admin", "Admin2026!")

        assert client.get("/api/bitacora").status_code == 401
        for h_den in (h_al, h_doc, h_fin):
            assert client.get("/api/bitacora", headers=h_den).status_code == 403

        for h_ok in (h_ctrl, h_coord, h_adm):
            r_bit = client.get("/api/bitacora?matricula=R7-BIT-01&herramienta=crear_alumno_db&actor_rol=control_escolar", headers=h_ok)
            assert r_bit.status_code == 200
            data_b = r_bit.json()
            assert data_b["total"] >= 1
            assert all(reg["matricula"] == "R7-BIT-01" and reg["sesion_id"] == sid_ctrl for reg in data_b["registros"])


def test_r7_r6_beca_rechazada_conciliados_saldados_y_corte_csv():
    from app import app

    with TestClient(app) as client:
        h_ctrl, _ = _login(client, "control", "Control2026!")
        h_fin, _ = _login(client, "finanzas", "Finanzas2026!")
        h_diego, _ = _login(client, "UNI-2023-001", "1234")

        # SE2 NB-R6-4: rechazar beca conserva periodo_cuatrimestre
        r_brej = client.post(
            "/api/becas/solicitar",
            headers=h_diego,
            json={"matricula": "UNI-2023-001", "tipo_beca": "EXCELENCIA_ACADEMICA", "porcentaje_solicitado": 50, "motivo": "Evaluar promedio", "periodo_cuatrimestre": 7},
        )
        assert r_brej.status_code == 200, r_brej.text
        b_rej = r_brej.json()["id"]
        r_dict = client.post(f"/api/becas/{b_rej}/dictaminar", headers=h_fin, json={"decision": "RECHAZADA", "observaciones": "Cupo agotado"})
        assert r_dict.status_code == 200
        assert r_dict.json()["periodo_cuatrimestre"] == 7
        beca_row = next(b for b in client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_diego).json()["becas"] if b["id"] == b_rej)
        assert beca_row["periodo_cuatrimestre"] == 7

        # SE2 NB-R6-5: CUBIERTO_POR_BECA incrementa cubiertos_por_beca y saldados sin inflar conciliados
        assert client.post(
            "/api/db/alumnos/crear",
            headers=h_ctrl,
            json={"matricula": "R7-B100-01", "nombre": "Beca 100 Saldado", "carrera": "LCP", "cuatrimestre_actual": 1},
        ).status_code == 200
        h_b100, _ = _login(client, "R7-B100-01", "1234")
        b_100 = client.post(
            "/api/becas/solicitar",
            headers=h_b100,
            json={"matricula": "R7-B100-01", "tipo_beca": "EXCELENCIA_ACADEMICA", "porcentaje_solicitado": 100, "motivo": "Beca completa", "periodo_cuatrimestre": 1},
        ).json()["id"]
        assert client.post(f"/api/becas/{b_100}/dictaminar", headers=h_fin, json={"decision": "APROBADA", "porcentaje_aprobado": 100, "periodo_cuatrimestre": 1}).status_code == 200

        res_b = client.get("/api/alumnos/R7-B100-01/resumen", headers=h_b100).json()
        rp = res_b["resumen_pagos"]
        assert rp["conciliados"] == 0
        assert rp["cubiertos_por_beca"] == 1
        assert rp["saldados"] == 1
        assert rp["pendientes"] == 0

        # SE2 NB-R6-6: corte de caja CSV separa clave_rastreo_cep y folio_caja
        assert client.post("/api/pagos/spei", headers=h_diego, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "monto": 3450.0, "clave_rastreo_cep": "CEP-R7-CORTE-07"}).status_code == 200
        assert client.post(
            "/api/db/alumnos/crear",
            headers=h_ctrl,
            json={"matricula": "R7-CAJA-01", "nombre": "Pago Ventanilla", "carrera": "LAD", "cuatrimestre_actual": 1},
        ).status_code == 200
        r_tog = client.post("/api/db/pagos/toggle", headers=h_fin, json={"matricula": "R7-CAJA-01", "cuatrimestre": 1, "estado": "PAGADO_CONCILIADO"})
        assert r_tog.status_code == 200
        folio_caja = r_tog.json()["folio_caja"]

        corte_id = client.post("/api/cortes-caja/generar", headers=h_fin, json={"incluir_historico": False, "observaciones": "Corte mixto R7"}).json()["id"]
        r_csv = client.get(f"/api/cortes-caja/{corte_id}/csv", headers=h_fin)
        assert r_csv.status_code == 200
        rows = list(csv.DictReader(io.StringIO(r_csv.text)))
        det_rows = [row for row in rows if row["observaciones"] == "DETALLE"]
        row_spei = next(row for row in det_rows if row["matricula"] == "UNI-2023-001")
        row_caja = next(row for row in det_rows if row["matricula"] == "R7-CAJA-01")
        assert row_spei["clave_rastreo_cep"] == "CEP-R7-CORTE-07" and row_spei["folio_caja"] == ""
        assert row_caja["clave_rastreo_cep"] == "" and row_caja["folio_caja"] == folio_caja
