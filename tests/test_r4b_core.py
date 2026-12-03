"""
tests/test_r4b_core.py — Suite de verificación R4b (grupos, aulas, horarios dinámicos, choques y UI `fuentes`).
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
    db_file = tmp_path / "test_r4b_core.db"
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


def test_r4b_tablas_dinamicas_y_reemplazo_horarios_hardcodeados():
    import database
    from app import app

    # No deben existir diccionarios estáticos hardcodeados de horarios
    assert not hasattr(database, "HORARIO_OFICIAL_ISC7A")
    assert not hasattr(database, "HORARIO_SOFIA_LCP9A")
    assert not hasattr(database, "HORARIO_CARLOS_LAD4A")

    with TestClient(app) as client:
        h_diego = _login(client, "UNI-2023-001", "1234")
        h_sofia = _login(client, "UNI-2023-002", "5678")
        h_carlos = _login(client, "UNI-2024-003", "9012")
        h_ctrl = _login(client, "control", "Control2026!")

        for hdr, mat, esperado_grp in (
            (h_diego, "UNI-2023-001", "ISC 7A"),
            (h_sofia, "UNI-2023-002", "LCP 9A"),
            (h_carlos, "UNI-2024-003", "LAD 4A"),
        ):
            r_hor = client.get(f"/api/horarios/{mat}", headers=hdr)
            assert r_hor.status_code == 200
            hor = r_hor.json()["horario"]
            assert hor is not None and hor["grupo"] == esperado_grp
            assert len(hor["bloques"]) >= 3
            assert database.HORARIOS_POR_ALUMNO.get(mat)["grupo"] == esperado_grp

        # Cambiar de turno/grupo a Carlos dinámicamente y verificar reflejo inmediato
        r_g = client.post(
            "/api/grupos",
            headers=h_ctrl,
            json={"clave_grupo": "LAD 4B", "carrera": "Lic. en Administración", "cuatrimestre": 4, "turno": "MATUTINO", "plantel": "PLANTEL INDEPENDENCIA", "cupo": 25},
        )
        assert r_g.status_code == 200
        gid_4b = r_g.json()["grupo"]["id"]
        aulas = client.get("/api/aulas", headers=h_ctrl).json()["aulas"]
        aula_id = next(a["id"] for a in aulas if a["clave"] == "I-103")
        assert (
            client.post(
                f"/api/grupos/{gid_4b}/horarios",
                headers=h_ctrl,
                json={
                    "clave_materia": "LAD-401",
                    "materia": "Gestión de Talento (Matutino)",
                    "docente_usuario": "prof_vega",
                    "profesor_nombre": "Mtra. Daniela Rosales",
                    "aula_id": aula_id,
                    "dia_semana": "Lu",
                    "hora_inicio": "08:00",
                    "hora_fin": "08:50",
                },
            ).status_code
            == 200
        )
        # Cambiar de turno/grupo a Carlos dinámicamente: sin autorización -> 409; con autorización explícita -> 200
        assert client.post(f"/api/grupos/{gid_4b}/asignar-alumno", headers=h_ctrl, json={"matricula": "UNI-2024-003"}).status_code == 409
        assert (
            client.post(
                f"/api/grupos/{gid_4b}/asignar-alumno",
                headers=h_ctrl,
                json={"matricula": "UNI-2024-003", "autorizar_cambio_turno": True, "motivo_cambio": "Cambio a turno matutino autorizado"},
            ).status_code
            == 200
        )
        assert client.get("/api/alumnos/UNI-2024-003/resumen", headers=h_carlos).json()["horario"]["grupo"] == "LAD 4B"
        assert database.HORARIOS_POR_ALUMNO.get("UNI-2024-003")["turno"] == "MATUTINO"


def test_r4b_choques_aula_docente_grupo_y_cupo():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")

        a1 = client.post("/api/aulas", headers=h_ctrl, json={"clave": "T-101", "nombre": "Aula T-101", "plantel": "Plantel Test", "capacidad": 30}).json()["aula"]["id"]
        a2 = client.post("/api/aulas", headers=h_ctrl, json={"clave": "T-102", "nombre": "Aula T-102", "plantel": "Plantel Test", "capacidad": 30}).json()["aula"]["id"]
        g1 = client.post("/api/grupos", headers=h_ctrl, json={"clave_grupo": "TST 1A", "carrera": "ISC", "cuatrimestre": 1, "turno": "MATUTINO", "plantel": "Plantel Test", "cupo": 1}).json()["grupo"]["id"]
        g2 = client.post("/api/grupos", headers=h_ctrl, json={"clave_grupo": "TST 1B", "carrera": "ISC", "cuatrimestre": 1, "turno": "MATUTINO", "plantel": "Plantel Test", "cupo": 10}).json()["grupo"]["id"]

        # Bloque base en TST 1A (Lu 08:00-08:50, T-101, prof_x)
        assert (
            client.post(
                f"/api/grupos/{g1}/horarios",
                headers=h_ctrl,
                json={"clave_materia": "TST-101", "materia": "Algoritmos", "docente_usuario": "prof_x", "profesor_nombre": "Prof X", "aula_id": a1, "dia_semana": "Lu", "hora_inicio": "08:00", "hora_fin": "08:50"},
            ).status_code
            == 200
        )
        # Choque dentro del mismo grupo (traslape 08:30-09:20) -> 409
        assert (
            client.post(
                f"/api/grupos/{g1}/horarios",
                headers=h_ctrl,
                json={"clave_materia": "TST-102", "materia": "Redes", "docente_usuario": "prof_y", "profesor_nombre": "Prof Y", "aula_id": a2, "dia_semana": "Lu", "hora_inicio": "08:30", "hora_fin": "09:20"},
            ).status_code
            == 409
        )
        # Choque de aula (distinto grupo y docente, misma aula T-101) -> 409
        assert (
            client.post(
                f"/api/grupos/{g2}/horarios",
                headers=h_ctrl,
                json={"clave_materia": "TST-103", "materia": "Física", "docente_usuario": "prof_y", "profesor_nombre": "Prof Y", "aula_id": a1, "dia_semana": "Lu", "hora_inicio": "08:00", "hora_fin": "08:50"},
            ).status_code
            == 409
        )
        # Choque de docente (distinto grupo y aula, mismo docente prof_x) -> 409
        assert (
            client.post(
                f"/api/grupos/{g2}/horarios",
                headers=h_ctrl,
                json={"clave_materia": "TST-104", "materia": "Cálculo", "docente_usuario": "prof_x", "profesor_nombre": "Prof X", "aula_id": a2, "dia_semana": "Lu", "hora_inicio": "08:00", "hora_fin": "08:50"},
            ).status_code
            == 409
        )

        # Validación de cupo (cupo=1 en TST 1A): 1° queda en TST 1A (cupo 1/1), 2° en TST 1B y no puede pasar a TST 1A (409)
        assert client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R4B-CUP-1", "nombre": "Cupo Uno", "carrera": "ISC", "cuatrimestre_actual": 1, "plantel": "Plantel Test", "turno": "MATUTINO"}).status_code == 200
        assert client.post("/api/db/alumnos/crear", headers=h_ctrl, json={"matricula": "R4B-CUP-2", "nombre": "Cupo Dos", "carrera": "ISC", "cuatrimestre_actual": 1, "plantel": "Plantel Test", "turno": "MATUTINO"}).status_code == 200
        assert client.post(f"/api/grupos/{g1}/asignar-alumno", headers=h_ctrl, json={"matricula": "R4B-CUP-1"}).status_code == 200
        assert client.post(f"/api/grupos/{g1}/asignar-alumno", headers=h_ctrl, json={"matricula": "R4B-CUP-2"}).status_code == 409


def test_r4b_alta_y_reinscripcion_asignan_grupo_y_horario_real():
    from app import app

    with TestClient(app) as client:
        h_ctrl = _login(client, "control", "Control2026!")

        r_new = client.post(
            "/api/db/alumnos/crear",
            headers=h_ctrl,
            json={"matricula": "R4B-NEW-01", "nombre": "Alumno Horario Vivo", "carrera": "Ingeniería en Sistemas Computacionales", "cuatrimestre_actual": 1, "plantel": "Plantel Central"},
        )
        assert r_new.status_code == 200
        assert r_new.json()["grupo_asignado"].startswith("ISC 1")

        h_al = _login(client, "R4B-NEW-01", "1234")
        res1 = client.get("/api/alumnos/R4B-NEW-01/resumen", headers=h_al).json()
        assert res1["horario"] is not None
        assert len(res1["horario"]["bloques"]) > 0
        assert len(res1["boletas"]) == 4
        assert all(b["estado"] == "CURSANDO" and float(b["calificacion"]) == 0.0 for b in res1["boletas"])
        assert res1["alumno"]["creditos_aprobados"] == 0

        # Calificar 1°, cerrar acta, pagar y reinscribir a 2° -> cambia grupo y horario al 2° cuatrimestre y se refleja en Boleta PDF
        for m in res1["boletas"]:
            assert client.post(
                "/api/calificaciones/capturar",
                headers=h_ctrl,
                json={"matricula": "R4B-NEW-01", "cuatrimestre": 1, "clave_materia": m["clave_materia"], "calificacion": 9.0},
            ).status_code == 200
        assert client.post("/api/actas/cerrar", headers=h_ctrl, json={"matricula": "R4B-NEW-01", "cuatrimestre": 1}).status_code == 200
        assert client.post("/api/pagos/spei", headers=h_al, json={"matricula": "R4B-NEW-01", "cuatrimestre": 1, "monto": 3400.0, "clave_rastreo_cep": "CEP-R4B-NEW-01"}).status_code == 200
        r_reins = client.post("/api/reinscripcion", headers=h_ctrl, json={"matricula": "R4B-NEW-01"})
        assert r_reins.status_code == 200
        grp_2 = r_reins.json()["grupo_asignado"]
        assert grp_2.startswith("ISC 2")
        res2 = client.get("/api/alumnos/R4B-NEW-01/resumen", headers=h_al).json()
        assert res2["horario"]["grupo"] == grp_2
        assert res2["horario"]["cuatrimestre"] == 2

        r_pdf = client.get("/api/comprobantes/boleta/R4B-NEW-01?cuatrimestre=2", headers=h_al)
        assert r_pdf.status_code == 200
        pdf_txt = "\n".join(p.get_text() for p in pymupdf.open(stream=r_pdf.content, filetype="pdf"))
        assert grp_2 in pdf_txt


def test_r4b_rbac_grupos_docente_y_ui_chat_fuentes():
    from app import app

    with TestClient(app) as client:
        h_diego = _login(client, "UNI-2023-001", "1234")
        h_doc = _login(client, "docente", "Docente2026!")
        h_doc_b = _login(client, "docente_b", "Docente2026!")
        h_ctrl = _login(client, "control", "Control2026!")

        # Alumno bloqueado en gestión y en horarios de terceros -> 403
        assert client.get("/api/grupos", headers=h_diego).status_code == 403
        assert client.post("/api/grupos", headers=h_diego, json={"clave_grupo": "X 1A", "carrera": "ISC", "cuatrimestre": 1}).status_code == 403
        assert client.post("/api/aulas", headers=h_diego, json={"clave": "X-1", "nombre": "Aula X", "plantel": "Plantel"}).status_code == 403
        assert client.get("/api/horarios/UNI-2023-002", headers=h_diego).status_code == 403
        assert client.get("/api/docente/grupos", headers=h_diego).status_code == 403

        # Docente bloqueado en escrituras de control -> 403; ve solo sus grupos en /api/docente/grupos
        assert client.post("/api/grupos", headers=h_doc, json={"clave_grupo": "X 1A", "carrera": "ISC", "cuatrimestre": 1}).status_code == 403
        assert client.post("/api/grupos/1/asignar-alumno", headers=h_doc, json={"matricula": "UNI-2023-001"}).status_code == 403
        r_dg = client.get("/api/docente/grupos", headers=h_doc)
        assert r_dg.status_code == 200
        assert any(g["clave_grupo"] == "ISC 7A" for g in r_dg.json()["grupos"])
        assert client.get("/api/docente/grupos", headers=h_doc_b).json()["grupos"] == []
        assert client.get("/api/horarios/UNI-2023-001", headers=h_doc_b).status_code == 403
        assert client.get("/api/grupos", headers=h_ctrl).status_code == 200

    # Verificación estática mínima de UI (horarios dinámicos, panel control, fuentes chat)
    app_js = (PROJECT_ROOT / "static" / "app.js").read_text(encoding="utf-8")
    index_html = (PROJECT_ROOT / "static" / "index.html").read_text(encoding="utf-8")
    assert "control-grupos-card" in index_html and "docente-grupos-card" in index_html
    assert "/api/grupos" in app_js and "/api/docente/grupos" in app_js
    assert "res.fuentes" in app_js and "Fuente: " in app_js and "chat-fuentes" in app_js
