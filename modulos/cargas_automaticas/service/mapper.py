# En cargas_automaticas/service/mapper.py
import re
from contextlib import closing

import psycopg2
from conexiones import Conexiones
from modulos.cargas_automaticas.integrations.engage_api import CAMPAIGN_VALUE_MAP

def detect_platform(file_name: str = "", campaign: str = "", calling_list: str = "", explicit_platform: str = None) -> str:
    """
    Detecta si la lista pertenece a GOCONTACT, GENESYS CLOUD o ENGAGE.
    Prioriza la plataforma enviada por la interfaz y luego los catálogos en memoria.
    """
    # 1. Si viene una plataforma explícita desde la UI, normalizarla y respetarla
    if explicit_platform:
        plat_clean = explicit_platform.upper().replace("_", " ").strip()
        if "GOCONTACT" in plat_clean or "CONTACT" in plat_clean:
            return "GOCONTACT"
        if "CLOUD" in plat_clean:
            return "GENESYS CLOUD"
        if "ENGAGE" in plat_clean:
            return "ENGAGE"

    # 2. Detección por palabras clave en Archivo, Campaña o Calling List
    fn_upper = (file_name or "").upper()
    cmp_upper = (campaign or "").upper()
    cl_upper = (calling_list or "").upper()
    full_str = f"{fn_upper} {cmp_upper} {cl_upper}"

    if any(k in full_str for k in ["CLOUD", "GENESYS_CLOUD", "GENESYS CLOUD"]):
        return "GENESYS CLOUD"

    if any(k in full_str for k in ["GOCONTACT", "GO_CONTACT", "_GO_", "_GO.", "-GO-"]):
        return "GOCONTACT"

    # 3. Detección por catálogo de Engage en memoria
    if campaign and campaign in CAMPAIGN_VALUE_MAP:
        return "ENGAGE"

    # 6. Default para listas tradicionales de Engage
    return "ENGAGE"


def _sanitize_database_error(error: Exception) -> str:
    message = str(error).strip()
    for value in Conexiones.config_db_254.values():
        if isinstance(value, str) and value:
            message = message.replace(value, "[redactado]")
    message = re.sub(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "[IP]", message)
    return message or type(error).__name__


def save_file_mapping(file_name: str, campaign: str, calling_list: str, country: str = "MEX", platform: str = None) -> dict:
    """
    Guarda o actualiza el mapeo en PostgreSQL (UPSERT) y devuelve el error real si falla.
    """
    plataforma_final = detect_platform(file_name, campaign, calling_list, platform)

    sql = """
        INSERT INTO config_cargas_automaticas_mapeos (nombre_archivo, campana, calling_list, plataforma)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (nombre_archivo) 
        DO UPDATE SET 
            campana = EXCLUDED.campana,
            calling_list = EXCLUDED.calling_list,
            plataforma = EXCLUDED.plataforma;
    """
    try:
        with closing(psycopg2.connect(**Conexiones.config_db_254, client_encoding="utf8")) as conn:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(sql, (file_name, campaign, calling_list, plataforma_final))
        print(f"[MAPPER] Mapeo guardado para '{file_name}' -> Plataforma: [{plataforma_final}]")
        return {"success": True, "error": None}
    except psycopg2.Error as e:
        error_message = _sanitize_database_error(e)
        print(f"[MAPPER] Error al guardar mapeo de '{file_name}': {error_message}")
        return {"success": False, "error": error_message}

def delete_file_mapping(file_name: str) -> bool:
    """Elimina el mapeo guardado para un archivo."""
    sql = "DELETE FROM config_cargas_automaticas_mapeos WHERE nombre_archivo = %s;"
    try:
        conn = psycopg2.connect(**Conexiones.config_db_254, client_encoding="utf8")
        with conn.cursor() as cur:
            cur.execute(sql, (file_name,))
        conn.commit()
        conn.close()
        print(f"[MAPPER] Mapeo eliminado para '{file_name}'")
        return True
    except Exception as e:
        print(f"[MAPPER] Error al eliminar mapeo de '{file_name}': {e}")
        return False