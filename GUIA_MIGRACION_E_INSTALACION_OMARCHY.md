# Guía Completa de Migración a Omarchy Linux (v4.5) e Instalación de Herramientas

Esta guía documenta todo lo necesario para migrar tu laptop (**Intel Core i5-9300H · 24 GB RAM · NVIDIA GTX 1650**) desde CachyOS a **Omarchy Linux (v4.5 Quattro RS)** sin perder tus proyectos escolares ni tus entornos de trabajo.

---

## 1. ¿Es cierto que Omarchy Linux soporta agentes de IA nativamente?

**Sí, es cierto**, aunque conviene tener claro *qué* incluye de fábrica y *qué* sigues necesitando tú:

- **Qué es Omarchy:** Es una distribución basada en **Arch Linux + Hyprland** (con modo de escritorio tradicional opcional en Omarchy 4.5), creada por David Heinemeier Hansson (DHH) e ideada como un entorno enfocado en desarrolladores y flujo con agentes de IA.
- **Qué trae integrado de forma nativa:**
  - **CLIs de agentes pre-cableados (*lazy-loaded stubs*):** Trae integrados comandos listos para usar/instalar bajo demanda como **`agy`** (Antigravity CLI), **`claude`** (Claude Code), **`codex`** (OpenAI Codex), **`opencode`**, **`copilot`** (GitHub Copilot CLI), **`crush`**, **`grok`**, **`pi`** / **`omp`** y **`ori`** (OpenRouter).
  - **Atajo global del sistema:** `Super + Shift + Ctrl + A` abre de inmediato tu agente predeterminado en terminal. Puedes cambiar el agente por defecto con:
    ```bash
    omarchy default agent agy
    # o bien: omarchy default agent claude
    ```
  - **Diagnóstico asistido del sistema:** Puedes canalizar salidas de error o registros del sistema directamente a tu agente configurado para diagnosticar configuraciones.
  - **Panel de uso/tokens en barra superior:** Muestra métricas de sesión y consumo entre modelos/proveedores.
- **Lo que NO hace mágicamente:** No incluye suscripciones ni API keys pagadas de Anthropic/OpenAI/Google — tú debes iniciar sesión con tus cuentas (o usar **Ollama local** con tu GTX 1650 para modelos gratuitos locales).

### ⚠️ Advertencias MUY importantes antes de instalar Omarchy
1. **Respalda antes — El instalador borra TODO el disco elegido:** Omarchy está pensado para tomar un disco completo con cifrado de disco (**LUKS**) y formatear particiones automáticamente. **Asegúrate de subir `Respaldo_Trabajos_Diego_2026.zip` a Google Drive antes de reiniciar con la USB.**
2. **BIOS / UEFI:** Antes de arrancar desde la USB, entra a tu BIOS (`F2` o `Del` al encender) y **desactiva `Secure Boot` y `TPM`** (si está activado), porque bloquean el instalador/arranque de Omarchy.
3. **Teclado durante el arranque:** Usa el teclado integrado de la laptop o un teclado USB/dongle 2.4 GHz (no Bluetooth), porque el descifrado del disco (LUKS) ocurre antes de que cargue Bluetooth.
4. **GPU NVIDIA GTX 1650:** Al terminar la instalación base en Omarchy, verifica/instala el soporte NVIDIA de Arch (`nvidia-dkms` / `nvidia-utils` si no quedó activo en la instalación) para que Ollama siga acelerando en tu GPU.

---

## 2. Cómo flashear la USB con Omarchy 4.5.0

El ISO oficial más reciente es **`omarchy-4.5.0-x86.iso`** (`https://iso.omarchy.org/omarchy-4.5.0-x86.iso`, ~6.1 GB).

Ya quedó guardado el script listo para ejecutar en tu carpeta `Downloads`:
```bash
bash ~/Downloads/flashear_omarchy_usb.sh
```
*(Ese script descarga/verifica el ISO `omarchy-4.5.0-x86.iso`, valida que `/dev/sdb` sea tu memoria USB Kingston `DataTraveler` de 57.7 GB, desmonta cualquier partición abierta y ejecuta `sudo dd` de forma segura).*

> **Tip:** Tu USB actual (`/dev/sdb`) tiene `ANTIX-LIVE` (`vfat`, 57.7 GB). El comando `dd` sobrescribirá toda esa memoria USB.

---

## 3. Instalación de Agentes de IA (`agy`, `claude`, `codex`, `opencode`, `ollama`)

En **Omarchy**, los agentes CLI principales ya vienen declarados como comandos nativos (al invocarlos por primera vez se completan automáticamente). Si alguno requiere instalación manual o actualización directa en Arch/Omarchy:

### A) Antigravity CLI (`agy`), Claude Code, Codex y OpenCode
```bash
# 1. Definir tu agente predeterminado en Omarchy (para Super+Shift+Ctrl+A)
omarchy default agent agy

# 2. Claude Code (instalador oficial si hace falta actualizar)
curl -fsSL https://claude.ai/install.sh | bash

# 3. OpenAI Codex CLI (requiere Node.js / npm)
sudo pacman -S --needed nodejs npm
npm install -g @openai/codex

# 4. OpenCode
curl -fsSL https://opencode.ai/install | bash
```

### B) Ollama Local + Modelos Ligeros (para tu proyecto UniFlow)
En tu GTX 1650 (4 GB VRAM) estos son los modelos que ya validaste en `proyecto erick skill`:
```bash
# Instalar y habilitar Ollama como servicio del sistema
curl -fsSL https://ollama.com/install.sh | sh
sudo systemctl enable --now ollama

# Descargar los modelos del proyecto UniFlow
ollama pull bonsai-2:2b        # ~911 MB (ultra ligero / rápido)
ollama pull qwen2.5:1.5b       # ~986 MB (ligero)
ollama pull qwen3:4b-instruct  # ~2.3 GB (alta precisión en 4 GB VRAM)

# Verificar modelos instalados
ollama list
```

---

## 4. Orquestación Multi-Agente: ¿Orca o Nativo de Omarchy?

### ¿Qué diferencia hay entre lo nativo de Omarchy y Orca?
- **Nativo en Omarchy:** Omarchy te da atajos de teclado (`Super + Shift + Ctrl + A`), terminales en mosaico (*Hyprland tiling*) y el selector de agente por defecto (`omarchy default agent ...`), pensado para abrir sesiones rápidas de un agente en la carpeta actual.
- **Orca (`stablyai/orca`):** Es un entorno de orquestación dedicado (*Agent Development Environment*) que te permite correr **varios agentes en paralelo** (por ejemplo Claude Code + Codex + otros) **aislando cada tarea automáticamente en su propio `git worktree` / rama**, con vista de diffs, terminal integrada, modo servidor remoto (`orca serve`) y app móvil para aprobar cambios desde el celular.
- **Conclusión:** **No compiten; se complementan.** Puedes usar **Omarchy** para tu flujo rápido en terminal y usar **Orca (`orca-ide`)** cuando quieras lanzar múltiples agentes trabajando en paralelo sobre ramas aisladas de un mismo repositorio.

### Instalar Orca en Omarchy / Arch Linux
> ⚠️ **Cuidado en Linux con el comando `orca`:** En distribuciones Linux estándar, `/usr/bin/orca` es el lector de pantalla de accesibilidad de GNOME. Por eso la app de IA se invoca como **`orca-ide`** (o mediante el alias que configures).

```bash
# Opción 1 (Recomendada en Omarchy/Arch mediante AUR):
yay -S stably-orca-bin

# Opción 2 (AppImage oficial que ya usabas en CachyOS):
# Copia orca-linux.AppImage a ~/.local/bin/orca-ide y dale permisos:
chmod +x ~/.local/bin/orca-ide
~/.local/bin/orca-ide
```
*(Tu carpeta de configuración previa `~/.config/orca/` se guardó en `07_Config_Orca/` dentro del ZIP de respaldo).*

---

## 5. Instalación de Cisco Packet Tracer 9.0.0 en Omarchy (Arch Linux)

Cisco no distribuye paquete nativo `.pkg.tar.zst` para Arch, pero el paquete del AUR `packettracer` convierte el `.deb` oficial de Ubuntu automáticamente.

### Pasos exactos:
1. Asegúrate de tener el instalador `.deb` de Cisco Networking Academy:
   - Archivo respaldado/usado: `CiscoPacketTracer_900_Ubuntu_64bit-2.deb` (estaba en `~/Downloads/ciscotracer/`).
2. Prepara la caché de `yay` y compila el paquete:
   ```bash
   sudo pacman -S --needed base-devel git
   mkdir -p ~/.cache/yay/packettracer

   # Si estás en el directorio donde dejaste tu .deb:
   cp CiscoPacketTracer_900_Ubuntu_64bit-2.deb ~/.cache/yay/packettracer/CiscoPacketTracer_900_Ubuntu_64bit.deb

   # Instalar con yay (tomará el .deb local sin pedir descargarlo manualmente)
   yay -S packettracer
   ```
   *(Nota: Si el PKGBUILD del AUR actual espera otra versión exacta del `.deb`, `yay` te mostrará en pantalla el nombre exacto de archivo `.deb` que debes colocar en `~/.cache/yay/packettracer/`).*

3. **Fix para el login de NetAcad en navegador (`pt-browser-fix`):**
   El AppImage/entorno Qt de Packet Tracer rompe `xdg-open` en Arch/CachyOS/Omarchy al abrir el navegador. Tu script `pt-browser-fix` ya quedó guardado en `02_Cisco_Packet_Tracer/pt-browser-fix/xdg-open` dentro del respaldo. Para restaurarlo:
   ```bash
   mkdir -p ~/.local/bin/pt-browser-fix
   cat <<'EOF' > ~/.local/bin/pt-browser-fix/xdg-open
   #!/bin/bash
   env -u LD_LIBRARY_PATH -u QT_PLUGIN_PATH -u QML2_IMPORT_PATH -u APPDIR -u APPIMAGE -u ARGV0 -u OWD \
       /usr/bin/xdg-open "$@" &
   exit 0
   EOF
   chmod +x ~/.local/bin/pt-browser-fix/xdg-open
   ```
   Si el navegador no abre al iniciar sesión en Packet Tracer, lánzalo así:
   ```bash
   PATH="$HOME/.local/bin/pt-browser-fix:$PATH" packettracer
   ```
4. **Restaurar tus prácticas `.pkt`:** Descomprime la carpeta `02_Cisco_Packet_Tracer/` del ZIP de respaldo (contiene `packetpompa/`, `CISCOPACKETRACER/`, los `.pkt` sueltos y tu configuración `pt_config/`).

---

## 6. Instalación de Arduino IDE 2.x y `arduino-cli`

En Omarchy (Arch Linux) instala tanto el IDE gráfico como el CLI para proyectos de placas/puertos seriales (`6ConectarArduino`, `7ControlLedsArduino`, `8ControlServoArduino`, `9ControlDisplay7SegmentosArduino`):

```bash
# 1. Instalar Arduino IDE 2.x y arduino-cli desde AUR / repositorios
yay -S arduino-ide-bin arduino-cli

# 2. Dar permisos al usuario para acceder a los puertos USB seriales (/dev/ttyACM0, /dev/ttyUSB0)
sudo usermod -aG uucp,lock $USER
```
> **Importante:** Después de ejecutar `usermod`, **cierra sesión y vuelve a entrar** (o reinicia) para que los permisos del puerto serial surtan efecto.

Si tus sketches usan la librería `Servo` u otras librerías del respaldo, copia tu carpeta `04_Arduino_y_Tinkercad/Arduino/` a `~/Arduino/`.

---

## 7. Interfaces de Escritorio tipo Windows Forms: .NET 10 + Avalonia UI + MySQL/MariaDB

Los 19 proyectos que tenías en `Downloads/interfaz/` (como `1Actividad_sumar`, `5ConectarMysqlCRUD`, `6ConectarArduino`, `9ControlDisplay7SegmentosArduino`, etc.) usan **Avalonia UI 12.1.2 sobre .NET 10** (la alternativa multiplataforma moderna de Windows Forms / WPF en Linux).

### A) Instalar .NET 10 SDK y Plantillas de Avalonia
```bash
# 1. Instalar .NET 10 SDK y Runtime desde repositorios oficiales de Arch/Omarchy
sudo pacman -S --needed dotnet-sdk dotnet-runtime aspnet-runtime

# 2. Verificar versión (debe mostrar 10.0.x)
dotnet --version

# 3. Instalar las plantillas oficiales de Avalonia UI para crear nuevos proyectos
dotnet new install Avalonia.Templates

# Ejemplo para crear una app nueva tipo Windows Forms (Avalonia MVVM o básica):
# dotnet new avalonia.app -n MiNuevaApp
```

### B) Extensión de VS Code para diseñar/previsualizar Avalonia
Si usas VS Code (o VSCodium / Antigravity IDE):
```bash
code --install-extension avaloniateam.vscode-avalonia
```

### C) Cómo compilar y ejecutar cualquiera de tus proyectos respaldados en `interfaz/`
No hay archivo `.sln` en `interfaz/`; cada ejercicio se compila apuntando a su `.csproj` (usa comillas si la carpeta tiene comas como `1Actividad_sumar,multiplacion,resta,potencia`):
```bash
cd ~/Downloads/Respaldo/03_Interfaces_Avalonia_CSharp/interfaz
dotnet build "1Actividad_sumar/1Actividad_sumar.csproj"
dotnet run --project "1Actividad_sumar/1Actividad_sumar.csproj"
```

### D) Instalar MariaDB/MySQL para `5ConectarMysql` y `5ConectarMysqlCRUD`
Tus proyectos `5ConectarMysql` y `5ConectarMysqlCRUD` se conectan a `localhost`, base `empresa`, usuario `root`, contraseña `1234`:
```bash
# 1. Instalar MariaDB en Omarchy/Arch
sudo pacman -S --needed mariadb

# 2. Inicializar el directorio de datos (solo la primera vez)
sudo mariadb-install-db --user=mysql --basedir=/usr --datadir=/var/lib/mysql

# 3. Iniciar y habilitar el servicio
sudo systemctl enable --now mariadb

# 4. Configurar usuario root con contraseña 1234 para desarrollo local
sudo mariadb -e "ALTER USER 'root'@'localhost' IDENTIFIED VIA mysql_native_password USING PASSWORD('1234'); FLUSH PRIVILEGES;"

# 5. Importar el script de la base de datos 'empresa'
mariadb -u root -p1234 < ~/Downloads/Respaldo/03_Interfaces_Avalonia_CSharp/interfaz/5ConectarMysql/script_empresa.sql
```

---

## 8. Cómo restaurar y correr el proyecto UniFlow (`proyecto erick skill`) en Omarchy

Una vez que bajes tu ZIP de Google Drive en Omarchy y lo descomprimas:

```bash
# 1. Instalar Python 3.11+ y herramientas base
sudo pacman -S --needed python python-pip python-virtualenv uv

# 2. Ir a la carpeta del proyecto UniFlow
cd ~/Respaldo/01_Agentes_IA_Erick/agentesdeiaerick/"proyecto erick skill"

# 3. Crear entorno virtual e instalar dependencias
python -m venv ../taller_agentes_sdlc/venv
../taller_agentes_sdlc/venv/bin/pip install --upgrade pip
../taller_agentes_sdlc/venv/bin/pip install fastapi uvicorn pymupdf pytest httpx python-multipart pydantic

# 4. Asegurar que Ollama esté corriendo con los modelos
ollama list

# 5. Iniciar UniFlow
chmod +x iniciar.sh
./iniciar.sh
# Abre http://localhost:8000 en el navegador
```

---

## 9. Resumen rápido de tu respaldo (`Respaldo_Trabajos_Diego_2026.zip`)

El archivo `Respaldo_Trabajos_Diego_2026.zip` en `~/Downloads/` organiza todo limpio (sin carpetas pesadas de caché como `venv`, `bin/`, `obj/`, `node_modules/` ni `__pycache__`):
- `00_GUIA_MIGRACION_OMARCHY/` → Esta guía completa en Markdown + script de instalación rápida.
- `01_Agentes_IA_Erick/` → `agentesdeiaerick/` (incluye `proyecto erick skill` con su guía PDF, `taller_agentes_sdlc`, `agente_skills_groq`), `LLMAIErick/`, `proyectoetick/`, `APIJEV`.
- `02_Cisco_Packet_Tracer/` → `packetpompa/`, `CISCOPACKETRACER/`, archivos `.pkt` sueltos de `Downloads`, `pt_config/` y `pt-browser-fix/`.
- `03_Interfaces_Avalonia_CSharp/` → Todos los 19 proyectos de `interfaz/` (incluyendo `CLAUDE.md` y `AGENTS.md`) y `Proyectos/CSharpTest/`.
- `04_Arduino_y_Tinkercad/` → Carpeta `Arduino/` (librerías/sketches) y `basededatostinkercard/`.
- `05_Bases_de_Datos_y_Web/` → Scripts `.sql` (`universidad.sql`, `inserts.sql`, `database/`), `TEACHART/`, `proyecto final base de datos/`, `basededatos/`, `medicopy/`, `practicatienda1/`, `madero-fitness-main/`, `sakila-db/`, etc.
- `06_Documentos_y_Simulacion/` → `Documents/`, `proyectosimulacion/`, documentos `.pdf`/`.xlsx`/`.ods`/`.odt`/`.docx`/`.pptx` de `Downloads`.
- `07_Config_Orca/` → Tu configuración previa de Orca (`~/.config/orca/`).
