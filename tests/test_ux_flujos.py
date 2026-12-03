"""
tests/test_ux_flujos.py — Pruebas de flujos de aprobación, rol Rectoría, bandeja, polling y usabilidad.
"""

from __future__ import annotations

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
    db_file = tmp_path / "test_ux.db"
    comp_dir = tmp_path / "comprobantes"
    monkeypatch.setenv("UNIFLOW_DB_PATH", str(db_file))
    monkeypatch.setenv("UNIFLOW_COMPROBANTES_DIR", str(comp_dir))
    from database import reset_db

    reset_db()
    yield


def _login(client: TestClient, usuario: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"usuario": usuario, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_rectoria_aislamiento_estricto_y_bandeja():
    from app import app

    with TestClient(app) as client:
        h_rect = _login(client, "rectoria", "Rectoria2026!")

        # Rectoría NO accede a pantallas/rutas de otros roles
        for method, path in (
            ("GET", "/api/alumnos"),
            ("GET", "/api/alumnos/UNI-2023-001/resumen"),
            ("GET", "/api/coordinacion/monitor"),
            ("GET", "/api/db/explorer"),
            ("GET", "/api/cortes-caja"),
            ("GET", "/api/docente/grupos"),
        ):
            assert client.request(method, path, headers=h_rect).status_code == 403

        assert client.post("/api/servicio-social/actualizar", headers=h_rect, json={"matricula": "UNI-2023-001", "accion": "acreditar_horas"}).status_code == 403
        assert client.post("/api/constancias/1/revisar", headers=h_rect, json={"decision": "APROBAR_PARA_FIRMA"}).status_code == 403

        # Rectoría SÍ consulta su bandeja y novedades y solo ve PENDIENTE_FIRMA
        b_rect = client.get("/api/bandeja", headers=h_rect)
        assert b_rect.status_code == 200
        data_b = b_rect.json()
        assert data_b["total_pendientes"] >= 1
        assert any(it["categoria"] == "CONSTANCIA_FIRMA" and it["matricula"] == "UNI-2023-002" for it in data_b["pendientes"])

        nov = client.get("/api/novedades", headers=h_rect)
        assert nov.status_code == 200 and "pendientes_total" in nov.json()


def test_flujo_completo_constancia_aprobacion_firma_y_rechazo():
    from app import app

    with TestClient(app) as client:
        h_al = _login(client, "UNI-2023-001", "1234")
        h_ctrl = _login(client, "control", "Control2026!")
        h_rect = _login(client, "rectoria", "Rectoria2026!")

        # 1. Alumno solicita constancia -> inicia en SOLICITADA y PDF bloqueado (409)
        r_sol = client.post("/api/constancias/solicitar", headers=h_al, json={"matricula": "UNI-2023-001", "tipo": "CONSTANCIA DE ESTUDIOS DIGITAL"})
        assert r_sol.status_code == 200
        cid = r_sol.json()["id"]
        folio = r_sol.json()["folio"]
        assert r_sol.json()["estado"] == "SOLICITADA"
        assert r_sol.json()["comprobante_pdf_url"] is None
        assert client.get(f"/api/comprobantes/constancia/UNI-2023-001?constancia_id={cid}", headers=h_al).status_code == 409

        # Rectoría no puede firmar antes de Control Escolar (409)
        assert client.post(f"/api/constancias/{cid}/firmar", headers=h_rect, json={"decision": "FIRMAR"}).status_code == 409

        # Alumno tampoco puede aprobar ni firmar (403)
        assert client.post(f"/api/constancias/{cid}/revisar", headers=h_al, json={"decision": "APROBAR_PARA_FIRMA"}).status_code == 403
        assert client.post(f"/api/constancias/{cid}/firmar", headers=h_al, json={"decision": "FIRMAR"}).status_code == 403

        # 2. Control Escolar marca EN_REVISION y luego APROBAR_PARA_FIRMA -> PENDIENTE_FIRMA
        assert client.post(f"/api/constancias/{cid}/revisar", headers=h_ctrl, json={"decision": "EN_REVISION"}).json()["constancia"]["estado"] == "EN_REVISION"
        r_ok_ctrl = client.post(f"/api/constancias/{cid}/revisar", headers=h_ctrl, json={"decision": "APROBAR_PARA_FIRMA", "observaciones": "Todo en orden"})
        assert r_ok_ctrl.status_code == 200 and r_ok_ctrl.json()["constancia"]["estado"] == "PENDIENTE_FIRMA"
        assert client.get(f"/api/comprobantes/constancia/UNI-2023-001?constancia_id={cid}", headers=h_al).status_code == 409

        # 3. Rectoría firma -> LISTA_PARA_DESCARGA + PDF con sello electrónico y QR
        r_firm = client.post(f"/api/constancias/{cid}/firmar", headers=h_rect, json={"decision": "FIRMAR"})
        assert r_firm.status_code == 200 and r_firm.json()["constancia"]["estado"] == "LISTA_PARA_DESCARGA"
        r_pdf = client.get(f"/api/comprobantes/constancia/UNI-2023-001?constancia_id={cid}", headers=h_al)
        assert r_pdf.status_code == 200 and r_pdf.content.startswith(b"%PDF-")
        txt_pdf = "\n".join(p.get_text() for p in pymupdf.open(stream=r_pdf.content, filetype="pdf"))
        assert "Firmado electrónicamente por Rectoría" in txt_pdf
        assert "Dra. Laura Méndez Ríos" in txt_pdf
        assert folio in txt_pdf
        assert client.get(f"/api/verificar/{folio}").status_code == 200

        # 4. Rechazo obligatorio con motivo -> RECHAZADA y PDF sigue bloqueado (409)
        r_sol2 = client.post("/api/constancias/solicitar", headers=h_al, json={"matricula": "UNI-2023-001", "tipo": "KÁRDEX DIGITAL CON CALIFICACIONES"})
        cid2 = r_sol2.json()["id"]
        assert client.post(f"/api/constancias/{cid2}/revisar", headers=h_ctrl, json={"decision": "RECHAZAR", "motivo": "no"}).status_code == 400
        r_rej = client.post(f"/api/constancias/{cid2}/revisar", headers=h_ctrl, json={"decision": "RECHAZAR", "motivo": "Falta fotografía en expediente"})
        assert r_rej.status_code == 200 and r_rej.json()["constancia"]["estado"] == "RECHAZADA"
        assert r_rej.json()["constancia"]["motivo_rechazo"] == "Falta fotografía en expediente"
        assert client.get(f"/api/comprobantes/constancia/UNI-2023-001?constancia_id={cid2}", headers=h_al).status_code == 409


def test_bandejas_semilla_busqueda_novedades_y_servicio_social_claro():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")
        h_fin = _login(client, "finanzas", "Finanzas2026!")
        h_rect = _login(client, "rectoria", "Rectoria2026!")
        h_al = _login(client, "UNI-2023-001", "1234")

        # Semilla en todas las bandejas: Control (constancia SOLICITADA + SS pendiente Lucía), Finanzas (beca Carlos), Rectoría (constancia Sofía)
        b_ctrl = client.get("/api/bandeja", headers=h_ctrl).json()
        cats_ctrl = {x["categoria"] for x in b_ctrl["pendientes"]}
        assert "CONSTANCIA_REVISION" in cats_ctrl
        assert "SERVICIO_SOCIAL" in cats_ctrl

        b_fin = client.get("/api/bandeja", headers=h_fin).json()
        assert any(x["categoria"] == "BECA" and x["matricula"] == "UNI-2024-003" for x in b_fin["pendientes"])

        # Búsqueda por nombre/matrícula en bandeja
        b_busq = client.get("/api/bandeja?q=Lucía", headers=h_ctrl).json()
        assert b_busq["total_pendientes"] >= 1
        assert all("UNI-2025-005" in it["matricula"] or "Lucía" in it["alumno_nombre"] for it in b_busq["pendientes"])

        # Validar SS de Diego cuando tiene 0 pendientes da mensaje claro
        r_val_0 = client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "UNI-2023-001", "accion": "acreditar_horas"})
        assert r_val_0.status_code == 400
        assert "0 horas pendientes" in r_val_0.json()["detail"]

        # Validar SS pendiente de Lucía (24 h con evidencia sembrada)
        r_val_luc = client.post("/api/servicio-social/actualizar", headers=h_ctrl, json={"matricula": "UNI-2025-005", "accion": "acreditar_horas", "horas_agregar": 24})
        assert r_val_luc.status_code == 200
        assert r_val_luc.json()["servicio_social"]["horas_acumuladas"] == 344

        # Novedades por rol con parámetro `desde`
        n0 = client.get("/api/novedades", headers=h_rect).json()
        client.post("/api/constancias/solicitar", headers=h_al, json={"matricula": "UNI-2023-001", "tipo": "CONSTANCIA DE ESTUDIOS DIGITAL"})
        n_ctrl = client.get(f"/api/novedades?desde={n0['servidor_ts']}", headers=h_ctrl).json()
        assert n_ctrl["pendientes_total"] >= 1

        # UI accesible y polling sin leaks de acrónimo antiguo
        index_txt = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
        app_js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
        styles = (PROJECT_ROOT / "static" / "styles.css").read_text(encoding="utf-8")
        assert 'id="view-bandeja"' in index_txt and 'id="view-tramites"' in index_txt
        assert "visibilitychange" in app_js and "/api/novedades" in app_js and "isRectoria()" in app_js
        assert "font-size: 16px;" in styles and "min-height: 44px;" in styles
