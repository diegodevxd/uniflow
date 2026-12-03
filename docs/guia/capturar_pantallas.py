#!/usr/bin/env python3
"""
Captura pantallas reales de UniFlow · Sistema Universitario (vista celular 390x844 y laptop 1366x768)
usando una instancia temporal aislada en el puerto 8001 (BD en /tmp) y Chromium headless vía CDP.
Nunca toca los puertos 8000/8010 ni la BD existente del proyecto.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pymupdf

ROOT_DIR = Path(__file__).resolve().parents[2]
CAPTURAS_DIR = Path(__file__).resolve().parent / "capturas"
CAP_PORT = int(os.getenv("CAP_PORT", "8012"))


class SimpleCDP:
    """Cliente mínimo RFC-6455 sobre socket TCP en stdlib para Chrome DevTools Protocol."""

    def __init__(self, ws_url: str) -> None:
        assert ws_url.startswith("ws://")
        rest = ws_url[len("ws://") :]
        host_port, path = rest.split("/", 1)
        host, port_s = host_port.split(":")
        self.sock = socket.create_connection((host, int(port_s)), timeout=20)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET /{path} HTTP/1.1\r\n"
            f"Host: {host_port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.msg_id = 0

    def _send_frame(self, text: str) -> None:
        payload = text.encode("utf-8")
        header = bytearray([0x81])
        n = len(payload)
        mask = os.urandom(4)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", n))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", n))
        header.extend(mask)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + masked)

    def _recv_exact(self, n: int) -> bytes:
        chunks = []
        rem = n
        while rem > 0:
            chunk = self.sock.recv(rem)
            if not chunk:
                raise ConnectionError("WebSocket cerrado")
            chunks.append(chunk)
            rem -= len(chunk)
        return b"".join(chunks)

    def _recv_frame(self) -> tuple[int, bytes]:
        b1, b2 = self._recv_exact(2)
        opcode = b1 & 0x0F
        masked = bool(b2 & 0x80)
        n = b2 & 0x7F
        if n == 126:
            n = struct.unpack("!H", self._recv_exact(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self._recv_exact(8))[0]
        mask = self._recv_exact(4) if masked else b""
        data = self._recv_exact(n)
        if masked:
            data = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        return opcode, data

    def call(self, method: str, params: dict | None = None) -> dict:
        self.msg_id += 1
        target_id = self.msg_id
        self._send_frame(json.dumps({"id": target_id, "method": method, "params": params or {}}))
        while True:
            op, data = self._recv_frame()
            if op == 8:
                raise ConnectionError("WebSocket close")
            if op == 9:
                continue
            if op != 1:
                continue
            msg = json.loads(data.decode("utf-8"))
            if msg.get("id") == target_id:
                if "error" in msg:
                    raise RuntimeError(f"CDP error {method}: {msg['error']}")
                return msg.get("result", {})

    def close(self) -> None:
        self.sock.close()


def _wait_http(url: str, secs: float = 20.0) -> None:
    t0 = time.time()
    while time.time() - t0 < secs:
        try:
            with urllib.request.urlopen(url, timeout=2) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.25)
    raise RuntimeError(f"Timeout esperando {url}")


def _set_viewport(cdp: SimpleCDP, width: int, height: int, mobile: bool) -> None:
    cdp.call(
        "Emulation.setDeviceMetricsOverride",
        {
            "width": width,
            "height": height,
            "deviceScaleFactor": 2 if mobile else 1,
            "mobile": mobile,
        },
    )


def _eval_js(cdp: SimpleCDP, expr: str) -> object:
    res = cdp.call(
        "Runtime.evaluate",
        {"expression": expr, "awaitPromise": True, "returnByValue": True},
    )
    if "exceptionDetails" in res:
        raise RuntimeError(f"JS exception: {res['exceptionDetails']}")
    return res.get("result", {}).get("value")


def _screenshot(cdp: SimpleCDP, out_path: Path) -> None:
    res = cdp.call("Page.captureScreenshot", {"format": "png", "fromSurface": True})
    out_path.write_bytes(base64.b64decode(res["data"]))


def _api_req(path: str, method: str = "GET", payload: dict | None = None, token: str | None = None) -> bytes:
    headers = {}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode("utf-8")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(f"http://127.0.0.1:{CAP_PORT}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=15) as r:
        return r.read()


def _api_login(usuario: str, password: str) -> str:
    return json.loads(_api_req("/api/auth/login", "POST", {"usuario": usuario, "password": password}).decode())["token"]


def _login_ui(cdp: SimpleCDP, usuario: str, password: str) -> None:
    _eval_js(
        cdp,
        f"""
        (async () => {{
          document.getElementById('login-usuario').value = {json.dumps(usuario)};
          document.getElementById('login-password').value = {json.dumps(password)};
          document.getElementById('form-login').dispatchEvent(new Event('submit', {{ cancelable: true, bubbles: true }}));
          for (let i = 0; i < 40; i++) {{
            const shell = document.getElementById('app-wrapper');
            if (shell && getComputedStyle(shell).display !== 'none') return true;
            await new Promise(r => setTimeout(r, 150));
          }}
          return false;
        }})()
        """,
    )
    time.sleep(0.9)


def _logout_ui(cdp: SimpleCDP) -> None:
    _eval_js(
        cdp,
        """
        (async () => {
          const closeM = document.getElementById('btn-cerrar-modal');
          if (closeM) closeM.click();
          const out = document.getElementById('btn-logout-top') || document.getElementById('btn-logout-bar');
          if (out) out.click();
          await new Promise(r => setTimeout(r, 350));
          sessionStorage.clear();
          return true;
        })()
        """,
    )
    cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{CAP_PORT}/"})
    time.sleep(0.8)


def _open_view_js(cdp: SimpleCDP, view_id: str) -> None:
    _eval_js(
        cdp,
        f"""
        (async () => {{
          const sheetBtn = document.querySelector('.bnav-sheet-item[data-sheet-nav="{view_id}"]');
          const bnavBtn = document.querySelector('.bnav-btn[data-view="{view_id}"]');
          const irBtn = document.querySelector('[data-ir-vista="{view_id}"]');
          const dlBtn = document.querySelector('.drawer-link[data-nav="{view_id}"]');
          const el = bnavBtn || irBtn || sheetBtn || dlBtn;
          if (el) el.click();
          await new Promise(r => setTimeout(r, 700));
          return true;
        }})()
        """,
    )


def main() -> None:
    CAPTURAS_DIR.mkdir(parents=True, exist_ok=True)
    # Limpiar capturas PNG anteriores de versiones previas para no dejar huérfanas
    for old_png in CAPTURAS_DIR.glob("*.png"):
        if not old_png.name.startswith("diag_"):
            old_png.unlink(missing_ok=True)

    tmp_db = Path("/tmp/uf_guia_cap.db")
    tmp_comp = Path("/tmp/uf_guia_cap_comp")
    tmp_profile = Path("/tmp/uf_guia_chrome_profile")
    for p in (tmp_db, Path(str(tmp_db) + "-wal"), Path(str(tmp_db) + "-shm")):
        p.unlink(missing_ok=True)
    shutil.rmtree(tmp_comp, ignore_errors=True)
    shutil.rmtree(tmp_profile, ignore_errors=True)

    env = os.environ.copy()
    env["UNIFLOW_DB_PATH"] = str(tmp_db)
    env["UNIFLOW_COMPROBANTES_DIR"] = str(tmp_comp)

    srv_log = open("/tmp/uf_guia_srv.log", "w")
    uvicorn_bin = ROOT_DIR / ".venv/bin/uvicorn"
    if not uvicorn_bin.exists():
        uvicorn_bin = Path(sys.executable).with_name("uvicorn")
    srv = subprocess.Popen(
        [str(uvicorn_bin), "app:app", "--host", "127.0.0.1", "--port", str(CAP_PORT)],
        cwd=str(ROOT_DIR),
        env=env,
        stdout=srv_log,
        stderr=srv_log,
    )
    chrome_log = open("/tmp/uf_guia_chrome.log", "w")
    chrome = None
    cdp = None
    try:
        _wait_http(f"http://127.0.0.1:{CAP_PORT}/")
        chrome = subprocess.Popen(
            [
                "/usr/bin/chromium",
                "--headless",
                "--disable-gpu",
                "--no-sandbox",
                "--remote-debugging-port=9231",
                f"--user-data-dir={tmp_profile}",
                "about:blank",
            ],
            stdout=chrome_log,
            stderr=chrome_log,
        )
        _wait_http("http://127.0.0.1:9231/json")
        with urllib.request.urlopen("http://127.0.0.1:9231/json") as r:
            targets = json.loads(r.read().decode())
        page_ws = next(t["webSocketDebuggerUrl"] for t in targets if t["type"] == "page")

        cdp = SimpleCDP(page_ws)
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")

        # 1. Vista celular (390x844): login
        _set_viewport(cdp, 390, 844, mobile=True)
        cdp.call("Page.navigate", {"url": f"http://127.0.0.1:{CAP_PORT}/"})
        time.sleep(1.2)
        _screenshot(cdp, CAPTURAS_DIR / "01_login_celular.png")

        # 2. Vista celular: alumno Alejandro (UNI-2023-001 / 1234) - Inicio con horario Hoy + menú 5 destinos
        _login_ui(cdp, "UNI-2023-001", "1234")
        _eval_js(cdp, "window.scrollTo(0, 180); new Promise(r => setTimeout(r, 350));")
        _screenshot(cdp, CAPTURAS_DIR / "02_alumno_celular_inicio_hoy.png")

        # 3. Alumno solicita constancia y abre Mis Trámites con línea de tiempo
        _eval_js(
            cdp,
            """
            (async () => {
              const mas = document.getElementById('btn-bnav-mas');
              if (mas) mas.click();
              await new Promise(r => setTimeout(r, 300));
              const tram = document.querySelector('.bnav-sheet-item[data-sheet-nav="view-tramites"]');
              if (tram) tram.click();
              await new Promise(r => setTimeout(r, 600));
              const btnNew = document.getElementById('btn-tramites-nueva-const');
              if (btnNew) btnNew.click();
              await new Promise(r => setTimeout(r, 350));
              const btnEmit = document.getElementById('btn-emitir-const');
              if (btnEmit) btnEmit.click();
              for (let i = 0; i < 30; i++) {
                const ov = document.getElementById('uni-modal-overlay');
                if (!ov || !ov.classList.contains('open')) break;
                await new Promise(r => setTimeout(r, 150));
              }
              await new Promise(r => setTimeout(r, 600));
              const banner = document.getElementById('global-action-banner');
              if (banner) banner.style.display = 'none';
              window.scrollTo(0, 0);
              return true;
            })()
            """,
        )
        _screenshot(cdp, CAPTURAS_DIR / "03_alumno_celular_tramites.png")
        _logout_ui(cdp)

        # 4. Vista laptop (1366x768): Control Escolar - Bandeja de Pendientes
        _set_viewport(cdp, 1366, 768, mobile=False)
        _login_ui(cdp, "control", "Control2026!")
        _open_view_js(cdp, "view-bandeja")
        _eval_js(
            cdp,
            """
            (async () => {
              const b = document.getElementById('global-action-banner');
              if (b) b.style.display = 'none';
              const w = document.getElementById('app-wrapper');
              if (w) w.scrollTop = 240;
              await new Promise(r => setTimeout(r, 400));
            })()
            """,
        )
        _screenshot(cdp, CAPTURAS_DIR / "06_personal_laptop_bandeja_control.png")

        # Aprobar constancia de Alejandro para enviarla a firma de Rectoría (con diálogo confirmación)
        _eval_js(
            cdp,
            """
            (async () => {
              const btn = document.querySelector('.btn-bandeja-act[data-act="aprobar_constancia"][data-mat="UNI-2023-001"]')
                || document.querySelector('.btn-bandeja-act[data-act="aprobar_constancia"]');
              if (btn) btn.click();
              await new Promise(r => setTimeout(r, 300));
              const dlg = document.getElementById('dlg-confirm-btn');
              if (dlg) dlg.click();
              await new Promise(r => setTimeout(r, 850));
              return true;
            })()
            """,
        )

        # 5. Laptop Control Escolar: Modal Registrar horas (Personal) sobre Alejandro
        _open_view_js(cdp, "view-constancias")
        _eval_js(
            cdp,
            """
            (async () => {
              const btn = document.getElementById('btn-ss-registrar');
              if (btn) {
                btn.scrollIntoView({ block: 'center' });
                btn.click();
              }
              await new Promise(r => setTimeout(r, 550));
              return true;
            })()
            """,
        )
        _screenshot(cdp, CAPTURAS_DIR / "07_personal_laptop_registrar_horas.png")
        _eval_js(
            cdp,
            """
            (async () => {
              const close = document.getElementById('btn-cerrar-modal');
              if (close) close.click();
              await new Promise(r => setTimeout(r, 300));
            })()
            """,
        )

        # 6. Laptop Control Escolar: Alta de alumno con NIP generado
        _open_view_js(cdp, "view-alta-alumno")
        _eval_js(
            cdp,
            """
            (async () => {
              document.getElementById('alta-matricula').value = 'UX-DEMO-01';
              document.getElementById('alta-nombre').value = 'María Fernanda López Ruiz';
              document.getElementById('alta-carrera').value = 'Lic. en Administración';
              document.getElementById('alta-cuatri').value = '1';
              document.getElementById('alta-plantel').value = 'Plantel Central';
              document.getElementById('alta-turno').value = 'MATUTINO';
              document.getElementById('alta-nip').value = 'AUTO';
              document.getElementById('form-alta-alumno').dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
              for (let i = 0; i < 30; i++) {
                const res = document.getElementById('alta-alumno-resultado');
                if (res && getComputedStyle(res).display !== 'none' && res.textContent.includes('NIP')) break;
                await new Promise(r => setTimeout(r, 200));
              }
              window.scrollTo(0, 0);
              return true;
            })()
            """,
        )
        _screenshot(cdp, CAPTURAS_DIR / "08_personal_laptop_alta_nip.png")
        _logout_ui(cdp)

        # 7. Laptop Rectoría: Bandeja exclusiva de firma electrónica
        _login_ui(cdp, "rectoria", "Rectoria2026!")
        _open_view_js(cdp, "view-bandeja")
        _eval_js(
            cdp,
            """
            (async () => {
              const b = document.getElementById('global-action-banner');
              if (b) b.style.display = 'none';
              document.querySelectorAll('.uni-content, #app-wrapper').forEach(el => el.scrollTop = 190);
              const firstBtn = document.querySelector('.btn-bandeja-act[data-act="firmar_constancia"]');
              if (firstBtn) firstBtn.scrollIntoView({ behavior: 'instant', block: 'end' });
              await new Promise(r => setTimeout(r, 500));
            })()
            """,
        )
        _screenshot(cdp, CAPTURAS_DIR / "09_personal_laptop_bandeja_rectoria.png")

        # Rectoría firma la constancia de Alejandro electrónicamente (confirmando diálogo) y renderizamos la 1.ª página del PDF real
        _eval_js(
            cdp,
            """
            (async () => {
              const btn = document.querySelector('.btn-bandeja-act[data-act="firmar_constancia"][data-mat="UNI-2023-001"]')
                || document.querySelector('.btn-bandeja-act[data-act="firmar_constancia"]');
              if (btn) btn.click();
              await new Promise(r => setTimeout(r, 350));
              const dlg = document.getElementById('dlg-confirm-btn');
              if (dlg) dlg.click();
              await new Promise(r => setTimeout(r, 1000));
              return true;
            })()
            """,
        )
        tok_al = _api_login("UNI-2023-001", "1234")
        res_al = json.loads(_api_req("/api/alumnos/UNI-2023-001/resumen", "GET", token=tok_al).decode())
        firmadas = [c for c in res_al.get("constancias", []) if c.get("estado") == "LISTA_PARA_DESCARGA"]
        cid = firmadas[0]["id"]
        pdf_bytes = _api_req(f"/api/comprobantes/constancia/UNI-2023-001?constancia_id={cid}", "GET", token=tok_al)
        pdf_doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        pix = pdf_doc[0].get_pixmap(dpi=170)
        pix.save(str(CAPTURAS_DIR / "10_pdf_constancia_firmada_p1.png"))
        pdf_doc.close()
        _logout_ui(cdp)

        # 8. Laptop Finanzas: Cobrar en caja + Corte del día
        _login_ui(cdp, "finanzas", "Finanzas2026!")
        _open_view_js(cdp, "view-caja")
        _eval_js(
            cdp,
            """
            (async () => {
              const sel = document.getElementById('caja-alumno');
              if (sel) {
                sel.value = 'UNI-2023-001';
                sel.dispatchEvent(new Event('change', { bubbles: true }));
              }
              await new Promise(r => setTimeout(r, 600));
              const met = document.getElementById('caja-metodo');
              if (met) met.value = 'EFECTIVO';
              const btn = document.getElementById('btn-caja-cobrar');
              if (btn) btn.click();
              await new Promise(r => setTimeout(r, 350));
              const dlg = document.getElementById('dlg-confirm-btn');
              if (dlg) dlg.click();
              for (let i = 0; i < 30; i++) {
                const res = document.getElementById('caja-resultado');
                if (res && getComputedStyle(res).display !== 'none' && res.textContent.includes('CAJA-UNI')) break;
                await new Promise(r => setTimeout(r, 200));
              }
              const w = document.getElementById('app-wrapper');
              if (w) w.scrollTop = 260;
              await new Promise(r => setTimeout(r, 400));
              return true;
            })()
            """,
        )
        _screenshot(cdp, CAPTURAS_DIR / "11_personal_laptop_caja.png")

        _open_view_js(cdp, "view-corte")
        _eval_js(
            cdp,
            """
            (async () => {
              const b = document.getElementById('global-action-banner');
              if (b) b.style.display = 'none';
              const w = document.getElementById('app-wrapper');
              if (w) w.scrollTop = 0;
              await new Promise(r => setTimeout(r, 700));
            })()
            """,
        )
        _screenshot(cdp, CAPTURAS_DIR / "12_personal_laptop_corte.png")
        _logout_ui(cdp)

        # 9. Regreso a vista celular (390x844) como Alejandro: campana con aviso real y chat
        _set_viewport(cdp, 390, 844, mobile=True)
        _login_ui(cdp, "UNI-2023-001", "1234")
        _eval_js(
            cdp,
            """
            (async () => {
              const bell = document.getElementById('btn-notif-bell');
              if (bell) bell.click();
              await new Promise(r => setTimeout(r, 600));
              const nl = document.getElementById('notif-list');
              if (nl) nl.scrollIntoView({ behavior: 'instant', block: 'start' });
              await new Promise(r => setTimeout(r, 300));
              return true;
            })()
            """,
        )
        _screenshot(cdp, CAPTURAS_DIR / "04_alumno_celular_campana.png")

        # 10. Chat en celular con preguntas reales del flujo actual
        _eval_js(
            cdp,
            """
            (async () => {
              document.querySelectorAll('.uni-content, #app-wrapper, #view-notificaciones').forEach(el => { el.scrollTop = 0; });
              window.scrollTo(0, 0);
              const title = document.querySelector('#view-notificaciones .uni-section-title') || document.querySelector('.chat-card');
              if (title) title.scrollIntoView({ behavior: 'instant', block: 'start' });
              await new Promise(r => setTimeout(r, 300));
              const sendPrompt = async (txt) => {
                const inp = document.getElementById('input-chat');
                const form = document.getElementById('form-chat');
                const before = document.querySelectorAll('#chat-messages .bubble.assistant').length;
                inp.value = txt;
                form.dispatchEvent(new Event('submit', { cancelable: true, bubbles: true }));
                for (let i = 0; i < 80; i++) {
                  const sendBtn = document.getElementById('btn-send-chat');
                  const msgs = document.querySelectorAll('#chat-messages .bubble.assistant');
                  if (msgs.length > before && (!sendBtn || !sendBtn.disabled)) break;
                  await new Promise(r => setTimeout(r, 250));
                }
              };
              await sendPrompt('¿ya firmaron mi constancia?');
              await sendPrompt('¿qué me toca mañana?');
              const box = document.getElementById('chat-messages');
              if (box) box.scrollTop = box.scrollHeight;
              document.querySelectorAll('.uni-content, #app-wrapper, #view-notificaciones').forEach(el => { el.scrollTop = 0; });
              const chatCard = document.querySelector('.chat-card');
              if (chatCard) chatCard.scrollIntoView({ behavior: 'instant', block: 'center' });
              await new Promise(r => setTimeout(r, 350));
              return true;
            })()
            """,
        )
        _screenshot(cdp, CAPTURAS_DIR / "05_alumno_celular_chat.png")

        print("CAPTURAS OK:", sorted(p.name for p in CAPTURAS_DIR.glob("*.png")))
    finally:
        if cdp:
            cdp.close()
        if chrome:
            chrome.terminate()
            chrome.wait(timeout=5)
        srv.terminate()
        srv.wait(timeout=5)
        srv_log.close()
        chrome_log.close()
        for p in (tmp_db, Path(str(tmp_db) + "-wal"), Path(str(tmp_db) + "-shm"), Path("/tmp/uf_guia_srv.log"), Path("/tmp/uf_guia_chrome.log")):
            p.unlink(missing_ok=True)
        shutil.rmtree(tmp_comp, ignore_errors=True)
        shutil.rmtree(tmp_profile, ignore_errors=True)


if __name__ == "__main__":
    main()
