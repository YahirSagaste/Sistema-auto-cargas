# Sistema de Cargas Automáticas

Aplicación enfocada exclusivamente en **Cargas Automáticas** para **Genesys Engage**. Permite detectar y seleccionar archivos, administrar mapeos de campaña y lista, ejecutar cargas (incluyendo cargas incrementales sin borrar registros previos) y consultar la bitácora desde una pestaña independiente.

---

## Alcance y estado actual

* **Módulo activo:** **Cargas Automáticas** (detección/selección de archivos, administración de mapeos campaña/lista, ejecución de cargas a Genesys Engage y bitácora en pestaña independiente).
* **Acción incremental:** Cada archivo cuenta con una opción para cargar **sin borrar registros previos**.
* **Punto de entrada (`main.py`):** Importa únicamente el módulo de Cargas Automáticas junto con los servicios compartidos de inicio.
* Verificación de versiones y actualización remota (deshabilitadas durante el uso local).
* **Funciones deshabilitadas temporalmente:**
  * Integraciones de **GoContact** y **Genesys Cloud**.
  

---

## Detección y reglas de archivos

### Origen automático (`Descargas`)
* Se procesan archivos **ZIP** ubicados en la carpeta `Descargas` cuyo nombre contenga `ENGAGE` e incluya la fecha del día en formato `AAAAMMDD`.
* Dentro del ZIP se aceptan archivos **CSV** cuyo nombre comience con:
  * `CL_CCM` → Etiquetado como **COPPEL**
  * `CL_CBM` → Etiquetado como **BANCO**
* Los nombres de los CSV pueden venir opcionalmente precedidos por una fecha de ocho dígitos (por ejemplo: `20261206_CL_CCM_CLCN_2_A_A.csv` o `20261205_CL_CBM_CLCN_1_A_1_1.csv`).

### Normalización y grupos divididos
* En la tabla de archivos detectados se muestran y procesan los CSV provenientes de ZIP de Genesys Engage removiendo el prefijo de fecha.
* Si un CSV pertenece a un grupo dividido (`nombre`, `nombre_2`, `nombre_3`), se muestra y carga como `nombre_1`, `nombre_2`, `nombre_3`, conservando internamente el nombre original del ZIP para extraer el contenido.
* El archivo **ZIP original nunca se modifica**.

### Carga manual
* Junto a **Consultar archivos** es posible seleccionar manualmente:
  * Uno o más archivos **CSV** o **ZIP**.
  * Una **carpeta**.
* De los ZIP y carpetas se extraen/agregan los CSV que inicien con `CL_CCM` o `CL_CBM`.
* Los CSV seleccionados manualmente se cargan directamente sin necesidad de copiarlos a `Descargas`.

### Variantes BTTC y lista común `_BTC`
* Las variantes BTTC de una misma base (`..._A_BTTC`, `..._B_BTTC`, etc.) se dirigen a una **CallingList** común terminada en `_BTC` (ejemplo: `CL_CCM_CLCN_18_BTC`).
* Se numeran en una secuencia compartida por base, ordenadas alfabéticamente por letra (`A–Z`) y luego por parte:
  * `A_BTTC` → `_1`
  * `B_BTTC` → `_2`
  * `B_BTTC_2` → `_3`
* La secuencia controla el modo de carga: **solo la primera carga reemplaza la lista**; las cargas posteriores de la secuencia **agregan** registros.
* Si no existe la CallingList `_BTC` en la campaña correspondiente, la carga se **bloquea**.

### Búsqueda, filtros, ejecución y bitácora
* **Búsqueda y filtro:** La tabla permite buscar por nombre o base (por ejemplo, `CLCN`), filtrar por estado del mapeo y el estado de la carga.
* **Orden y ejecución:** Los archivos se muestran en **orden alfanumérico natural**. Tanto las cargas manuales como las diarias se ejecutan **en secuencia (sin paralelismo)**.
* **Errores de mapeo / base de datos:** Si no es posible guardar un mapeo, la bitácora de la interfaz muestra el error detallado devuelto por **PostgreSQL**.
* **Pestaña Actividad y bitácora:**
  * Separa la **actividad en vivo** y el **historial de PostgreSQL** en áreas distintas.
  * El historial incluye contadores de eventos **correctos**, **avisos** y **errores**, filtros por **texto**, **resultado** y **plataforma**, y una tabla ordenada por **hora** con **detalles expandibles**.
  * Validado en navegador con registros simulados en filtros, contadores, escape de mensajes y diseño **móvil** y **escritorio**.
* **Errores de mapeo / base de datos:** Si no es posible guardar un mapeo, la bitácora de la interfaz muestra el error detallado devuelto por **PostgreSQL**.
---

## Compilación para distribución

Abre **Windows Terminal** o **PowerShell** y ejecuta los siguientes comandos desde la carpeta del proyecto:

```powershell
cd C:\Sistema-auto-cargas
py -3.12 -m venv .venv

# Si la ejecución de scripts está bloqueada en el sistema, ejecuta primero:
# Set-ExecutionPolicy -ExecutionPolicy Bypass -Scope Process
.\.venv\Scripts\Activate.ps1

python -m pip install --upgrade pip
python -m pip install -r .\requirements.txt
python -m PyInstaller --noconfirm .\Sistema-auto-cargas.spec
