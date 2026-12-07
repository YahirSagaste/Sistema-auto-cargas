# modulos/cargas_automaticas/logic.py
import re
from threading import Lock

import eel
from .service.watcher import scan_files_today
from .service.manual_files import prepare_manual_files
from .service.mapper import save_file_mapping, delete_file_mapping

from .integrations.engage_api import (
    upload_to_engage,
    fetch_full_catalog_from_api,
    fetch_calling_lists_by_campaign
)
from .service.logger_service import (
    insert_cargas_log,
    get_cargas_logs,
    get_uploaded_file_statuses,
)

_cargas_upload_lock = Lock()


def _natural_file_sort_key(item):
    file_name = str(item.get("file_name", "")).casefold()
    return tuple(
        (1, int(part)) if part.isdigit() else (0, part)
        for part in re.split(r"(\d+)", file_name)
    )


# ------------------------------------------------------------------
# FUNCIONES EXPUESTAS PARA EEL (Conexión con JS)
# ------------------------------------------------------------------

@eel.expose
def cargas_get_db_logs(fecha: str = None):
    """
    Expone la consulta de logs de PostgreSQL a la interfaz web vía Eel.
    Recibe la fecha en formato YYYY-MM-DD.
    """
    try:
        return get_cargas_logs(fecha)
    except Exception as e:
        print(f"❌ [EEL LOGS] Error al obtener logs: {e}")
        return []

@eel.expose
def cargas_get_uploaded_file_statuses(file_names):
    """Consulta en la bitácora cuáles de los archivos indicados ya se cargaron."""
    try:
        return {
            "success": True,
            "statuses": get_uploaded_file_statuses(file_names),
        }
    except Exception as error:
        print(f"❌ [EEL LOGS] Error al consultar estado de cargas: {error}")
        return {"success": False, "error": str(error), "statuses": {}}

@eel.expose
def cargas_get_detected_files_summary():
    """Obtiene los archivos CSV en el SFTP con sus mapeos de DB."""
    return scan_files_today()

@eel.expose
def cargas_prepare_manual_files(upload_files):
    """Prepara CSV seleccionados localmente o contenidos en ZIP para la interfaz."""
    try:
        result = prepare_manual_files(upload_files)
        return {"success": True, **result}
    except ValueError as error:
        return {"success": False, "error": str(error)}

@eel.expose
def cargas_save_mapping(file_name, campaign, calling_list, country="MEX", platform="ENGAGE"):
    """
    Guarda o actualiza un mapeo en PostgreSQL e inserta el evento en log_cargas_automaticas.
    """
    # Se envía 'platform' para que no quede guardado como ENGAGE por descarte
    result = save_file_mapping(file_name, campaign, calling_list, country, platform)
    if result.get("success"):
        insert_cargas_log(
            file_name=file_name,
            campaign=campaign,
            calling_list=calling_list,
            platform=platform,
            tipo_log="info",
            mensaje=f"Mapeo guardado para '{file_name}' -> Campaña: {campaign} | List: {calling_list}",
            country=country
        )
    return result

@eel.expose
def cargas_delete_mapping(file_name, platform="ENGAGE"):
    """
    Elimina un mapeo guardado en PostgreSQL e inserta el evento en log_cargas_automaticas.
    """
    ok = delete_file_mapping(file_name)
    if ok:
        insert_cargas_log(
            file_name=file_name,
            platform=platform,
            tipo_log="warn",
            mensaje=f"Mapeo eliminado para '{file_name}'"
        )
    return ok

@eel.expose
def cargas_get_api_full_catalog(country="MEX", platform="ENGAGE"):
    """
    Consulta las campañas activas desde la API según la plataforma seleccionada.
    """
    platform_upper = str(platform).strip().upper()
    if platform_upper != "ENGAGE":
        print(f"[LOGIC] API temporalmente inhabilitada: {platform_upper}")
        return {}
    try:
        return fetch_full_catalog_from_api(country)
    except Exception as e:
        print(f"[LOGIC] Error al obtener catálogo de {platform_upper}: {e}")
        return {}
    
@eel.expose
def cargas_get_calling_lists_by_campaign(campaign_name, platform="ENGAGE"):
    """
    Consulta las Calling Lists / Databases / Contact Lists de una campaña según la plataforma.
    """
    platform_upper = str(platform).strip().upper()
    if platform_upper != "ENGAGE":
        print(f"[LOGIC] API temporalmente inhabilitada: {platform_upper}")
        return []
    try:
        return fetch_calling_lists_by_campaign(campaign_name)
    except Exception as e:
        print(f"[LOGIC] Error al obtener Calling Lists para {campaign_name} en {platform_upper}: {e}")
        return []

@eel.expose
def cargas_process_selected_files(items):
    """
    Procesa la transmisión masiva y guarda automáticamente cada registro en log_cargas_automaticas.
    """
    orchestrator = CargasAutomaticasLogic()
    results = []
    items = sorted(items or [], key=_natural_file_sort_key)

    print(f"\n[PROCESADOR MASIVO] Transmitiendo {len(items)} archivo(s)...")

    with _cargas_upload_lock:
        for item in items:
            server_path = item.get("server_name", "")
            file_name = item.get("file_name", "")
            source_file_name = item.get("source_file_name", file_name)
            campaign = item.get("campaign", "")
            calling_list = item.get("calling_list", "")
            platform = item.get("platform", "ENGAGE")

            res = orchestrator.execute_upload(
                server_path,
                file_name,
                campaign,
                calling_list,
                platform,
                source_file_name,
                item.get("eliminar_override"),
                item.get("manual_file_path"),
            )

            # Guardar inserción en la tabla de logs de PostgreSQL (.221)
            is_ok = res.get("success", False)
            tipo = "success" if is_ok else "error"
            tot = res.get("total", 0)
            proc = res.get("terminados", 0)
            err_num = res.get("error", 0) or res.get("errores", 0)
            time_str = str(res.get("tiempo", ""))
            msg_str = res.get("message", "") if is_ok else res.get("error_msg", res.get("error", ""))

            insert_cargas_log(
                file_name=file_name,
                campaign=campaign,
                calling_list=calling_list,
                platform=platform,
                tipo_log=tipo,
                mensaje=str(msg_str),
                total=tot,
                procesados=proc,
                errores=err_num,
                tiempo=time_str
            )

            results.append({
                "file_name": file_name,
                "platform": platform,
                "response": res
            })

    return results

@eel.expose
def cargas_execute_mapped_batch():
    """
    Filtra automáticamente todas las listas detectadas hoy que tengan mapeo en DB 
    y las envía devolviendo el detalle previo de mapeos encontrados.
    """
    all_files = scan_files_today()
    
    mapped_files = [
        f for f in all_files 
        if f.get("has_db_mapping")
        and f.get("campaign")
        and (
            f.get("calling_list")
            or str(f.get("platform", "")).upper().replace("_", "").replace(" ", "") == "GOCONTACT"
        )
    ]
    mapped_files.sort(key=_natural_file_sort_key)
    
    if not mapped_files:
        print("[LOTE DIARIO] No se encontraron archivos mapeados activos para cargar hoy.")
        return {
            "success": False, 
            "message": "No hay archivos mapeados para cargar hoy.", 
            "mapped_files": [],
            "results": []
        }

    print(f"[LOTE DIARIO] Se encontraron {len(mapped_files)} lista(s) mapeada(s) activa(s).")
    
    results = cargas_process_selected_files(mapped_files)
    return {
        "success": True, 
        "message": f"Proceso finalizado para {len(mapped_files)} lista(s) mapeada(s).", 
        "mapped_files": mapped_files,
        "results": results
    }

@eel.expose
def cargas_save_log_entry(file_name, campaign, calling_list, platform, tipo_log, mensaje, total=0, procesados=0, errores=0, tiempo=""):
    return insert_cargas_log(
        file_name=file_name,
        campaign=campaign,
        calling_list=calling_list,
        platform=platform,
        tipo_log=tipo_log,
        mensaje=mensaje,
        total=total,
        procesados=procesados,
        errores=errores,
        tiempo=tiempo
    )

# ------------------------------------------------------------------
# CLASE ORQUESTADORA
# ------------------------------------------------------------------

class CargasAutomaticasLogic:
    def get_summary(self):
        return scan_files_today()
    
    def save_mapping(self, file_name, campaign, calling_list, country="MEX", platform="ENGAGE"):
        return save_file_mapping(file_name, campaign, calling_list, country, platform)
    
    def execute_upload(
        self,
        server_path,
        file_name,
        campaign,
        calling_list,
        platform="ENGAGE",
        source_file_name=None,
        eliminar_override=None,
        manual_file_path=None,
    ):
        platform_upper = str(platform).strip().upper()
        
        if platform_upper == "ENGAGE":
            return upload_to_engage(
                server_path,
                file_name,
                campaign,
                calling_list,
                eliminar_override=eliminar_override,
                source_file_name=source_file_name,
                manual_file_path=manual_file_path,
            )
        
        print(f"[ROUTER] Plataforma temporalmente inhabilitada: '{platform}'")
        return {"success": False, "error": f"Plataforma temporalmente inhabilitada: {platform}"}