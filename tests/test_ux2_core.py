"""
tests/test_ux2_core.py — Pruebas de UX Ronda 2 (AGY Backend y Flujos).
"""

from __future__ import annotations

import io
import struct
import sys
import zlib
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _png_bytes() -> bytes:
    """Genera un PNG válido mínimo 4x4 sin dependencias externas."""
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
    raw = b"\x00" + b"\x1e\x3a\x8a" * 4
    idat = chunk(b"IDAT", zlib.compress(raw * 4))
    iend = chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + ihdr + idat + iend


@pytest.fixture(autouse=True)
def temp_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import app as app_mod

    db_file = tmp_path / "test_ux2.db"
    comp_dir = tmp_path / "comprobantes"
    cap_dir = tmp_path / "capturas"
    cap_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(db_file))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(comp_dir))
    monkeypatch.setattr(app_mod, "CAPTURAS_DIR", cap_dir)
    from database import reset_db

    reset_db()
    yield


def _login(client: TestClient, usuario: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"usuario": usuario, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_registrar_horas_personal_caso_diego_440_a_480_y_topes():
    from app import app

    with TestClient(app) as client:
        h_coord = _login(client, "coordinacion", "Coord2026!")
        h_alum = _login(client, "UNI-2023-001", "1234")

        # Alumno y otros roles no pueden usar registrar-personal -> 403
        assert (
            client.post(
                "/api/servicio-social/registrar-personal",
                headers=h_alum,
                data={"matricula": "UNI-2023-001", "horas": "40", "actividad": "Intento alumno"},
            ).status_code
            == 403
        )

        # Sin evidencia ni archivo -> 400 con causa + solución clara
        r_sin_ev = client.post(
            "/api/servicio-social/registrar-personal",
            headers=h_coord,
            data={"matricula": "UNI-2023-001", "horas": "40", "actividad": "Cierre de bitácora semanal"},
        )
        assert r_sin_ev.status_code == 400
        assert "Falta evidencia" in r_sin_ev.json()["detail"]

        # Exceso semanal >40h -> 400 explícito
        r_over = client.post(
            "/api/servicio-social/registrar-personal",
            headers=h_coord,
            data={"matricula": "UNI-2023-001", "horas": "50", "actividad": "Intento 50 horas semanales"},
            files={"archivo": ("bitacora_diego.png", io.BytesIO(_png_bytes()), "image/png")},
        )
        assert r_over.status_code == 400
        assert "40 h" in r_over.json()["detail"]

        # Caso Diego (440 -> 480 h) con archivo válido -> 200 VALIDADO directamente
        r_ok = client.post(
            "/api/servicio-social/registrar-personal",
            headers=h_coord,
            data={"matricula": "UNI-2023-001", "horas": "40", "actividad": "Última semana registrada por coordinación"},
            files={"archivo": ("bitacora_final.png", io.BytesIO(_png_bytes()), "image/png")},
        )
        assert r_ok.status_code == 200, r_ok.text
        d = r_ok.json()
        assert d["estado_reporte"] == "VALIDADO"
        assert d["horas_registradas"] == 40
        assert d["horas_validadas_totales"] == 480
        assert d["horas_pendientes"] == 0
        assert d["horas_faltantes"] == 0
        assert d["evidencia_url"].startswith("/capturas/")


def test_reingreso_desde_baja_temporal_caja_y_bandeja():
    from app import app

    with TestClient(app) as client:
        h_al = _login(client, "UNI-2024-003", "9012")
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # Autorizar baja temporal para Carlos
        b_sol = client.post("/api/bajas/solicitar", headers=h_al, json={"matricula": "UNI-2024-003", "tipo_baja": "BAJA_TEMPORAL", "motivo": "Suspensión laboral temporal"})
        assert b_sol.status_code == 200
        bid = b_sol.json()["id"]
        assert client.post(f"/api/bajas/{bid}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA", "observaciones": "Autorizada"}).status_code == 200

        # Prohibir segunda solicitud de baja temporal estando ya de baja temporal
        r_bdup = client.post("/api/bajas/solicitar", headers=h_al, json={"matricula": "UNI-2024-003", "tipo_baja": "BAJA_TEMPORAL", "motivo": "Otra baja"})
        assert r_bdup.status_code == 409

        # Solicitar reingreso (alumno) -> aparece en bandeja de Control Escolar
        r_reing = client.post("/api/reingresos/solicitar", headers=h_al, json={"matricula": "UNI-2024-003", "motivo": "Ya puedo continuar mis estudios"})
        assert r_reing.status_code == 200
        rid = r_reing.json()["id"]
        assert r_reing.json()["puede_reactivar_ahora"] is False

        band = client.get("/api/bandeja", headers=h_ctrl).json()
        assert any(it["categoria"] == "REINGRESO" and it["entidad_id"] == rid for it in band["pendientes"])

        # Autorizar con adeudo pendiente -> 409 claro
        assert client.post(f"/api/reingresos/{rid}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA"}).status_code == 409

        # Liquidar en Caja (permitido aun en BAJA_TEMPORAL) -> folio CAJA-UNI y PDF
        r_caja = client.post(
            "/api/caja/cobrar",
            headers=h_fin,
            json={"matricula": "UNI-2024-003", "cuatrimestre": 4, "metodo_pago": "EFECTIVO", "observaciones": "Pago para reingreso"},
        )
        assert r_caja.status_code == 200, r_caja.text
        assert r_caja.json()["folio_caja"].startswith("CAJA-UNI-")

        # Ahora Control autoriza reingreso -> ACTIVO y avanza al 5° cuatrimestre; doble clic es idempotente
        r_ok = client.post(
            f"/api/reingresos/{rid}/resolver",
            headers=h_ctrl,
            json={"decision": "AUTORIZADA", "observaciones": "Adeudo liquidado"},
        )
        assert r_ok.status_code == 200 and r_ok.json()["estado_academico_actual"] == "ACTIVO"
        assert r_ok.json()["nuevo_cuatrimestre"] == 5
        r_idem = client.post(f"/api/reingresos/{rid}/resolver", headers=h_ctrl, json={"decision": "AUTORIZADA"})
        assert r_idem.status_code == 200 and r_idem.json()["idempotente"] is True


def test_extraordinarios_solo_reprobadas_y_beca_porcentaje_real():
    from app import app

    with TestClient(app) as client:
        h_al = _login(client, "UNI-2023-001", "1234")
        h_doc = _login(client, "docente", "Docente2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")

        # Materias CURSANDO con 0.0 NO deben aparecer en materias_elegibles_extraordinario
        res = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_al).json()
        assert res["materias_elegibles_extraordinario"] == []
        r_exl = client.get("/api/extraordinarios/UNI-2023-001", headers=h_al).json()
        assert r_exl["materias_elegibles"] == []

        # Reprobar una materia -> ahora sí aparece en materias_elegibles
        assert (
            client.post(
                "/api/calificaciones/capturar",
                headers=h_doc,
                json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-702", "calificacion": 5.0},
            ).status_code
            == 200
        )
        res2 = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_al).json()
        assert [m["clave_materia"] for m in res2["materias_elegibles_extraordinario"]] == ["ISC-702"]

        # Beca aprobada 50% refleja beca_pct=50 y porcentaje_beca=50 (no 0%)
        rb = client.post(
            "/api/becas/solicitar",
            headers=h_al,
            json={"matricula": "UNI-2023-001", "tipo_beca": "SOCIOECONOMICA", "porcentaje_solicitado": 50, "motivo": "Apoyo socioeconómico"},
        )
        bid = rb.json()["id"]
        assert client.post(f"/api/becas/{bid}/dictaminar", headers=h_fin, json={"decision": "APROBADA", "porcentaje_aprobado": 50}).status_code == 200
        res3 = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_al).json()
        pago7 = next(p for p in res3["pagos"] if int(p["cuatrimestre"]) == 7)
        assert pago7["beca_pct"] == 50
        assert pago7["porcentaje_beca"] == 50
        assert pago7["beca_descuento_mxn"] == 1725.0


def test_migracion_legacy_emitida_digital_y_bandeja_completa_corte_hoy_y_nip():
    from app import app
    from database import get_connection, init_db

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        h_al = _login(client, "UNI-2023-001", "1234")

        # 1. Insertar fila legacy 'Emitida Digital' sin firmado_por -> init_db la migra a PENDIENTE_FIRMA y PDF da 409
        with get_connection() as conn:
            cur = conn.execute(
                "INSERT INTO constancias_solicitudes (matricula, fecha, titulo, costo, estado, folio, emisor) VALUES ('UNI-2023-001', '01/12/2026', 'CONSTANCIA DE ESTUDIOS DIGITAL', 0.0, 'Emitida Digital', 'CONST-UNI-LEGACY-1', 'control')"
            )
            leg_id = cur.lastrowid
        init_db()
        res_al = client.get("/api/alumnos/UNI-2023-001/resumen", headers=h_al).json()
        leg_row = next(c for c in res_al["constancias"] if c["id"] == leg_id)
        assert leg_row["estado"] == "PENDIENTE_FIRMA"
        assert client.get(f"/api/comprobantes/constancia/UNI-2023-001?constancia_id={leg_id}", headers=h_al).status_code == 409

        # 2. Notificaciones en /api/novedades funcionan para alumno sin error SQL
        nov_al = client.get("/api/novedades", headers=h_al)
        assert nov_al.status_code == 200 and "recientes" in nov_al.json()

        # 3. Corte de hoy en solo lectura y cobro en caja reflejado al instante
        corte0 = client.get("/api/cortes-caja/hoy", headers=h_fin).json()
        r_cobro = client.post(
            "/api/caja/cobrar",
            headers={**h_fin, "Idempotency-Key": "caja-test-idem-1"},
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "metodo_pago": "TARJETA"},
        )
        assert r_cobro.status_code == 200
        # Doble clic con Idempotency-Key devuelve el mismo folio
        r_cobro_dup = client.post(
            "/api/caja/cobrar",
            headers={**h_fin, "Idempotency-Key": "caja-test-idem-1"},
            json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "metodo_pago": "TARJETA"},
        )
        assert r_cobro_dup.status_code == 200 and r_cobro_dup.json()["idempotente"] is True
        assert r_cobro_dup.json()["folio_caja"] == r_cobro.json()["folio_caja"]

        corte1 = client.get("/api/cortes-caja/hoy", headers=h_fin).json()
        assert corte1["incluir_historico"] is False
        assert corte1["total_operaciones"] == corte0["total_operaciones"] + 1
        assert corte1["total_ingresos_mxn"] == pytest.approx(corte0["total_ingresos_mxn"] + 3450.0, abs=0.01)

        # 4. Alta de alumno genera NIP y editar/restablecer NIP funcionan + error 422 en español
        r_alta = client.post(
            "/api/db/alumnos/crear",
            headers=h_ctrl,
            json={"matricula": "UX2-ALTA-01", "nombre": "Ramón Prueba", "carrera": "ISC", "cuatrimestre_actual": 1, "generar_nip": True},
        )
        assert r_alta.status_code == 200 and len(r_alta.json()["nip_inicial"]) == 4
        assert client.post("/api/auth/login", json={"usuario": "UX2-ALTA-01", "password": r_alta.json()["nip_inicial"]}).status_code == 200
        assert client.post("/api/alumnos/UX2-ALTA-01/editar", headers=h_ctrl, json={"plantel": "Plantel Sur", "motivo": "Cambio de plantel"}).status_code == 200
        r_nip = client.post("/api/alumnos/UX2-ALTA-01/restablecer-nip", headers=h_ctrl, json={})
        assert r_nip.status_code == 200
        nuevo_nip = r_nip.json()["nip_temporal"]
        assert client.post("/api/auth/login", json={"usuario": "UX2-ALTA-01", "password": nuevo_nip}).status_code == 200

        # Error 422 en español claro
        r_bad = client.post("/api/alumnos/UX2-ALTA-01/restablecer-nip", headers=h_ctrl, json={"nuevo_nip": "12"})
        assert r_bad.status_code == 422
        assert "al menos 4 caracteres" in r_bad.json()["mensaje"]


def test_bandeja_unificada_documentos_titulacion_y_extraordinarios():
    from app import app

    with TestClient(app) as client:
        h_al = _login(client, "UNI-2023-001", "1234")
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        h_doc = _login(client, "docente", "Docente2026!")

        # 1. Subir documento de expediente -> aparece DOCUMENTO_EXPEDIENTE con evidencia_url en Control Escolar
        r_up = client.post(
            "/api/capturas/subir",
            headers=h_al,
            data={"matricula": "UNI-2023-001", "tipo_documento": "ACTA_NACIMIENTO", "checklist_tipo": "ACTA_NACIMIENTO"},
            files={"archivo": ("acta.png", io.BytesIO(_png_bytes()), "image/png")},
        )
        assert r_up.status_code == 200, r_up.text
        band_ctrl = client.get("/api/bandeja", headers=h_ctrl).json()
        doc_item = next(it for it in band_ctrl["pendientes"] if it["categoria"] == "DOCUMENTO_EXPEDIENTE" and it["matricula"] == "UNI-2023-001")
        assert doc_item["evidencia_url"].startswith("/capturas/")

        # Doble clic idempotente al revisar documento
        doc_id = doc_item["entidad_id"]
        assert client.post(f"/api/expediente/documentos/{doc_id}/revisar", headers=h_ctrl, json={"estado": "APROBADO"}).status_code == 200
        r_doc_idem = client.post(f"/api/expediente/documentos/{doc_id}/revisar", headers=h_ctrl, json={"estado": "APROBADO"})
        assert r_doc_idem.status_code == 200 and r_doc_idem.json()["idempotente"] is True

        # 2. Extraordinarios: SOLICITADO_PENDIENTE_PAGO -> Finanzas (EXTRAORDINARIO_PAGO); PROGRAMADO -> Docente (EXTRAORDINARIO_CALIFICAR)
        assert client.post("/api/calificaciones/capturar", headers=h_doc, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-702", "calificacion": 5.0}).status_code == 200
        r_ex = client.post("/api/extraordinarios/solicitar", headers=h_al, json={"matricula": "UNI-2023-001", "cuatrimestre": 7, "clave_materia": "ISC-702"})
        assert r_ex.status_code == 200
        ex_id = r_ex.json()["id"]

        band_fin = client.get("/api/bandeja", headers=h_fin).json()
        assert any(it["categoria"] == "EXTRAORDINARIO_PAGO" and it["entidad_id"] == ex_id for it in band_fin["pendientes"])

        assert client.post(
            f"/api/extraordinarios/{ex_id}/pagar",
            headers=h_fin,
            json={"monto": r_ex.json()["costo"], "clave_rastreo_cep": "CEP-EXTRA-01"},
        ).status_code == 200
        nov_doc = client.get("/api/novedades", headers=h_doc).json()
        assert nov_doc["por_categoria"].get("EXTRAORDINARIO_CALIFICAR", 0) >= 1
        band_doc = client.get("/api/bandeja", headers=h_doc).json()
        assert any(it["categoria"] == "EXTRAORDINARIO_CALIFICAR" and it["entidad_id"] == ex_id for it in band_doc["pendientes"])

        # 3. Alumna egresada (UNI-2023-002) completa adeudo + SS (40h) vía APIs UX2 y solicita titulación -> TITULACION en Control
        h_sofia = _login(client, "UNI-2023-002", "5678")
        # Con faltantes -> 409 explícito
        assert client.post("/api/titulacion/solicitar", headers=h_sofia, json={"matricula": "UNI-2023-002"}).status_code == 409
        res_sof = client.get("/api/alumnos/UNI-2023-002/resumen", headers=h_sofia).json()
        for p in res_sof["pagos"]:
            if p.get("estado") not in {"PAGADO_CONCILIADO", "CUBIERTO_POR_BECA"}:
                assert client.post(
                    "/api/caja/cobrar",
                    headers=h_fin,
                    json={"matricula": "UNI-2023-002", "cuatrimestre": int(p["cuatrimestre"]), "metodo_pago": "EFECTIVO"},
                ).status_code == 200
        assert (
            client.post(
                "/api/servicio-social/registrar-personal",
                headers=h_ctrl,
                data={"matricula": "UNI-2023-002", "horas": "40", "actividad": "Cierre SS de Sofía"},
                files={"archivo": ("ss_sofia.png", io.BytesIO(_png_bytes()), "image/png")},
            ).status_code
            == 200
        )
        assert client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "UNI-2023-002", "accion": "liberar"}).status_code == 200
        r_tit = client.post("/api/titulacion/solicitar", headers=h_sofia, json={"matricula": "UNI-2023-002"})
        assert r_tit.status_code == 200, r_tit.text
        band_ctrl2 = client.get("/api/bandeja", headers=h_ctrl).json()
        assert any(it["categoria"] == "TITULACION" and it["matricula"] == "UNI-2023-002" for it in band_ctrl2["pendientes"])
