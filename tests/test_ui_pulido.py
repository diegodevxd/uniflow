"""
tests/test_ui_pulido.py — Verificaciones del pulido visual y chat multiagente.
"""

from __future__ import annotations

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
STATIC = PROJECT_ROOT / "static"
INDEX = (STATIC / "index.html").read_text(encoding="utf-8")
APP_JS = (STATIC / "app.js").read_text(encoding="utf-8")
STYLES = (STATIC / "styles.css").read_text(encoding="utf-8")


def test_sin_emojis_en_ui_estatica():
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\u23CE\u21BB\u21BA\u2300-\u23FF]")
    for nombre, contenido in (("index.html", INDEX), ("app.js", APP_JS), ("styles.css", STYLES)):
        matches = emoji_re.findall(contenido)
        assert not matches, f"Se encontraron emojis en {nombre}: {matches}"


def test_iconos_svg_estilo_lucide_locales():
    assert 'stroke-width="1.75"' in INDEX
    assert '<symbol id="icon-bell"' in INDEX
    assert '<symbol id="icon-shield-check"' in INDEX
    assert "function iconSvg(" in APP_JS


def test_login_atractivo_con_propuesta_y_sin_credenciales():
    assert "UniFlow" in INDEX
    assert "Servicios escolares con IA privada que no inventa datos" in INDEX
    assert "btn-toggle-login-pass" in INDEX
    assert "data-pass" not in INDEX


def test_layout_web_real_y_modo_movil_opcional():
    assert "body.web-mode .uni-drawer" in STYLES
    assert "grid-template-columns: 268px 1fr" in STYLES
    assert 'id="btn-vista-web"' in INDEX
    assert 'id="btn-vista-movil"' in INDEX
    assert "function setModoVisual(" in APP_JS


def test_chat_multiagente_tolerante_y_sse():
    assert "IA local · Bonsai · sin internet" in INDEX
    assert "crearBurbujaPensando" in APP_JS
    assert "intentarChatStream" in APP_JS
    assert "/api/chat/stream" in APP_JS
    assert "/api/agentes/chat" in APP_JS
    assert "¿Cómo lo resolví?" in APP_JS
    assert "chat-agent-chip" in APP_JS
    assert "chat-route-chip" in APP_JS
    assert "latencia_ms" in APP_JS


def test_sin_textos_simulador_en_ui():
    assert "Simulador Universitario" not in INDEX
    assert "Pasarela SPEI Simulada" not in APP_JS
    assert "Modo demostración" in INDEX
    assert "Modo demostración" in APP_JS


def test_paleta_taste_teal_on_paper_y_sin_azul_generico():
    assert 'data-type="software"' in INDEX
    assert "#06525c" in STYLES
    assert "#f7f9f8" in STYLES
    assert "#04272c" in STYLES
    manifest = (STATIC / "manifest.json").read_text(encoding="utf-8")
    assert '"#06525c"' in manifest
    for nombre, contenido in (("index.html", INDEX), ("styles.css", STYLES), ("app.js", APP_JS), ("manifest.json", manifest)):
        for prohibido in ("#1e3a8a", "#2563eb", "#5b21b6", "#1d4ed8"):
            assert prohibido not in contenido.lower(), f"Color legado {prohibido} encontrado en {nombre}"


def test_verificador_publico_qr_y_kpis_inicio():
    assert 'id="verificar-screen"' in INDEX
    assert 'id="btn-open-verificar"' in INDEX
    assert 'id="form-verificar"' in INDEX
    assert 'id="home-kpi-strip"' in INDEX
    assert "consultarFolioPublico" in APP_JS
    assert "/api/verificar/" in APP_JS
    assert "generarQrSvg" in APP_JS
    assert "renderHomeKpiStrip" in APP_JS


def test_reglas_estaticas_sw_v13_movil_y_sin_seed_fijo():
    sw = (STATIC / "sw.js").read_text(encoding="utf-8")
    manifest = (STATIC / "manifest.json").read_text(encoding="utf-8")
    assert '"v13"' in sw
    assert ".phone-shell" in STYLES and "overflow: clip" in STYLES
    assert "position: fixed" in STYLES and ".uni-content" in STYLES
    for nombre, contenido in (
        ("index.html", INDEX),
        ("app.js", APP_JS),
        ("styles.css", STYLES),
        ("sw.js", sw),
        ("manifest.json", manifest),
    ):
        lower = contenido.lower()
        for prohibido in ("UNI-2023-001", "alejandro cruz", "méndez ríos", "carlos mendoza", "epca"):
            assert prohibido not in lower, f"Dato fijo '{prohibido}' encontrado en {nombre}"
