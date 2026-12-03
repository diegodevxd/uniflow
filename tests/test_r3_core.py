"""
tests/test_r3_core.py — Suite de verificación Ronda 3 para el núcleo (datos, reglas, RBAC, API, PDFs).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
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
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Aísla cada prueba con BD SQLite y directorio de PDFs independientes."""
    db_file = tmp_path / "test_r3_core.db"
    comp_dir = tmp_path / "comprobantes_r3"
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
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 8, 8), False)
    return pix.tobytes("png")


def test_r3_adeudo_neto_becas_vigencia_y_revocacion():
    from app import app
    from database import calcular_adeudo_neto

    with TestClient(app) as client:
        h_diego = _login(client, "UNI-2023-001", "1234")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # Solicitar beca 30%
        r_sol = client.post(
            "/api/becas/solicitar",
            headers=h_diego,
            json={"matricula": "UNI-2023-001", "tipo_beca": "SOCIOECONOMICA", "porcentaje_solicitado": 30, "motivo": "Apoyo familiar"},
        )
        assert r_sol.status_code == 200
        beca_id = r_sol.json()["id"]

        # No permite segunda solicitud activa
        r_dup = client.post(
            "/api/becas/solicitar",
            headers=h_diego,
            json={"matricula": "UNI-2023-001", "tipo_beca": "EXCELENCIA_ACADEMICA", "porcentaje_solicitado": 20, "motivo": "Otra beca"},
        )
        assert r_dup.status_code == 409

        # Finanzas aprueba 30% en el 7° cuatrimestre ($3,450 -> -$1,035 = $2,415)
        r_dic = client.post(
            f"/api/becas/{beca_id}/dictaminar",
            headers=h_fin,
            json={"decision": "APROBADA", "porcentaje_aprobado": 30, "observaciones": "Aprobada periodo 7"},
        )
        assert r_dic.status_code == 200
        assert r_dic.json()["descuento_mxn"] == 1035.0

        # calcular_adeudo_neto y Constancia de No Adeudo reportan $2,415.00 exactos (no $3,450)
        adeudo = calcular_adeudo_neto("UNI-2023-001")
        assert adeudo["adeudo_total_neto"] == 2415.0

        r_const = client.post(
            "/api/constancias/solicitar",
            headers=h_diego,
            json={"matricula": "UNI-2023-001", "tipo": "CONSTANCIA DE NO ADEUDO"},
        )
        assert r_const.status_code == 409
        assert "2,415.00" in r_const.json()["detail"]

        # Prohibido re-dictaminar directamente a RECHAZADA -> 409
        r_redic = client.post(
            f"/api/becas/{beca_id}/dictaminar",
            headers=h_fin,
            json={"decision": "RECHAZADA", "porcentaje_aprobado": 0, "observaciones": "Intento re-dictamen"},
        )
        assert r_redic.status_code == 409

        # Revocar beca limpia el descuento del cargo no pagado y recalcula a $3,450
        r_rev = client.post(
            f"/api/becas/{beca_id}/revocar",
            headers=h_fin,
            json={"motivo": "Baja de promedio en revisión"},
        )
        assert r_rev.status_code == 200
        assert r_rev.json()["estado"] == "REVOCADA"
        assert r_rev.json()["adeudo_total_neto"] == 3450.0


def test_r3_cep_global_concurrencia_spei_y_decimal_exacto():
    from app import app

    with TestClient(app) as client:
        h_diego = _login(client, "UNI-2023-001", "1234")
        h_sofia = _login(client, "UNI-2023-002", "5678")
        h_doc = _login(client, "docente", "Docente2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # 1. Extraordinario: alumno no puede autoconciliar pago con CEP inventado -> 403
        client.post(
            "/api/calificaciones/capturar",
            headers=h_doc,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701", "calificacion": 5.0},
        )
        r_ext = client.post(
            "/api/extraordinarios/solicitar",
            headers=h_diego,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701"},
        )
        extra_id = r_ext.json()["id"]
        assert (
            client.post(
                f"/api/extraordinarios/{extra_id}/pagar",
                headers=h_diego,
                json={"monto": 450, "clave_rastreo_cep": "CEP-ALUMNO-FAKE-01"},
            ).status_code
            == 403
        )

        # Finanzas paga el extraordinario y genera PDF recibo
        r_epay = client.post(
            f"/api/extraordinarios/{extra_id}/pagar",
            headers=h_fin,
            json={"monto": 450, "clave_rastreo_cep": "CEP-EXT-GLOBAL-001"},
        )
        assert r_epay.status_code == 200
        r_epdf = client.get(f"/api/comprobantes/extraordinario/{extra_id}", headers=h_diego)
        assert r_epdf.status_code == 200 and r_epdf.content.startswith(b"%PDF-")

        # 2. CEP usado en extraordinario NO puede usarse en colegiatura -> 409
        r_cep_cross = client.post(
            "/api/pagos/spei",
            headers=h_sofia,
            json={"matricula": "UNI-2023-002", "cuatrimestre": 9, "monto": 3200.0, "clave_rastreo_cep": "CEP-EXT-GLOBAL-001"},
        )
        assert r_cep_cross.status_code == 409

        # 3. Tolerancia decimal eliminada: 3200.01 no coincide con 3200.00 -> 400
        r_cent = client.post(
            "/api/pagos/spei",
            headers=h_sofia,
            json={"matricula": "UNI-2023-002", "cuatrimestre": 9, "monto": 3200.01, "clave_rastreo_cep": "CEP-CENT-BAD-01"},
        )
        assert r_cent.status_code == 400

        # 4. Concurrencia SPEI sobre mismo cuatrimestre: 1x200 y 4x409 (sin perder CEPs ni 500)
        def _pagar_conc(idx: int) -> int:
            return client.post(
                "/api/pagos/spei",
                headers=h_sofia,
                json={"matricula": "UNI-2023-002", "cuatrimestre": 9, "monto": 3200.0, "clave_rastreo_cep": f"CEP-CONC-SOFIA-{idx:02d}"},
            ).status_code

        with ThreadPoolExecutor(max_workers=5) as pool:
            codes = list(pool.map(_pagar_conc, range(5)))
        assert sorted(codes) == [200, 409, 409, 409, 409]


def test_r3_ledger_y_folios_inmutables_y_verificacion_sin_pii():
    from app import app
    from database import get_connection

    with TestClient(app) as client:
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        h_ctrl = _login(client, "control", "Control2026!")
        h_diego = _login(client, "UNI-2023-001", "1234")

        # Recargo vencido -> pago SPEI -> intento de condonar o revertir por toggle debe dar 409
        client.post(
            "/api/pagos/recargos/configurar",
            headers=h_fin,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "fecha_vencimiento": "2020-01-15", "recargo_pct": 10},
        )
        # Antes de pagar: probar condonar y guardar recargo_condonado_mxn, luego reconfigurar
        r_cond_pre = client.post(
            "/api/pagos/recargos/condonar",
            headers=h_fin,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "motivo": "Condonación previa"},
        )
        assert r_cond_pre.status_code == 200
        assert r_cond_pre.json()["recargo_condonado_mxn"] == 345.0

        r_pay = client.post(
            "/api/pagos/spei",
            headers=h_diego,
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "monto": 3450.0, "clave_rastreo_cep": "CEP-INMUT-DIEGO-7"},
        )
        assert r_pay.status_code == 200

        # Condonar después de pagado -> 409
        assert (
            client.post(
                "/api/pagos/recargos/condonar",
                headers=h_fin,
                json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "motivo": "Post pago"},
            ).status_code
            == 409
        )
        # Revertir pago conciliado por toggle -> 409
        assert (
            client.post(
                "/api/db/pagos/toggle",
                headers=h_fin,
                json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "estado": "PENDIENTE"},
            ).status_code
            == 409
        )

        # Inmutabilidad de folio oficial ante múltiples descargas con usuarios distintos
        assert client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=6", headers=h_diego).status_code == 200
        with get_connection() as conn:
            doc_antes = dict(conn.execute("SELECT * FROM documentos_emitidos WHERE matricula = 'UNI-2023-001' AND tipo = 'BOLETA' ORDER BY id DESC LIMIT 1").fetchone())

        assert client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=6", headers=h_ctrl).status_code == 200
        with get_connection() as conn:
            doc_despues = dict(conn.execute("SELECT * FROM documentos_emitidos WHERE folio = ?", (doc_antes["folio"],)).fetchone())
        assert doc_antes == doc_despues

        # Verificación pública sin PII
        r_ver = client.get(f"/api/verificar/{doc_antes['folio']}")
        assert r_ver.status_code == 200
        ver_json = r_ver.json()
        assert ver_json["valido"] is True
        assert "matricula" not in ver_json
        assert "nombre_alumno" not in ver_json
        assert "carrera" not in ver_json


def test_r3_actas_cerradas_inmutables_y_reinscripcion_real():
    from app import app

    with TestClient(app) as client:
        h_doc = _login(client, "docente", "Docente2026!")
        h_ctrl = _login(client, "control", "Control2026!")
        h_diego = _login(client, "UNI-2023-001", "1234")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # Reprobar ISC-701 y cerrar acta completa del 7°
        assert (
            client.post(
                "/api/calificaciones/capturar",
                headers=h_doc,
                json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701", "calificacion": 5.0},
            ).status_code
            == 200
        )

        # Reinscripción bloqueada si acta abierta o si la pide un alumno -> 403 alumno / 409 control
        assert client.post("/api/reinscripcion", headers=h_diego, json={"matricula": "UNI-2023-001"}).status_code == 403
        assert client.post("/api/pagos/spei", headers=h_diego, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "monto": 3450.0, "clave_rastreo_cep": "CEP-ACTA-REIN-07"}).status_code == 200
        assert client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "UNI-2023-001"}).status_code == 409

        # Control cierra acta del 7°
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 7}).status_code == 200
        # Re-cierre idempotente rechazado -> 409
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 7}).status_code == 409
        # Insertar materia NUEVA en acta cerrada -> 409
        assert (
            client.post(
                "/api/calificaciones/capturar",
                headers=h_doc,
                json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-799", "materia": "Nueva Ilegal", "calificacion": 10.0},
            ).status_code
            == 409
        )

        # Extraordinario como movimiento separado sobre acta cerrada: calificar una sola vez, no muta boletas_kardex cerradas
        ex_id = client.post("/api/extraordinarios/solicitar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701"}).json()["id"]
        assert client.post(f"/api/extraordinarios/{ex_id}/pagar", headers=h_fin, json={"monto": 450, "clave_rastreo_cep": "CEP-EXT-ACTA-01"}).status_code == 200
        r_cal1 = client.post(f"/api/extraordinarios/{ex_id}/calificar", headers=h_doc, json={"calificacion_extra": 9.0})
        assert r_cal1.status_code == 200 and r_cal1.json()["estado"] == "ACREDITADO"
        # Recalificar extraordinario -> 409
        assert client.post(f"/api/extraordinarios/{ex_id}/calificar", headers=h_doc, json={"calificacion_extra": 3.0}).status_code == 409

        # Reinscripción concurrente real -> 1x200 + 4x409 (crea materias del 8° cuatri!)
        with ThreadPoolExecutor(max_workers=5) as pool:
            reins_codes = list(pool.map(lambda _: client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "UNI-2023-001"}).status_code, range(5)))
        assert sorted(reins_codes) == [200, 409, 409, 409, 409]
        r_bol8 = client.get("/api/comprobantes/boleta/UNI-2023-001?cuatrimestre=8", headers=h_diego)
        assert r_bol8.status_code == 200 and r_bol8.content.startswith(b"%PDF-")


def test_r3_roles_docente_minimo_privilegio_y_servicio_social_expediente():
    from app import app

    with TestClient(app) as client:
        h_doc = _login(client, "docente", "Docente2026!")
        h_doc_b = _login(client, "docente_b", "Docente2026!")
        h_ctrl = _login(client, "control", "Control2026!")
        h_diego = _login(client, "UNI-2023-001", "1234")
        h_sofia = _login(client, "UNI-2023-002", "5678")

        # Docente NO puede leer resumen financiero, becas, bajas, recibos, capturas, notificaciones, documentos ni credenciales -> 403
        for ruta in (
            "/api/alumnos",
            "/api/alumnos/UNI-2023-001/resumen",
            "/api/becas/UNI-2023-001",
            "/api/bajas/UNI-2023-001",
            "/api/expediente/documentos/UNI-2023-001",
            "/api/credenciales/UNI-2023-001",
            "/api/notificaciones/UNI-2023-001",
            "/api/capturas/UNI-2023-001",
            "/api/comprobantes/pago/UNI-2023-001/1",
            "/api/comprobantes/servicio-social/UNI-2023-001",
        ):
            assert client.get(ruta, headers=h_doc).status_code == 403, f"Docente accedió a {ruta}"
        assert client.post("/api/agentes/crew-auditoria", headers=h_doc, json={"matricula": "UNI-2023-001"}).status_code == 403

        # Docente SÍ ve su vista académica acotada; docente_b sin asignación recibe 403
        assert client.get("/api/docente/materias", headers=h_doc).status_code == 200
        assert client.get("/api/docente/alumnos/UNI-2023-001/academico", headers=h_doc).status_code == 200
        assert client.get("/api/docente/alumnos/UNI-2023-001/academico", headers=h_doc_b).status_code == 403
        assert (
            client.post(
                "/api/calificaciones/capturar",
                headers=h_doc_b,
                json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-701", "calificacion": 6.0},
            ).status_code
            == 403
        )

        # Servicio Social: evidencia obligatoria, límite semanal 40h y convenio obligatorio
        assert (
            client.post(
                "/api/servicio-social/actualizar",
                headers=h_ctrl,
                json={"matricula": "UNI-2023-002", "accion": "acreditar_horas", "horas_agregar": 40, "observaciones": "Sin imagen"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/servicio-social/actualizar",
                headers=h_sofia,
                json={"matricula": "UNI-2023-002", "accion": "reportar_horas", "horas_agregar": 40, "actividad": "Sin imagen adjunta"},
            ).status_code
            == 400
        )

        # Subir evidencia válida (PNG) y probar checklist inválido vs válido
        r_bad_ck = client.post(
            "/api/capturas/subir",
            data={"matricula": "UNI-2023-002", "tipo_documento": "Evidencia", "checklist_tipo": "TIPO_NO_EXISTE"},
            files={"archivo": ("bad.png", _png_bytes(), "image/png")},
            headers=h_sofia,
        )
        assert r_bad_ck.status_code == 400

        r_ev = client.post(
            "/api/capturas/subir",
            data={"matricula": "UNI-2023-002", "tipo_documento": "Evidencia Servicio Social", "notas": "Bitácora semanal"},
            files={"archivo": ("ev_ss.png", _png_bytes(), "image/png")},
            headers=h_sofia,
        )
        assert r_ev.status_code == 200
        ev_id = r_ev.json()["id"]
        uploaded = PROJECT_ROOT / "capturas_uni" / r_ev.json()["nombre_archivo"]
        if uploaded.exists():
            uploaded.unlink()

        # Exceso > 40 h semanales -> 400
        assert (
            client.post(
                "/api/servicio-social/actualizar",
                headers=h_sofia,
                json={"matricula": "UNI-2023-002", "accion": "reportar_horas", "horas_agregar": 60, "actividad": "Exceso semanal", "evidencia_id": ev_id},
            ).status_code
            == 400
        )

        # Alumno nuevo sin convenio no puede liberar SS aunque acredite con evidencia
        client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R3-CONV-01", "nombre": "Prueba Convenio", "carrera": "ISC", "cuatrimestre_actual": 1})
        assert (
            client.post(
                "/api/servicio-social/actualizar",
                headers=h_ctrl,
                json={"matricula": "R3-CONV-01", "accion": "liberar"},
            ).status_code
            == 409
        )

        # Expediente documental: no se puede aprobar documento sin captura_id -> 409
        docs_diego = client.get("/api/expediente/documentos/UNI-2023-001", headers=h_ctrl).json()["documentos"]
        doc_sin_cap = next(d for d in docs_diego if d["captura_id"] is None and d["estado"] != "APROBADO")
        assert (
            client.post(
                f"/api/expediente/documentos/{doc_sin_cap['id']}/revisar",
                headers=h_ctrl,
                json={"estado": "APROBADO", "observaciones": "Intento sin archivo"},
            ).status_code
            == 409
        )


def test_r3_system_info_rate_limit_validaciones_csv_y_titulacion():
    from app import app

    with TestClient(app) as client:
        # 1. /api/system-info requiere auth
        assert client.get("/api/system-info").status_code == 401
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        h_sofia = _login(client, "UNI-2023-002", "5678")
        assert client.get("/api/system-info", headers=h_ctrl).status_code == 200

        # 2. Rate-limit de login tras 5 intentos fallidos -> 429
        for _ in range(4):
            assert client.post("/api/auth/login", json={"usuario": "UNI-2023-001", "password": "0000"}).status_code == 401
        assert client.post("/api/auth/login", json={"usuario": "UNI-2023-001", "password": "0000"}).status_code == 429
        assert client.post("/api/auth/login", json={"usuario": "UNI-2023-001", "password": "1234"}).status_code == 429

        # 3. ValueError HTML / emoji devuelve 400 (nunca 500) y fecha futura / vigencia inválida devuelven 400
        assert (
            client.post(
                "/api/becas/solicitar",
                headers=h_sofia,
                json={"matricula": "UNI-2023-002", "tipo_beca": "EXCELENCIA_ACADEMICA", "porcentaje_solicitado": 20, "motivo": "<script>x</script>"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/bajas/solicitar",
                headers=h_sofia,
                json={"matricula": "UNI-2023-002", "tipo_baja": "BAJA_TEMPORAL", "motivo": "Motivo <b>html</b>"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/db/alumnos/crear",
                headers=h_ctrl,
                json={"matricula": "R3-EMO-01", "nombre": "Ñoño 😈", "carrera": "ISC", "cuatrimestre_actual": 1},
            ).status_code
            == 400
        )
        cred_id = client.post("/api/credenciales/solicitar", headers=h_sofia, json={"matricula": "UNI-2023-002", "tipo_solicitud": "NUEVA", "motivo": "Trámite"}).json()["id"]
        assert client.post(f"/api/credenciales/{cred_id}/estado", headers=h_ctrl, json={"estado": "ENTREGADA", "vigencia": "no-es-fecha"}).status_code == 400
        assert client.post("/api/cortes-caja/generar", headers=h_fin, json={"fecha_corte": "2030-01-01"}).status_code == 400

        # 4. CSV Formula Injection escape
        assert client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R3-CSV-01", "nombre": "=1+1", "carrera": "ISC", "cuatrimestre_actual": 1}).status_code == 200
        r_csv = client.get("/api/reportes/adeudos?formato=csv", headers=h_fin)
        assert r_csv.status_code == 200 and "'=1+1" in r_csv.text

        # 5. Titulación: default solo_consultar=True (no ejecuta), y al ejecutar con requisitos pasa a TITULADO
        r_ev_s = client.post(
            "/api/capturas/subir",
            data={"matricula": "UNI-2023-002", "tipo_documento": "Evidencia Servicio Social"},
            files={"archivo": ("ss_sofia.png", _png_bytes(), "image/png")},
            headers=h_sofia,
        )
        ev_s_id = r_ev_s.json()["id"]
        up_s = PROJECT_ROOT / "capturas_uni" / r_ev_s.json()["nombre_archivo"]
        if up_s.exists():
            up_s.unlink()

        assert client.post("/api/pagos/spei", headers=h_sofia, json={"matricula": "UNI-2023-002", "cuatrimestre": 9, "monto": 3200.0, "clave_rastreo_cep": "CEP-R3-TIT-SOFIA"}).status_code == 200
        assert (
            client.post(
                "/api/servicio-social/actualizar",
                headers=h_sofia,
                json={"matricula": "UNI-2023-002", "accion": "reportar_horas", "horas_agregar": 40, "actividad": "Cierre de bitácoras finales", "evidencia_id": ev_s_id},
            ).status_code
            == 200
        )
        assert client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "UNI-2023-002", "accion": "acreditar_horas"}).status_code == 200
        assert client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "UNI-2023-002", "accion": "liberar"}).status_code == 200

        r_tit_def = client.post("/api/titulacion/ejecutar", headers=h_sofia, json={"matricula": "UNI-2023-002"})
        assert r_tit_def.status_code == 200
        assert r_tit_def.json()["solo_consultar"] is True
        assert r_tit_def.json()["ya_aprobada"] is False

        assert client.post("/api/titulacion/ejecutar", headers=h_sofia, json={"matricula": "UNI-2023-002", "solo_consultar": False}).status_code == 403

        r_tit_ok = client.post("/api/titulacion/ejecutar", headers=h_ctrl, json={"matricula": "UNI-2023-002", "solo_consultar": False})
        assert r_tit_ok.status_code == 200
        assert r_tit_ok.json()["estado"] == "TITULACION_APROBADA_SIN_COBRO_EXTRA"
        assert r_tit_ok.json()["estado_academico"] == "TITULADO"
