"""Genera la propuesta comercial (resumen ejecutivo) imprimible de UniFlow.

Uso:  .venv/bin/python docs/propuesta/generar_propuesta.py
Salida: Propuesta_Comercial_UniFlow.pdf (tamaño carta, 4 páginas)
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CAPTURAS = RAIZ / "docs" / "guia" / "capturas"
SALIDA = RAIZ / "Propuesta_Comercial_UniFlow.pdf"
HTML_TMP = Path(__file__).resolve().parent / "_propuesta.html"


def img(nombre: str) -> str:
    return (CAPTURAS / nombre).resolve().as_uri()


HTML = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<title>Propuesta Comercial · UniFlow</title>
<style>
  @page {{ size: letter; margin: 0; }}
  :root {{
    --navy: #1e3a8a; --navy2: #172554; --azul: #2563eb; --cielo: #e0ecff;
    --gris: #475569; --gris2: #64748b; --linea: #dbe3ef; --verde: #15803d; --fondo: #f5f8fd;
  }}
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; font-family: "Inter", "Segoe UI", "Helvetica Neue", Arial, sans-serif; color: #0f172a; font-size: 10.4pt; line-height: 1.42; }}
  .pagina {{ width: 8.5in; height: 11in; padding: 0.55in 0.6in 0.5in; position: relative; page-break-after: always; overflow: hidden; }}
  .pagina:last-child {{ page-break-after: auto; }}
  .pie {{ position: absolute; bottom: 0.3in; left: 0.6in; right: 0.6in; display: flex; justify-content: space-between; font-size: 8pt; color: var(--gris2); border-top: 1px solid var(--linea); padding-top: 6px; }}
  h1, h2, h3 {{ margin: 0; color: var(--navy2); letter-spacing: -0.01em; }}
  h2 {{ font-size: 15pt; margin-bottom: 8px; }}
  h2 .num {{ color: var(--azul); margin-right: 6px; }}
  h3 {{ font-size: 11pt; margin-bottom: 4px; }}
  p {{ margin: 0 0 8px; }}
  .muted {{ color: var(--gris); }}
  .seccion {{ margin-bottom: 18px; }}

  /* Portada */
  .banda {{ background: linear-gradient(135deg, var(--navy2), var(--navy) 55%, var(--azul)); color: #fff; margin: -0.55in -0.6in 22px; padding: 0.55in 0.6in 26px; }}
  .marca {{ display: flex; align-items: center; gap: 12px; font-weight: 700; letter-spacing: 0.06em; font-size: 9.5pt; text-transform: uppercase; opacity: .92; }}
  .logo {{ width: 34px; height: 34px; border-radius: 9px; background: #fff; color: var(--navy); display: grid; place-items: center; font-size: 17px; font-weight: 800; }}
  .banda h1 {{ color: #fff; font-size: 27pt; line-height: 1.12; margin: 18px 0 10px; }}
  .banda .sub {{ font-size: 12pt; opacity: .93; max-width: 6.2in; }}
  .etiqueta {{ display: inline-block; margin-top: 14px; background: rgba(255,255,255,.16); border: 1px solid rgba(255,255,255,.35); border-radius: 999px; padding: 4px 12px; font-size: 8.5pt; letter-spacing: .04em; }}

  .metricas {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; margin: 0 0 18px; }}
  .metrica {{ border: 1px solid var(--linea); border-radius: 10px; padding: 10px 12px; background: var(--fondo); }}
  .metrica b {{ display: block; font-size: 19pt; color: var(--navy); line-height: 1.05; }}
  .metrica span {{ font-size: 8.5pt; color: var(--gris); }}

  .dos {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
  .caja {{ border: 1px solid var(--linea); border-radius: 10px; padding: 12px 14px; }}
  .caja.problema {{ border-left: 4px solid #dc2626; }}
  .caja.solucion {{ border-left: 4px solid var(--verde); }}
  ul {{ margin: 4px 0 0; padding-left: 17px; }}
  li {{ margin-bottom: 4px; }}

  .beneficios {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
  .beneficio {{ display: block; border-left: 3px solid var(--azul); align-items: flex-start; border-radius: 10px; padding: 10px 12px; background: var(--fondo); border: 1px solid var(--linea); }}
  .ico {{ flex: 0 0 30px; height: 30px; border-radius: 8px; background: var(--cielo); display: grid; place-items: center; font-size: 15px; }}
  .beneficio b {{ display: block; color: var(--navy2); }}
  .beneficio small {{ color: var(--gris); font-size: 9pt; }}

  table {{ width: 100%; border-collapse: collapse; font-size: 9.4pt; }}
  th {{ background: var(--navy); color: #fff; text-align: left; padding: 7px 9px; font-weight: 600; }}
  td {{ padding: 7px 9px; border-bottom: 1px solid var(--linea); vertical-align: top; }}
  tr:nth-child(even) td {{ background: var(--fondo); }}
  td b {{ color: var(--navy2); }}

  .capturas {{ display: grid; grid-template-columns: 0.72fr 1.28fr 0.9fr; gap: 12px; align-items: start; }}
  figure {{ margin: 0; }}
  figure img {{ width: 100%; border: 1px solid var(--linea); border-radius: 8px; display: block; }}
  figcaption {{ font-size: 8.3pt; color: var(--gris); margin-top: 4px; text-align: center; }}

  .flujo {{ display: flex; align-items: stretch; gap: 6px; margin: 6px 0 4px; }}
  .paso {{ flex: 1; text-align: center; border: 1px solid var(--linea); border-radius: 8px; padding: 8px 6px; background: var(--fondo); font-size: 9pt; }}
  .paso b {{ display: block; color: var(--navy); font-size: 9.6pt; }}
  .flecha {{ align-self: center; color: var(--azul); font-weight: 700; }}

  .barras {{ display: grid; gap: 7px; margin-top: 6px; }}
  .barra {{ display: grid; grid-template-columns: 1.6in 1fr 0.9in; align-items: center; gap: 8px; font-size: 9pt; }}
  .pista {{ height: 12px; border-radius: 6px; background: #eef2f7; position: relative; overflow: hidden; }}
  .antes {{ position: absolute; inset: 0 auto 0 0; background: #cbd5e1; border-radius: 6px; }}
  .despues {{ position: absolute; inset: 0 auto 0 0; background: var(--azul); border-radius: 6px; }}
  .barra .valor {{ font-weight: 700; color: var(--navy2); text-align: right; }}
  .leyenda {{ font-size: 8.3pt; color: var(--gris); margin-top: 4px; }}
  .leyenda i {{ display: inline-block; width: 10px; height: 10px; border-radius: 3px; vertical-align: -1px; margin: 0 4px 0 10px; }}

  .fases {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 8px; }}
  .fase {{ border-top: 4px solid var(--azul); background: var(--fondo); border-radius: 0 0 8px 8px; padding: 9px 10px; font-size: 9pt; }}
  .fase .n {{ font-size: 8pt; color: var(--azul); font-weight: 700; letter-spacing: .05em; }}
  .fase b {{ display: block; color: var(--navy2); margin: 2px 0 4px; font-size: 10pt; }}

  .cta {{ margin-top: 16px; border-radius: 12px; padding: 16px 18px; color: #fff; background: linear-gradient(135deg, var(--navy2), var(--azul)); display: flex; justify-content: space-between; gap: 18px; align-items: center; }}
  .cta h3 {{ color: #fff; font-size: 13pt; }}
  .cta p {{ margin: 4px 0 0; opacity: .93; font-size: 9.6pt; }}
  .cta .firma {{ text-align: right; font-size: 9pt; opacity: .95; white-space: nowrap; }}
  .nota {{ font-size: 8.3pt; color: var(--gris2); margin-top: 8px; }}
</style></head>
<body>

<!-- ============ PÁGINA 1 ============ -->
<section class="pagina">
  <div class="banda">
    <div class="marca"><div class="logo">U</div>UniFlow · Sistema Universitario</div>
    <h1>Portal de servicios escolares<br>con asistente de IA local</h1>
    <div class="sub">Sistema web para alumnos y personal de servicios escolares. Permite consultar pagos, pedir constancias y dar seguimiento al servicio social y la titulación desde el celular o la computadora.</div>
    <div class="etiqueta">PROPUESTA COMERCIAL · RESUMEN EJECUTIVO</div>
  </div>

  <div class="metricas">
    <div class="metrica"><b>5</b><span>agentes de IA especializados</span></div>
    <div class="metrica"><b>$0</b><span>costo por consulta de IA (modelo local)</span></div>
    <div class="metrica"><b>9.45/10</b><span>calificación en auditoría técnica</span></div>
    <div class="metrica"><b>152</b><span>pruebas automáticas en verde</span></div>
  </div>

  <div class="dos seccion">
    <div class="caja problema">
      <h3>El problema</h3>
      <ul>
        <li>Filas en ventanilla para pagar, pedir constancias o preguntar un adeudo.</li>
        <li>Se piden comprobantes físicos de pagos que la escuela ya recibió.</li>
        <li>Trámites que tardan días y el alumno no sabe en qué van.</li>
        <li>Personal saturado respondiendo las mismas preguntas.</li>
      </ul>
    </div>
    <div class="caja solucion">
      <h3>La solución</h3>
      <ul>
        <li>Un solo portal para alumnos y personal, en celular y computadora.</li>
        <li>Los pagos se registran con la clave de rastreo del banco, sin pedir comprobantes impresos.</li>
        <li>Cada trámite con estado visible: solicitado → revisión → firma → listo.</li>
        <li>Un asistente de chat que responde con los datos del alumno.</li>
      </ul>
    </div>
  </div>

  <h2>Beneficios para la institución</h2>
  <div class="beneficios">
    <div class="beneficio"><div><b>Menos filas y llamadas</b><small>El alumno consulta adeudos, horario, calificaciones y avance de trámites desde su celular.</small></div></div>
    <div class="beneficio"><div><b>Control y firma de Rectoría</b><small>Ningún documento sale sin revisión de Control Escolar y firma electrónica de Rectoría.</small></div></div>
    <div class="beneficio"><div><b>Datos dentro de la institución</b><small>La IA corre en un equipo propio: la información de los alumnos no sale a servicios externos.</small></div></div>
    <div class="beneficio"><div><b>Transparencia y trazabilidad</b><small>Bitácora de quién hizo qué, corte de caja diario y documentos verificables con código QR.</small></div></div>
    <div class="beneficio"><div><b>Costo operativo bajo</b><small>Sin pago por uso de IA en la nube; funciona con un servidor o laptop con tarjeta gráfica de 4 GB.</small></div></div>
    <div class="beneficio"><div><b>Información en tiempo real</b><small>Avisos automáticos al alumno y al personal en segundos, sin recargar la página.</small></div></div>
  </div>

  <div class="pie"><span>UniFlow · Sistema Universitario — Propuesta comercial</span><span>1 / 4</span></div>
</section>

<!-- ============ PÁGINA 2 ============ -->
<section class="pagina">
  <h2><span class="num">01</span>Qué incluye</h2>
  <p class="muted">Cada persona ve solo lo que le corresponde. Acceso con usuario y contraseña, y permisos por rol.</p>
  <table class="seccion">
    <tr><th style="width:22%">Rol</th><th>Lo que puede hacer</th></tr>
    <tr><td><b>Alumno</b></td><td>Horario del día, calificaciones y boletas en PDF, adeudo con beca y recargos, pago en línea, solicitud de constancias, becas, credencial, baja y reingreso, avance de servicio social y titulación. Seguimiento de cada trámite en <i>Mis trámites</i>.</td></tr>
    <tr><td><b>Control Escolar</b></td><td>Bandeja de pendientes del día con botones de Aprobar/Rechazar, alta de alumnos con NIP, revisión de documentos, registro y validación de horas de servicio social, actas de calificación.</td></tr>
    <tr><td><b>Finanzas / Caja</b></td><td>Cobro en ventanilla con recibo, conciliación de pagos SPEI, dictamen de becas, recargos y condonaciones, corte de caja del día exportable.</td></tr>
    <tr><td><b>Rectoría</b></td><td>Bandeja de firmas: firma electrónica de constancias y actas de titulación con un clic.</td></tr>
    <tr><td><b>Coordinación</b></td><td>Monitor general de alumnos, bitácora de actividad y reportes institucionales.</td></tr>
    <tr><td><b>Docente</b></td><td>Captura de calificaciones de sus propios grupos.</td></tr>
  </table>

  <h2><span class="num">02</span>Ejemplo: una constancia de estudios</h2>
  <div class="flujo">
    <div class="paso"><b>1. Alumno</b>La pide desde su celular</div><div class="flecha">→</div>
    <div class="paso"><b>2. Control Escolar</b>Revisa y aprueba</div><div class="flecha">→</div>
    <div class="paso"><b>3. Rectoría</b>Firma electrónicamente</div><div class="flecha">→</div>
    <div class="paso"><b>4. Alumno</b>Recibe aviso y descarga el PDF con QR</div>
  </div>
  <p class="muted" style="font-size:9pt">Sin filas ni papel. Cualquier persona puede verificar la autenticidad del documento escaneando su código QR.</p>

  <div class="capturas" style="margin-top:10px">
    <figure><img src="{img('03_alumno_celular_tramites.png')}"><figcaption>Alumno: “Mis trámites” en el celular</figcaption></figure>
    <figure><img src="{img('06_personal_laptop_bandeja_control.png')}"><figcaption>Control Escolar: bandeja de pendientes</figcaption></figure>
    <figure><img src="{img('10_pdf_constancia_firmada_p1.png')}"><figcaption>Constancia firmada por Rectoría</figcaption></figure>
  </div>

  <div class="pie"><span>UniFlow · Sistema Universitario — Propuesta comercial</span><span>2 / 4</span></div>
</section>

<!-- ============ PÁGINA 3 ============ -->
<section class="pagina">
  <h2><span class="num">03</span>Por qué es diferente</h2>
  <div class="dos seccion">
    <div class="caja">
      <h3>Inteligencia artificial propia</h3>
      <p>Cinco agentes especializados (Control Escolar, Finanzas, Servicio Social, Titulación y un Coordinador) atienden las preguntas. El modelo de IA corre <b>localmente</b> en el equipo de la institución: sin costo por consulta y sin enviar datos a terceros.</p>
    </div>
    <div class="caja">
      <h3>Decisiones confiables</h3>
      <p>Un motor de decisiones (Jev) elige qué agente responde. Si falla, un clasificador local toma el control y el servicio continúa. Un filtro de seguridad bloquea intentos de engañar al asistente.</p>
    </div>
    <div class="caja">
      <h3>No inventa datos</h3>
      <p>Montos, horas, créditos y horarios salen directamente de la base de datos. Si el asistente menciona un número que no existe, la respuesta se descarta. Ante un trámite no disponible, lo dice y orienta a ventanilla.</p>
    </div>
    <div class="caja">
      <h3>Seguridad institucional</h3>
      <p>Contraseñas cifradas, permisos por rol, cada alumno solo ve su información, bitácora con usuario y hora, claves de pago irrepetibles y documentos que no se pueden alterar después de emitidos.</p>
    </div>
  </div>

  <h2><span class="num">04</span>Calidad comprobada</h2>
  <p class="muted">El sistema se sometió a auditorías independientes con agentes de IA que actuaron como alumnos y como personal de servicios escolares. Tras cada ronda se corrigieron los hallazgos y se volvió a auditar.</p>
  <div class="barras">
    <div class="barra"><span>Auditoría técnica<br><small class="muted">7 rondas · 4 auditores</small></span>
      <div class="pista"><div class="antes" style="width:94.5%"></div><div class="despues" style="width:94.5%"></div><div class="antes" style="width:33%"></div></div>
      <span class="valor">3.3 → 9.45</span></div>
    <div class="barra"><span>Usabilidad con personas<br><small class="muted">alumnos y personal mayor</small></span>
      <div class="pista"><div class="despues" style="width:67.5%"></div><div class="antes" style="width:41%"></div></div>
      <span class="valor">4.1 → 6.75</span></div>
  </div>
  <div class="leyenda"><i style="background:#cbd5e1"></i>Calificación inicial<i style="background:var(--azul)"></i>Calificación actual (escala 0–10)</div>

  <table style="margin-top:14px">
    <tr><th>Indicador</th><th>Resultado</th></tr>
    <tr><td>Pruebas automáticas</td><td><b>152</b> pruebas en verde en cada cambio</td></tr>
    <tr><td>Avisos en tiempo real</td><td>El cambio de un trámite se refleja en <b>3 a 5 segundos</b> sin recargar</td></tr>
    <tr><td>Plataformas</td><td>Computadora y celular (instalable como app desde el navegador)</td></tr>
    <tr><td>Servicios del sistema</td><td><b>83</b> funciones de la API documentadas, listas para integrar una app nativa</td></tr>
  </table>

  <div class="pie"><span>UniFlow · Sistema Universitario — Propuesta comercial</span><span>3 / 4</span></div>
</section>

<!-- ============ PÁGINA 4 ============ -->
<section class="pagina">
  <h2><span class="num">05</span>Plan de implementación</h2>
  <div class="fases seccion">
    <div class="fase"><div class="n">FASE 1</div><b>Piloto</b>Un plantel y una carrera, con datos de prueba. Capacitación al personal.</div>
    <div class="fase"><div class="n">FASE 2</div><b>Datos reales</b>Migración de alumnos, planes de estudio, grupos y adeudos del sistema actual.</div>
    <div class="fase"><div class="n">FASE 3</div><b>Integraciones</b>Banco (SPEI/CEP), facturación electrónica (CFDI) y firma electrónica oficial.</div>
    <div class="fase"><div class="n">FASE 4</div><b>Despliegue</b>Todos los planteles, soporte y mejora continua con auditorías periódicas.</div>
  </div>

  <div class="dos seccion">
    <div class="caja">
      <h3>Infraestructura necesaria</h3>
      <ul>
        <li>Un servidor o equipo con tarjeta gráfica de 4 GB (la IA corre ahí).</li>
        <li>Docker para instalarlo en minutos; respaldo en la nube opcional.</li>
        <li>Navegador web en celular o computadora; no requiere instalar apps.</li>
        <li>Sin pagos mensuales por uso de IA externa.</li>
      </ul>
    </div>
    <div class="caja">
      <h3>Esquema de inversión</h3>
      <ul>
        <li><b>Implementación:</b> configuración, migración de datos y capacitación.</li>
        <li><b>Licencia institucional anual:</b> según número de alumnos y planteles.</li>
        <li><b>Soporte y mejoras:</b> actualizaciones y nuevas funciones.</li>
      </ul>
      <p class="muted" style="font-size:9pt;margin-top:6px">Cotización a la medida tras el piloto.</p>
    </div>
  </div>

  <h2><span class="num">06</span>Estado actual</h2>
  <table class="seccion">
    <tr><th style="width:50%">Listo hoy (prototipo funcional)</th><th>Para producción</th></tr>
    <tr><td>Portal web y celular con todos los roles</td><td>Conexión real con el banco para conciliar pagos</td></tr>
    <tr><td>Flujo de aprobación con firma de Rectoría</td><td>Firma electrónica con certificado oficial (e.firma)</td></tr>
    <tr><td>Asistente con 5 agentes de IA locales</td><td>Facturación electrónica (CFDI)</td></tr>
    <tr><td>Caja, becas, servicio social y titulación</td><td>Migración de datos institucionales reales</td></tr>
  </table>

  <div class="cta">
    <div>
      <h3>Propuesta: iniciar con un piloto en un plantel</h3>
      <p>El sistema puede mostrarse funcionando en celular y computadora.</p>
    </div>
    <div class="firma"><b>Alejandro Cruz Hernández</b><br>Ingeniería en Sistemas Computacionales<br>Agentes de Inteligencia Artificial</div>
  </div>
  <p class="nota">UniFlow es un prototipo académico desarrollado como sistema “clean room”: no usa código ni datos de ninguna institución. Los nombres de personas y alumnos mostrados son ficticios.</p>

  <div class="pie"><span>UniFlow · Sistema Universitario — Propuesta comercial</span><span>4 / 4</span></div>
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
