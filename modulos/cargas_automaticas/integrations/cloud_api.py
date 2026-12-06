# modulos/cargas_automaticas/integrations/cloud_api.py
import os
import time
import csv
import PureCloudPlatformClientV2
from PureCloudPlatformClientV2.rest import ApiException
from modulos.cargas_automaticas.integrations.engage_api import extract_csv_from_zip
from modulos.cargas_automaticas.config.config_manager import load_config

# Catálogos en memoria
CLOUD_CAMPAIGN_MAP = {}        # { "Nombre Campaña": "uuid-campana" }
CLOUD_CAMPAIGN_DETAILS = {}    # { "Nombre Campaña": { "id": "...", "contact_list_id": "...", "contact_list_name": "..." } }
CLOUD_CONTACT_LIST_MAP = {}    # { "Nombre ContactList": "uuid-contactlist" }

def get_cloud_config():
    """Carga credenciales y variables de entorno para Genesys Cloud (ORG3)."""
    config = load_config()
    env = (config.get("GENESYS_CLOUD_ENVIRONMENT") or os.getenv("GENESYS_CLOUD_ENVIRONMENT", "mypurecloud.com")).strip()
    client_id = (config.get("GENESYS_CLOUD_ORG3_CLIENT_ID") or os.getenv("GENESYS_CLOUD_ORG3_CLIENT_ID", "")).strip()
    client_secret = (config.get("GENESYS_CLOUD_ORG3_CLIENT_SECRET") or os.getenv("GENESYS_CLOUD_ORG3_CLIENT_SECRET", "")).strip()
    http_proxy = (config.get("HTTPS_PROXY") or config.get("HTTP_PROXY") or os.getenv("HTTPS_PROXY") or "http://10.50.78.33:8080").strip()
    return env, client_id, client_secret, http_proxy

def init_cloud_client():
    """Configura el SDK de PureCloud con Región, Proxy y autenticación Client Credentials."""
    env, client_id, client_secret, proxy = get_cloud_config()
    
    if not client_id or not client_secret:
        print("❌ [GENESYS CLOUD] Faltan Client ID o Client Secret.")
        return False

    try:
        host = env if env.startswith("http") else f"https://api.{env}"
        PureCloudPlatformClientV2.configuration.host = host

        if proxy:
            PureCloudPlatformClientV2.configuration.proxy = proxy

        api_client = PureCloudPlatformClientV2.api_client.ApiClient()
        token_info = api_client.get_client_credentials_token(client_id, client_secret)
        PureCloudPlatformClientV2.configuration.access_token = token_info.access_token
        return True

    except Exception as e:
        print(f"❌ [GENESYS CLOUD] Error de autenticación: {e}")
        return False

# ==========================================
# 1. OBTENER CAMPAÑAS
# ==========================================

def fetch_campaigns_cloud() -> dict:
    """
    GET /api/v2/outbound/campaigns
    Consulta las campañas activas y extrae su Contact List asociada.
    """
    global CLOUD_CAMPAIGN_MAP, CLOUD_CAMPAIGN_DETAILS, CLOUD_CONTACT_LIST_MAP
    
    if not init_cloud_client():
        return {}

    api_instance = PureCloudPlatformClientV2.OutboundApi()
    page_number = 1
    page_size = 100
    total_campaigns = 0

    CLOUD_CAMPAIGN_MAP.clear()
    CLOUD_CAMPAIGN_DETAILS.clear()

    print("\n🔍 [GENESYS CLOUD] Consultando campañas outbound...")

    try:
        while True:
            response = api_instance.get_outbound_campaigns(
                page_size=page_size, 
                page_number=page_number
            )

            entities = getattr(response, "entities", []) or []
            if not entities:
                break

            for cmp in entities:
                c_id = getattr(cmp, "id", None)
                c_name = getattr(cmp, "name", "")
                
                cl_obj = getattr(cmp, "contact_list", None)
                cl_id = getattr(cl_obj, "id", None) if cl_obj else None
                cl_name = getattr(cl_obj, "name", None) if cl_obj else None

                if c_name and c_id:
                    clean_cmp_name = str(c_name).strip()
                    clean_cl_name = str(cl_name).strip() if cl_name else None

                    CLOUD_CAMPAIGN_MAP[clean_cmp_name] = c_id
                    CLOUD_CAMPAIGN_DETAILS[clean_cmp_name] = {
                        "id": c_id,
                        "contact_list_id": cl_id,
                        "contact_list_name": clean_cl_name
                    }

                    if clean_cl_name and cl_id:
                        CLOUD_CONTACT_LIST_MAP[clean_cl_name] = cl_id

                    total_campaigns += 1

            page_count = getattr(response, "page_count", 1) or 1
            if page_number >= page_count:
                break
            page_number += 1

        print(f"✅ [GENESYS CLOUD] {total_campaigns} campaña(s) cargada(s) en catálogo.")
        return CLOUD_CAMPAIGN_MAP

    except Exception as e:
        print(f"❌ [GENESYS CLOUD] Error al consultar campañas: {e}")
        return {}

# ==========================================
# 2. OBTENER CONTACT LISTS
# ==========================================

def fetch_contact_lists_by_campaign_cloud(campaign_name: str = "") -> list:
    """
    Retorna la Contact List asignada a la campaña seleccionada.
    """
    global CLOUD_CONTACT_LIST_MAP, CLOUD_CAMPAIGN_DETAILS, CLOUD_CAMPAIGN_MAP
    
    clean_cmp = str(campaign_name or "").strip()
    if not clean_cmp:
        return []

    if not CLOUD_CAMPAIGN_DETAILS:
        fetch_campaigns_cloud()

    if clean_cmp in CLOUD_CAMPAIGN_DETAILS:
        cl_name = CLOUD_CAMPAIGN_DETAILS[clean_cmp].get("contact_list_name")
        if cl_name:
            return [cl_name]

    for name, details in CLOUD_CAMPAIGN_DETAILS.items():
        if name.lower() == clean_cmp.lower():
            cl_name = details.get("contact_list_name")
            if cl_name:
                return [cl_name]

    return []

# ==========================================
# 3. TRANSMISIÓN (REPLICADO DE GOCONTACT)
# ==========================================

def chunk_list(data: list, size: int = 1000):
    """Divide la lista de contactos en lotes de tamaño especificado."""
    for i in range(0, len(data), size):
        yield data[i:i + size]

def upload_to_cloud(server_folder_path: str, file_name: str, campaign_name: str, calling_list_name: str = ""):
    """
    POST /api/v2/outbound/contactlists/{contactListId}/contacts
    Homologa automáticamente las columnas del CSV con el esquema de la Contact List
    e inserta los lotes mediante el SDK.
    """
    global CLOUD_CONTACT_LIST_MAP

    clean_cmp = str(campaign_name).strip()
    clean_cl = str(calling_list_name).strip()

    print(f"\n📞 [GENESYS CLOUD] Iniciando carga de '{file_name}' ➔ Campaña: '{clean_cmp}' | Contact List: '{clean_cl}'")

    # 1. Obtener ID de la Contact List
    if clean_cl not in CLOUD_CONTACT_LIST_MAP:
        fetch_contact_lists_by_campaign_cloud(clean_cmp)

    contact_list_id = CLOUD_CONTACT_LIST_MAP.get(clean_cl)
    if not contact_list_id and clean_cmp in CLOUD_CAMPAIGN_DETAILS:
        contact_list_id = CLOUD_CAMPAIGN_DETAILS[clean_cmp].get("contact_list_id")

    if not contact_list_id:
        error_msg = f"No se encontró el ID para la Contact List '{clean_cl}'."
        print(f"❌ [GENESYS CLOUD] {error_msg}")
        return {"success": False, "error": error_msg, "total": 0, "terminados": 0, "error": 0, "tiempo": "0 ms"}

    # 2. Inicializar cliente SDK
    if not init_cloud_client():
        error_msg = "No se pudo autenticar con Genesys Cloud."
        print(f"❌ [GENESYS CLOUD] {error_msg}")
        return {"success": False, "error": error_msg, "total": 0, "terminados": 0, "error": 0, "tiempo": "0 ms"}

    api_instance = PureCloudPlatformClientV2.OutboundApi()

    # 3. Obtener el esquema de columnas exactas de la Contact List
    try:
        print(f"📋 [GENESYS CLOUD] Consultando esquema de columnas para '{clean_cl}'...")
        cl_detail = api_instance.get_outbound_contactlist(contact_list_id)
        columnas_esperadas = getattr(cl_detail, "column_names", []) or []
        print(f"   ↳ Columnas configuradas ({len(columnas_esperadas)}): {columnas_esperadas}")
    except Exception as e:
        error_msg = f"No se pudo consultar la estructura de la lista {contact_list_id}: {e}"
        print(f"❌ [GENESYS CLOUD] {error_msg}")
        return {"success": False, "error": error_msg, "total": 0, "terminados": 0, "error": 0, "tiempo": "0 ms"}

    # 4. Extraer CSV desde el paquete ZIP
    local_path = extract_csv_from_zip(file_name)
    if not local_path or not os.path.exists(local_path):
        error_msg = f"No se pudo extraer '{file_name}' de los paquetes ZIP locales."
        print(f"❌ [GENESYS CLOUD] {error_msg}")
        return {"success": False, "error": error_msg, "total": 0, "terminados": 0, "error": 0, "tiempo": "0 ms"}

    total_registros = 0
    procesados = 0
    errores = 0
    start_time = time.time()

    try:
        # 5. Mapear y homologar las filas del CSV contra el esquema de Genesys
        contacts_payload = []
        with open(local_path, mode='r', encoding='utf-8', errors='ignore') as f:
            reader = list(csv.DictReader(f))
            total_registros = len(reader)

            if total_registros == 0:
                print(f"⚠️ [GENESYS CLOUD] El archivo '{file_name}' está vacío.")
                if os.path.exists(local_path): 
                    os.remove(local_path)
                return {"success": True, "total": 0, "terminados": 0, "error": 0, "tiempo": "0 ms"}

            for row in reader:
                # Diccionario normalizado del CSV en minúsculas para búsqueda insensible
                csv_lookup = {str(k).strip().lower(): str(v).strip() for k, v in row.items() if k is not None}

                # Construir el payload con los nombres y mayúsculas/minúsculas exactos que pide Genesys
                data_homologada = {}
                for col in columnas_esperadas:
                    val = csv_lookup.get(col.strip().lower(), "")
                    data_homologada[col] = val

                contacto = PureCloudPlatformClientV2.WritableDialerContact()
                contacto.callable = True
                contacto.data = data_homologada
                contacts_payload.append(contacto)

        # 6. Transmisión por bloques con el SDK (lotes de 1,000)
        batches = list(chunk_list(contacts_payload, size=1000))
        print(f"📦 [GENESYS CLOUD] Enviando {len(contacts_payload)} contactos en {len(batches)} lote(s) a Contact List {contact_list_id}...")

        for idx, batch in enumerate(batches, start=1):
            try:
                api_instance.post_outbound_contactlist_contacts(
                    contact_list_id=contact_list_id,
                    body=batch,
                    priority=False,
                    clear_system_data=False,
                    do_not_queue=False
                )
                procesados += len(batch)
                print(f"   ↳ Lote {idx}/{len(batches)} cargado exitosamente ({len(batch)} contactos).")
            except ApiException as e:
                print(f"⚠️ [GENESYS CLOUD] Error en Lote {idx} (HTTP {e.status}): {e.body}")
                errores += len(batch)
                break
            except Exception as req_err:
                print(f"❌ [GENESYS CLOUD] Excepción en petición de lote {idx}: {req_err}")
                errores += len(batch)
                break

        elapsed_ms = int((time.time() - start_time) * 1000)
        tiempo_str = f"{elapsed_ms} ms"

        if os.path.exists(local_path):
            os.remove(local_path)

        success = (procesados > 0 and errores == 0)
        summary = f"Carga Genesys Cloud finalizada: {procesados} cargados | {errores} errores | {tiempo_str}"
        print(f"🏁 [GENESYS CLOUD] {summary}")

        return {
            "success": success,
            "message": summary,
            "total": total_registros,
            "terminados": procesados,
            "error": errores,
            "tiempo": tiempo_str
        }

    except Exception as e:
        if os.path.exists(local_path):
            os.remove(local_path)
        print(f"❌ [GENESYS CLOUD] Error general durante la carga: {e}")
        return {
            "success": False,
            "error": str(e),
            "total": total_registros,
            "terminados": procesados,
            "error": errores or 1,
            "tiempo": "0 ms"
        }