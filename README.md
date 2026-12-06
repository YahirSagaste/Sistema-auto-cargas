# Sistema de Cargas Automáticas

La interfaz de la aplicación queda enfocada exclusivamente en **Cargas Automáticas**: permite detectar archivos, administrar sus mapeos de campaña y lista, procesar cargas de Genesys Engage y consultar la bitácora desde una pestaña independiente. Cada archivo también tiene una acción para cargar sin borrar registros previos. `main.py` importa únicamente este módulo además de los servicios compartidos de inicio. Las integraciones de GoContact y Genesys Cloud están temporalmente inhabilitadas.

La verificación de versiones y la actualización remota también están deshabilitadas mientras el proyecto se use localmente.

Los demás módulos se conservan en el código fuente, pero ya no se importan al iniciar ni se muestran en la interfaz.

## Detección de archivos

El ZIP debe estar en `Descargas`, incluir la fecha del día en formato `AAAAMMDD` y corresponder a Genesys Engage (nombre con `ENGAGE`). Dentro del ZIP se aceptan CSV cuyo nombre comience con `CL_CCM` (COPPEL) o `CL_CBM` (BANCO), opcionalmente precedidos por una fecha de ocho dígitos. Por ejemplo: `04122026_CL_CCM_CLCN_2_A_A.csv` y `05122026_CL_CBM_CLCN_1_A_1_1.csv`. La interfaz identifica cada lista con una etiqueta COPPEL o BANCO.

En la tabla de archivos detectados se procesan ZIP de Genesys Engage. Se quita el prefijo de fecha de cada CSV. Si un CSV pertenece a un grupo dividido (`nombre`, `nombre_2`, `nombre_3`), se muestran y cargan como `nombre_1`, `nombre_2`, `nombre_3`, manteniendo el nombre original del ZIP para extraer el contenido correcto. El ZIP original no se modifica.

Junto a **Consultar archivos** se puede seleccionar manualmente uno o más CSV/ZIP o una carpeta. De los ZIP y carpetas se agregan los CSV que comiencen con `CL_CCM` o `CL_CBM`; los archivos CSV seleccionados se cargan directamente sin tener que copiarlos a Descargas.

Las variantes BTTC de una misma base (`..._A_BTTC`, `..._B_BTTC`, etc.) se envían a una CallingList común terminada en `_BTC` (por ejemplo, `CL_CCM_CLCN_18_BTC`). Se numeran en una secuencia compartida por base, ordenadas por letra A-Z y luego por parte; por ejemplo, `A_BTTC` queda `_1`, `B_BTTC` `_2` y `B_BTTC_2` `_3`. La secuencia se usa también para que solo la primera carga reemplace la lista y las siguientes agreguen sus registros. Si no existe la CallingList `_BTC` en la campaña, la carga se bloquea.

La tabla permite buscar por nombre/base (por ejemplo, `CLCN`) y filtrar por estado del mapeo. Los archivos se muestran en orden alfanumérico natural y las cargas manuales y diarias se ejecutan en secuencia, sin paralelismo.

Si no se puede guardar un mapeo, la bitácora de la interfaz muestra el error detallado de PostgreSQL.
## Compilación para distribución

Abre Windows Terminal o PowerShell y ejecuta estos comandos desde la carpeta del proyecto:

```powershell
cd C:\Sistema-auto-cargas
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1 (Si no se puede cargar el archivo C:\Sistema-auto-cargas\.venv\Scripts\Activate.ps1 porque
la ejecución de scripts está deshabilitada en este sistema. Coloca esto: Set-ExecutionPolicy -ExecutionPolicy Bypass -Scope Process)
python -m pip install --upgrade pip
python -m pip install -r .\requirements.txt
python -m PyInstaller --noconfirm .\Sistema-auto-cargas.spec
```

El ejecutable se genera en `dist\Procesos_CC_MX.exe`. Si ya tienes un entorno virtual con las dependencias instaladas, basta con ejecutar el último comando desde la carpeta del proyecto.

La aplicación lee la configuración externa desde un archivo `.env` ubicado junto al ejecutable. Coloca allí el archivo con la configuración del entorno; no se incluye en el ejecutable.
