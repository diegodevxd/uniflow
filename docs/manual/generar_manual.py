"""Genera el Manual de Usuario imprimible de UniFlow (tamaño carta).

Uso:    .venv/bin/python docs/manual/generar_manual.py
Salida: Manual_de_Usuario_UniFlow.pdf
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CAPTURAS = RAIZ / "docs" / "guia" / "capturas"
SALIDA = RAIZ / "Manual_de_Usuario_UniFlow.pdf"
HTML_TMP = Path(__file__).resolve().parent / "_manual.html"
TOTAL = 6


def img(nombre: str) -> str:
    return (CAPTURAS / nombre).resolve().as_uri()


def pie(n: int) -> str:
    return f'<div class="pie"><span>UniFlow · Sistema Universitario — Manual de usuario</span><span>Página {n} de {TOTAL}</span></div>'


HTML = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><title>Manual de usuario · UniFlow</title>
<style>
  @page {{ size: letter; margin: 0; }}
  :root {{ --navy:#1e3a8a; --navy2:#172554; --azul:#2563eb; --gris:#475569; --gris2:#64748b; --linea:#d7dfeb; --fondo:#f5f8fd; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; font-family:"Inter","Segoe UI","Helvetica Neue",Arial,sans-serif; color:#0f172a; font-size:10.2pt; line-height:1.45; }}
  .pagina {{ width:8.5in; height:11in; padding:0.55in 0.6in 0.5in; position:relative; page-break-after:always; overflow:hidden; }}
  .pagina:last-child {{ page-break-after:auto; }}
  .pie {{ position:absolute; bottom:0.3in; left:0.6in; right:0.6in; display:flex; justify-content:space-between; font-size:8pt; color:var(--gris2); border-top:1px solid var(--linea); padding-top:6px; }}
  h1,h2,h3 {{ margin:0; color:var(--navy2); }}
  h2 {{ font-size:15pt; padding-bottom:5px; border-bottom:2px solid var(--azul); margin:0 0 10px; }}
  h3 {{ font-size:11pt; margin:12px 0 4px; }}
  p {{ margin:0 0 7px; }}
  ol, ul {{ margin:2px 0 6px; padding-left:19px; }}
  li {{ margin-bottom:3px; }}
  .btn {{ font-weight:700; color:var(--navy); white-space:nowrap; }}
  .muted {{ color:var(--gris); }}
  .nota {{ border-left:3px solid var(--azul); background:var(--fondo); padding:7px 10px; font-size:9.2pt; margin:8px 0; }}
  table {{ width:100%; border-collapse:collapse; font-size:9.2pt; margin:4px 0 8px; }}
  th {{ background:var(--navy); color:#fff; text-align:left; padding:6px 8px; font-weight:600; }}
  td {{ padding:6px 8px; border-bottom:1px solid var(--linea); vertical-align:top; }}
  tr:nth-child(even) td {{ background:var(--fondo); }}
  code {{ font-family:"JetBrains Mono",Consolas,monospace; font-size:9pt; background:#eef2f7; padding:1px 4px; border-radius:3px; }}
  .fila {{ display:grid; gap:14px; align-items:start; }}
  .f2 {{ grid-template-columns:1.45fr 1fr; }}
  .f2b {{ grid-template-columns:1fr 1.25fr; }}
  .f3 {{ grid-template-columns:repeat(3,1fr); }}
  figure {{ margin:0; }}
  figure img {{ width:100%; border:1px solid var(--linea); border-radius:6px; display:block; }}
  figcaption {{ font-size:8.2pt; color:var(--gris); text-align:center; margin-top:3px; }}
  .portada {{ background:linear-gradient(135deg,var(--navy2),var(--navy) 60%,var(--azul)); color:#fff; margin:-0.55in -0.6in 18px; padding:0.6in 0.6in 24px; }}
  .portada .marca {{ font-size:9pt; letter-spacing:.08em; text-transform:uppercase; opacity:.9; font-weight:700; }}
  .portada h1 {{ color:#fff; font-size:28pt; margin:10px 0 6px; }}
  .portada p {{ font-size:11pt; opacity:.93; max-width:6.3in; margin:0; }}
  .indice {{ columns:2; column-gap:24px; font-size:9.6pt; margin:0; padding-left:18px; }}
</style></head><body>

<!-- 1 -->
<section class="pagina">
  <div class="portada">
    <div class="marca">UniFlow · Sistema Universitario</div>
    <h1>Manual de usuario</h1>
    <p>Portal de servicios escolares para alumnos y personal administrativo. Versión de demostración.</p>
  </div>

  <h3 style="margin-top:0">Contenido</h3>
  <ol class="indice">
    <li>Ingreso al sistema</li><li>Uso como alumno</li><li>Asistente y avisos</li>
    <li>Control Escolar</li><li>Finanzas y caja</li><li>Rectoría, Coordinación y Docente</li>
    <li>Problemas frecuentes</li><li>Cuentas de demostración</li>
  </ol>

  <h2 style="margin-top:16px">1. Ingreso al sistema</h2>
  <div class="fila f2">
    <div>
      <p>El sistema funciona desde el navegador de un celular o de una computadora. No es necesario instalar ninguna aplicación.</p>
      <ol>
        <li>Abra la dirección del sistema que le proporcionó la institución.</li>
        <li>Escriba su <b>matrícula</b> (alumnos) o su <b>usuario</b> (personal).</li>
        <li>Escriba su <b>NIP</b> o <b>contraseña</b> y presione <span class="btn">Entrar al Portal</span>.</li>
      </ol>
      <p>Cada persona ve únicamente las opciones de su rol. Un alumno solo puede consultar su propia información.</p>
      <h3>Usarlo como aplicación en el celular</h3>
      <p>En el navegador del celular, abra el menú y elija <b>Agregar a pantalla de inicio</b>. Se creará un ícono como el de cualquier aplicación.</p>
      <h3>Cerrar sesión</h3>
      <p>Presione <span class="btn">Salir</span> en la parte superior. Si la sesión expira, el sistema regresa a esta pantalla para ingresar de nuevo.</p>
      <div class="nota">El alumno recibe su NIP inicial en Control Escolar al momento de su alta.</div>
    </div>
    <figure><img src="{img('01_login_celular.png')}"><figcaption>Pantalla de ingreso en celular</figcaption></figure>
  </div>
  {pie(1)}
</section>

<!-- 2 -->
<section class="pagina">
  <h2>2. Uso como alumno</h2>
  <div class="fila f2">
    <div>
      <p>En el celular, el menú está en la parte inferior de la pantalla:</p>
      <table>
        <tr><th style="width:24%">Opción</th><th>Qué contiene</th></tr>
        <tr><td><b>Inicio</b></td><td>Horario del día. Abre en <i>Hoy</i>; use las pestañas Lu a Vi para ver otros días. Cada clase muestra hora, materia, aula y profesor.</td></tr>
        <tr><td><b>Boletas</b></td><td>Calificaciones por cuatrimestre y el botón <span class="btn">Descargar Boleta Oficial en PDF</span>.</td></tr>
        <tr><td><b>Pagos</b></td><td>Adeudo del cuatrimestre con beca y recargos aplicados, CLABE para pagar, historial y becas.</td></tr>
        <tr><td><b>Chat</b></td><td>Asistente de preguntas y avisos (ver sección 3).</td></tr>
        <tr><td><b>Más</b></td><td>Mis Trámites; Constancias, Evidencias y Titulación; Notificaciones.</td></tr>
      </table>
      <p class="muted">En computadora, las mismas opciones aparecen en el menú lateral (botón de tres líneas).</p>

      <h3>Pagar un cuatrimestre</h3>
      <ol>
        <li>Entre a <b>Pagos</b> y revise el monto pendiente.</li>
        <li>Realice la transferencia SPEI a la CLABE indicada.</li>
        <li>Registre el pago con la <b>clave de rastreo</b> que le da su banco.</li>
      </ol>
      <p>El pago queda conciliado y ya no se pide comprobante impreso. Si paga en ventanilla, recibirá un recibo con folio de caja.</p>
    </div>
    <figure><img src="{img('02_alumno_celular_inicio_hoy.png')}" style="max-height:4.1in;object-fit:cover;object-position:top"><figcaption>Inicio: horario del día</figcaption></figure>
  </div>

  <h3>Solicitar una constancia</h3>
  <div class="fila f2b">
    <figure><img src="{img('03_alumno_celular_tramites.png')}" style="max-height:3.0in;object-fit:cover;object-position:top"><figcaption>Mis Trámites con el avance de la solicitud</figcaption></figure>
    <div>
      <ol>
        <li>Abra <b>Más</b> y luego <b>Mis Trámites</b>.</li>
        <li>Presione <span class="btn">+ Pedir Constancia</span> y elija el tipo.</li>
        <li>Siga el avance en la línea de tiempo:<br><b>1. Solicitada</b> → <b>2. Control Escolar</b> → <b>3. Firma de Rectoría</b> → <b>4. Lista</b>.</li>
        <li>Cuando esté lista recibirá un aviso y podrá descargar el PDF.</li>
      </ol>
      <p>El documento solo se puede descargar después de la firma de Rectoría. Incluye un código QR para verificar que es auténtico.</p>
      <h3>Otros trámites</h3>
      <p>En <b>Más</b> → <b>Constancias, Evidencias y Titulación</b> se encuentran: servicio social (reporte de horas con evidencia), credencial, bajas y reingreso, exámenes extraordinarios y titulación.</p>
    </div>
  </div>
  {pie(2)}
</section>

<!-- 3 -->
<section class="pagina">
  <h2>3. Asistente y avisos</h2>
  <div class="fila f2">
    <div>
      <h3 style="margin-top:0">Avisos</h3>
      <p>La campana de la parte superior muestra cuántos avisos no se han leído. El sistema se actualiza solo cada pocos segundos; no es necesario recargar la página. Ejemplos de avisos: constancia lista, pago registrado, beca dictaminada, documento pendiente.</p>
      <p>Para marcar un aviso, presione <span class="btn">Marcar como leída</span>, o <span class="btn">Marcar todas como leídas</span>.</p>

      <h3>Asistente de chat</h3>
      <p>El asistente responde con los datos del alumno que tiene la sesión abierta. Algunos ejemplos de preguntas:</p>
      <ul>
        <li>¿Cuánto debo?</li>
        <li>¿Qué clases tengo mañana?</li>
        <li>¿Cuántas horas de servicio social llevo?</li>
        <li>¿Ya firmaron mi constancia?</li>
        <li>¿Qué me falta para titularme?</li>
      </ul>
      <p>El asistente <b>no modifica datos</b>. Si se le pide un pago o un trámite, indica en qué pantalla hacerlo y pide confirmación. Si el trámite no existe en el sistema, lo informa y sugiere acudir a ventanilla.</p>
      <div class="nota">El asistente solo da información del propio alumno. Las preguntas sobre otras personas son rechazadas.</div>
    </div>
    <div>
      <figure><img src="{img('04_alumno_celular_campana.png')}" style="max-height:3.6in;object-fit:cover;object-position:top"><figcaption>Lista de avisos</figcaption></figure>
      <figure style="margin-top:10px"><img src="{img('05_alumno_celular_chat.png')}" style="max-height:3.6in;object-fit:cover;object-position:top"><figcaption>Asistente de chat</figcaption></figure>
    </div>
  </div>
  {pie(3)}
</section>

<!-- 4 -->
<section class="pagina">
  <h2>4. Control Escolar</h2>
  <h3 style="margin-top:0">Bandeja de pendientes</h3>
  <p>Al ingresar se muestra la <b>Bandeja de Pendientes</b> con el número de solicitudes del día. Se puede filtrar por tipo (constancias, servicio social, bajas, credenciales) y buscar un alumno por nombre o matrícula. Cada tarjeta muestra el alumno, lo que solicita y desde cuándo.</p>
  <table>
    <tr><th style="width:32%">Botón</th><th>Resultado</th></tr>
    <tr><td><span class="btn">Aprobar y enviar a Rectoría</span></td><td>La constancia pasa a la bandeja de firmas de Rectoría.</td></tr>
    <tr><td><span class="btn">Marcar en revisión</span></td><td>Indica al alumno que su solicitud se está revisando.</td></tr>
    <tr><td><span class="btn">Rechazar</span></td><td>Pide un motivo obligatorio; el alumno lo ve en sus avisos.</td></tr>
    <tr><td><span class="btn">Ver expediente</span></td><td>Abre los datos completos del alumno.</td></tr>
  </table>
  <figure><img src="{img('06_personal_laptop_bandeja_control.png')}" style="max-height:2.5in;object-fit:cover;object-position:top"><figcaption>Bandeja de pendientes de Control Escolar</figcaption></figure>

  <div class="fila f2b" style="margin-top:10px">
    <div>
      <h3 style="margin-top:0">Registrar horas de servicio social</h3>
      <ol>
        <li>Abra el alumno y vaya a <b>Constancias, Evidencias y Titulación</b>.</li>
        <li>En Servicio Social presione <span class="btn">Registrar horas (Personal)</span>.</li>
        <li>Capture horas, actividad y <b>evidencia</b> (foto o PDF).</li>
      </ol>
      <p class="muted">Límites: 40 horas por reporte y 40 horas cada 7 días. Meta total: 480 horas.</p>
    </div>
    <div>
      <h3 style="margin-top:0">Dar de alta a un alumno</h3>
      <ol>
        <li>En el menú elija <b>Alta de alumno</b>.</li>
        <li>Llene matrícula, nombre, carrera, cuatrimestre, plantel y turno.</li>
        <li>Presione <span class="btn">Guardar alumno</span>.</li>
        <li>Entregue al alumno el <b>NIP inicial</b> que aparece en pantalla.</li>
      </ol>
    </div>
  </div>
  {pie(4)}
</section>

<!-- 5 -->
<section class="pagina">
  <h2>5. Finanzas y caja</h2>
  <div class="fila f2b">
    <div>
      <h3 style="margin-top:0">Cobrar en ventanilla</h3>
      <ol>
        <li>En el menú elija <b>Cobrar en caja</b>.</li>
        <li>Busque al alumno y revise su adeudo.</li>
        <li>Seleccione el concepto y la forma de pago.</li>
        <li>Presione <span class="btn">Registrar cobro y generar recibo</span>.</li>
      </ol>
      <p>Se genera un recibo PDF con folio de caja y el adeudo del alumno se actualiza en ese momento.</p>
      <h3>Corte del día</h3>
      <p>En <b>Corte del día</b> se muestra el total cobrado y el número de operaciones. El botón <span class="btn">Descargar CSV de ingresos de hoy</span> genera el archivo para hoja de cálculo.</p>
      <h3>Becas</h3>
      <p>Las solicitudes de beca llegan a la bandeja. Al aprobarlas se indica el porcentaje; el descuento se aplica al cargo del cuatrimestre.</p>
    </div>
    <div>
      <figure><img src="{img('11_personal_laptop_caja.png')}"><figcaption>Cobrar en caja</figcaption></figure>
      <figure style="margin-top:10px"><img src="{img('12_personal_laptop_corte.png')}"><figcaption>Corte del día</figcaption></figure>
    </div>
  </div>

  <h2 style="margin-top:18px">6. Rectoría, Coordinación y Docente</h2>
  <div class="fila f2b">
    <figure><img src="{img('09_personal_laptop_bandeja_rectoria.png')}"><figcaption>Bandeja de firmas de Rectoría</figcaption></figure>
    <div>
      <h3 style="margin-top:0">Rectoría: firmar constancias y actas</h3>
      <ol>
        <li>Al ingresar se abre la bandeja de firmas.</li>
        <li>Revise el documento y presione <span class="btn">Firmar electrónicamente</span>.</li>
        <li>Confirme. El alumno recibe el aviso y puede descargar el PDF firmado.</li>
      </ol>
      <p>Para rechazar, use <span class="btn">Rechazar</span> e indique el motivo.</p>
    </div>
  </div>
  {pie(5)}
</section>

<!-- 6 -->
<section class="pagina">
  <h3 style="margin-top:0">Coordinación</h3>
  <p>Ve el monitor general de alumnos (pagos, servicio social y titulación), la bitácora de actividad y la bandeja de todas las áreas. También puede usar el chat en modo ventanilla para consultas generales, por ejemplo: <i>“¿Qué alumnos de ISC tienen adeudo?”</i>.</p>
  <h3>Docente</h3>
  <p>Captura las calificaciones de sus propios grupos mientras el acta esté abierta. Una vez que Control Escolar cierra el acta, ya no se puede modificar.</p>
  <h3>Reiniciar la demostración</h3>
  <p>Coordinación, Control Escolar y Administrador tienen el botón <span class="btn">Reiniciar Demo</span> (barra superior en computadora; en celular, <b>Más</b> → <b>Reiniciar demo desde cero</b>). Borra todos los movimientos y regresa a los datos iniciales. Después pide iniciar sesión de nuevo.</p>

  <h2 style="margin-top:16px">7. Problemas frecuentes</h2>
  <table>
    <tr><th style="width:38%">Situación</th><th>Qué hacer</th></tr>
    <tr><td>Aparece “Tu sesión expiró”</td><td>Ingrese de nuevo con su usuario y contraseña.</td></tr>
    <tr><td>No veo un botón o una sección</td><td>La opción no corresponde a su rol. Verifique con qué usuario ingresó.</td></tr>
    <tr><td>No puedo descargar mi constancia</td><td>Aún no tiene firma de Rectoría. Revise el avance en Mis Trámites.</td></tr>
    <tr><td>No se registraron las horas de servicio social</td><td>Falta la evidencia o se superó el límite semanal. El mensaje en pantalla indica la causa.</td></tr>
    <tr><td>El celular muestra una versión anterior</td><td>Cierre la pestaña y abra de nuevo la dirección. Si lo agregó a la pantalla de inicio, quítelo y agréguelo otra vez.</td></tr>
    <tr><td>La información no cambia</td><td>Espere unos segundos o presione <span class="btn">Actualizar ahora</span>.</td></tr>
  </table>

  <h2 style="margin-top:16px">8. Cuentas de demostración</h2>
  <p>Las cuentas y claves de demostración (solo activas con <code>UNIFLOW_DEMO=1</code>) se documentan exclusivamente en <code>docs/DEMO_CREDENCIALES.md</code>. En producción deben desactivarse con <code>UNIFLOW_DEMO=0</code>.</p>
  <table>
    <tr><th>Rol</th><th>Usuario / Matrícula</th><th>Credencial</th></tr>
    <tr><td>Alumno (7.º cuatrimestre)</td><td><code>UNI-2023-001</code></td><td>Ver <code>docs/DEMO_CREDENCIALES.md</code></td></tr>
    <tr><td>Alumno (modalidad ejecutiva)</td><td><code>UNI-2024-003</code></td><td>Ver <code>docs/DEMO_CREDENCIALES.md</code></td></tr>
    <tr><td>Alumna titulada</td><td><code>UNI-2022-004</code></td><td>Ver <code>docs/DEMO_CREDENCIALES.md</code></td></tr>
    <tr><td>Control Escolar</td><td><code>control</code></td><td>Ver <code>docs/DEMO_CREDENCIALES.md</code></td></tr>
    <tr><td>Finanzas</td><td><code>finanzas</code></td><td>Ver <code>docs/DEMO_CREDENCIALES.md</code></td></tr>
    <tr><td>Rectoría</td><td><code>rectoria</code></td><td>Ver <code>docs/DEMO_CREDENCIALES.md</code></td></tr>
    <tr><td>Coordinación</td><td><code>coordinacion</code></td><td>Ver <code>docs/DEMO_CREDENCIALES.md</code></td></tr>
    <tr><td>Docente</td><td><code>docente</code></td><td>Ver <code>docs/DEMO_CREDENCIALES.md</code></td></tr>
  </table>
  <p class="muted" style="font-size:8.6pt">Datos ficticios para demostración. Autor: Alejandro Cruz Hernández — Ingeniería en Sistemas Computacionales.</p>
  {pie(6)}
</section>
</body></html>
"""


def main() -> None:
    chromium = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")
    if not chromium:
        raise SystemExit("No se encontró Chromium para generar el PDF.")
    HTML_TMP.write_text(HTML, encoding="utf-8")
    try:
        subprocess.run(
            [chromium, "--headless", "--disable-gpu", "--no-sandbox", "--no-pdf-header-footer",
             f"--print-to-pdf={SALIDA}", HTML_TMP.resolve().as_uri()],
            check=True, capture_output=True, timeout=60,
        )
    finally:
        HTML_TMP.unlink(missing_ok=True)
    print(f"PDF generado: {SALIDA}")


if __name__ == "__main__":
    main()
