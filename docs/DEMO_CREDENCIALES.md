# Credenciales de demostración (SOLO ENTORNO DE DEMOSTRACIÓN)

> **Estas credenciales son exclusivamente para la demo local/cleanroom.** No deben
> existir en un despliegue real. La pantalla de login **no** muestra ni rellena
> contraseñas: únicamente indica que están documentadas aquí.
>
> Antes de cualquier uso fuera de la demo hay que deshabilitar estas cuentas, cambiar
> NIP/contraseñas y sembrar usuarios reales.

## Alumnos (Matrícula + NIP)

| Alumno | Matrícula | NIP | Situación Académica Demo |
|---|---|---|---|
| Alejandro Cruz Hernández | `UNI-2023-001` | `1234` | 7° cuatrimestre de 9 (en curso), 216/320 créditos reales, 6/7 pagos (7° pendiente $3,450), SS 440/480 h |
| Sofía Ramírez | `UNI-2023-002` | `5678` | 9° cuatrimestre de 9 concluido (egresada), 310/310 créditos reales, 8/9 pagos (9° pendiente $3,200), SS 440/480 h |
| Carlos Mendoza | `UNI-2024-003` | `9012` | 4° cuatrimestre de 9 (en curso), 90/300 créditos reales, 3/4 pagos (4° pendiente $3,100), SS 200/480 h |
| Valeria Soto Mendoza | `UNI-2022-004` | `7890` | 9° cuatrimestre de 9 concluido (`TITULADO`), 320/320 créditos reales, 9/9 pagos conciliados ($0 adeudo), SS 480/480 h (`SS-UNI-2026-DEMO04`), Acta `TIT-UNI-2026-DEMO04`, 5/5 docs aprobados |
| Lucía Fernández Torres | `UNI-2025-005` | `2468` | 6° cuatrimestre de 9 (en curso), SS 320/480 h validadas + 24 h pendientes con evidencia adjunta |

> **Alta de alumnos nuevos (`POST /api/db/alumnos/crear`):** Control Escolar / Coordinación / Admin pueden fijar el `nip` inicial (4 a 16 caracteres alfanuméricos; por defecto `"1234"`) y el alta devuelve `nip_inicial` junto con el registro sin historial fabricado.

## Personal y Administración (Usuario + Contraseña) — solo demo

| Rol | Usuario | Contraseña | Permisos principales |
|---|---|---|---|
| Control Escolar | `control` | `Control2026!` | Expedientes, revisión de constancias (paso 1), alta de alumnos, validación/liberación de Servicio Social, titulación |
| Rectoría | `rectoria` | `Rectoria2026!` | Bandeja exclusiva de firma electrónica de constancias aprobadas por Control Escolar y refrendo de Actas de Titulación (`Dra. Laura Méndez Ríos, Rectora`) |
| Finanzas / Caja | `finanzas` | `Finanzas2026!` | Expedientes, monitor, pagos SPEI, toggle de pagos, becas, recargos/condonación, reportes y cortes de caja |
| Coordinación | `coordinacion` | `Coord2026!` | Monitor completo, visor SQL, servicio social, titulación, revisión de constancias, gestión integral y reinicio demo |
| Docente | `docente` | `Docente2026!` | Captura de calificaciones (actas abiertas) y calificación de exámenes extraordinarios; **sin finanzas, recibos ni expediente documental** |
| Administrador | `admin` | `Admin2026!` | Acceso total incluyendo visor SQL, toggle de pagos y reinicio demo |

## Cómo deshabilitar la siembra de usuarios demo

Los usuarios y datos de demostración solo se siembran si la variable de entorno
`UNIFLOW_DEMO` está activa (por defecto `1` para no romper la demo ni las pruebas).
Para un despliegue real sin credenciales demo:

```bash
UNIFLOW_DEMO=0 .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8000
```

Con `UNIFLOW_DEMO=0`, `seed_db()` deja el esquema vacío (sin alumnos ni usuarios de
prueba); los usuarios reales se crean con los endpoints de administración.
