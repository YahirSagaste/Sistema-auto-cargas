# modulos/cargas_automaticas/integrations/gocontact_api.py
import os
import json
import base64
import requests
import urllib3
import time
import csv
from modulos.cargas_automaticas.integrations.engage_api import extract_csv_from_zip
from modulos.cargas_automaticas.config.config_manager import load_config

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Diccionarios en memoria para mapear nombres e IDs de GoContact
GOCONTACT_CAMPAIGN_MAP = {}  # { "CP_CCM_MORA2_02062023": 178 }
GOCONTACT_DATABASE_MAP = {}  # { "Database_Name": 3 }

def clean_env_var(value: str, default: str = "") -> str:
    """Sanea cadenas extraídas del entorno o archivos de configuración."""
    if not value:
        return default
    return str(value).strip("'\" ")

def get_gocontact_config():
    """
    Carga credenciales y variables de entorno específicas para GoContact.
    """
    config = load_config()
    domain = clean_env_var(config.get("GOCONTACT_DOMAIN"), "ipcom-coppel.gocontact.com")
    
    endpoint = clean_env_var(config.get("GOCONTACT_ENDPOINT"))
    if not endpoint:
        endpoint = f"https://{domain}"
    elif not endpoint.startswith("http://") and not endpoint.startswith("https://"):
        endpoint = f"https://{endpoint}"
    endpoint = endpoint.rstrip("/")

    user = clean_env_var(config.get("GOCONTACT_USER"), "JesusEduardo")
    password = clean_env_var(config.get("GOCONTACT_PASS"), "U7+XnF[V5yxUUaku")
    
    return endpoint, domain, user, password

def get_gocontact_proxies():
    """
    Configura el túnel Proxy HTTP/HTTPS para salir a GoContact Cloud.
    """
    config = load_config()
    http_proxy = clean_env_var(config.get("HTTP_PROXY"), "http://10.50.78.33:8080")
    https_proxy = clean_env_var(config.get("HTTPS_PROXY"), "http://10.50.78.33:8080")

    if http_proxy or https_proxy:
        return {
            "http": http_proxy,
            "https": https_proxy
        }
    return {"http": None, "https": None}

def extract_domain_uuid(jwt_token: str, default_uuid: str = "cedac0ff-b24d-4061-8af2-62f5911bae62") -> str:
    """
    Decodifica el payload del JWT de forma segura para extraer el domainUuid asignado.
    """
    try:
        payload_b64 = jwt_token.split(".")[1]
        payload_b64 += "=" * ((4 - len(payload_b64) % 4) % 4)
        decoded = json.loads(base64.b64decode(payload_b64).decode("utf-8"))
        return decoded.get("metadata", {}).get("domainUuid", default_uuid)
    except Exception:
        return default_uuid

# ==========================================
# 1. AUTENTICACIÓN (POST /poll/auth/token)
# ==========================================

def get_gocontact_token() -> str:
    """
    POST /poll/auth/token
    Genera el Bearer Token JWT en GoContact usando Basic Auth con el usuario del tenant.
    """
    endpoint, domain, user, password = get_gocontact_config()
    url = f"{endpoint}/poll/auth/token"
    proxies = get_gocontact_proxies()

    auth_user = user if f"@{domain}" in user else f"{user}@{domain}"

    headers = {
        "Accept": "application/json"
    }

    try:
        response = requests.post(
            url,
            auth=(auth_user, password),
            headers=headers,
            proxies=proxies,
            verify=False,
            timeout=15
        )

        if response.status_code == 200:
            data = response.json()
            token = data.get("token")
            if token:
                return token

        print(f"❌ [GOCONTACT] Error de autenticación HTTP {response.status_code}: {response.text}")
        return ""

    except Exception as e:
        print(f"❌ [GOCONTACT] Excepción al autenticar en GoContact: {e}")
        return ""

# ==========================================
# 2. OBTENER CAMPAÑAS (GET /poll/api/owners)
# ==========================================

def fetch_campaigns_gocontact() -> dict:
    """
    GET /poll/api/owners?domain={domain_uuid}
    Consulta las campañas activas del dominio y mapea 'Nombre Campaña' -> ID.
    """
    global GOCONTACT_CAMPAIGN_MAP
    endpoint, _, _, _ = get_gocontact_config()
    token = get_gocontact_token()

    if not token:
        print("⚠️ [GOCONTACT] No se pudo obtener el token para consultar campañas.")
        return {}

    domain_uuid = extract_domain_uuid(token)
    url = f"{endpoint}/poll/api/owners"
    
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json"
    }
    params = {
        "domain": domain_uuid
    }
    proxies = get_gocontact_proxies()

    try:
        print(f"🔍 [GOCONTACT] Consultando catálogo de campañas en API ({url})...")
        response = requests.get(
            url,
            headers=headers,
            params=params,
            proxies=proxies,
            verify=False,
            timeout=15
        )

        if response.status_code == 200:
            json_res = response.json()
            campaigns_list = json_res.get("campaign", [])
            
            GOCONTACT_CAMPAIGN_MAP.clear()
            for cmp_obj in campaigns_list:
                if isinstance(cmp_obj, dict):
                    cmp_id = cmp_obj.get("id")
                    cmp_name = cmp_obj.get("name")
                    if cmp_id and cmp_name:
                        clean_name = str(cmp_name).strip()
                        try:
                            GOCONTACT_CAMPAIGN_MAP[clean_name] = int(cmp_id)
                        except ValueError:
                            GOCONTACT_CAMPAIGN_MAP[clean_name] = cmp_id

            print(f"✅ [GOCONTACT] {len(GOCONTACT_CAMPAIGN_MAP)} campaña(s) cargada(s) en catálogo.")
            return GOCONTACT_CAMPAIGN_MAP

        print(f"⚠️ [GOCONTACT] Error HTTP {response.status_code} al consultar campañas: {response.text}")
        return {}

    except Exception as e:
        print(f"❌ [GOCONTACT] Excepción al consultar campañas: {e}")
        return {}

# ==========================================
# 3. OBTENER DATABASES / CALLING LISTS
# ==========================================

def fetch_databases_by_campaign_gocontact(campaign_name: str) -> list:
    """
    GET /poll/api/databases?owner_type=campaign&owner_id={campaign_id}&active=true&database_type=user&limit=500
    Obtiene únicamente las bases de datos operativas (Calling Lists) de la campaña,
    excluyendo las bases de sistema o por defecto (ej. 'New Leads Outbound').
    """
    global GOCONTACT_DATABASE_MAP
    
    if not GOCONTACT_CAMPAIGN_MAP:
        fetch_campaigns_gocontact()

    clean_cmp = str(campaign_name).strip()
    campaign_id = GOCONTACT_CAMPAIGN_MAP.get(clean_cmp)

    if not campaign_id:
        for name, c_id in GOCONTACT_CAMPAIGN_MAP.items():
            if name.lower() == clean_cmp.lower():
                campaign_id = c_id
                break

    if not campaign_id:
        print(f"⚠️ [GOCONTACT] No se encontró el ID numérico para la campaña: '{clean_cmp}'")
        return []

    endpoint, _, _, _ = get_gocontact_config()
    token = get_gocontact_token()

    if not token:
        print("⚠️ [GOCONTACT] No se pudo obtener token para consultar databases.")
        return []

    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json"
    }

    # 🟢 Se agrega database_type="user" para excluir bases por defecto del sistema
    params = {
        "owner_type": "campaign",
        "owner_id": int(campaign_id),
        "active": "true",
        "database_type": "user",
        "limit": 500
    }

    proxies = get_gocontact_proxies()
    urls_a_probar = [
        f"{endpoint}/poll/api/databases",
        f"{endpoint}/poll/databases"
    ]

    for url in urls_a_probar:
        try:
            print(f"🔍 [GOCONTACT] Consultando databases para Campaña '{clean_cmp}' (ID: {campaign_id})...")
            response = requests.get(
                url,
                headers=headers,
                params=params,
                proxies=proxies,
                verify=False,
                timeout=15
            )

            if response.status_code == 200:
                databases = response.json()
                db_names = []

                if isinstance(databases, list):
                    for item in databases:
                        if not isinstance(item, dict):
                            continue

                        db_id = item.get("id")
                        db_name = (item.get("name") or "").strip()
                        db_type = (item.get("type") or "").strip().lower()

                        # 🟢 Filtro de descarte: omite listas de sistema o las 'New Leads Outbound'
                        if db_type == "system" or db_name.lower().startswith("new leads outbound"):
                            continue

                        if db_name and db_id:
                            GOCONTACT_DATABASE_MAP[db_name] = int(db_id)
                            db_names.append(db_name)

                print(f"✅ [GOCONTACT] {len(db_names)} database(s) operativas encontradas para '{clean_cmp}'.")
                return db_names

            elif response.status_code == 403:
                print(f"⚠️ [GOCONTACT] Sin permisos para ver bases de datos de la campaña ID {campaign_id}: {response.text}")
                return []

        except Exception as e:
            print(f"❌ [GOCONTACT] Error al consultar en {url}: {e}")

    return []

# ==========================================
# 4. ORQUESTADOR DE TRANSMISIÓN
# ==========================================

def sanitize_phone(phone_val) -> str:
    """Limpia el teléfono quitando decimales flotantes y espacios."""
    if not phone_val:
        return ""
    val = str(phone_val).strip()
    if val.endswith(".0"):
        val = val[:-2]
    # Conservar únicamente dígitos
    clean = "".join(ch for ch in val if ch.isdigit())
    return clean

def chunk_list(data: list, size: int = 1900):
    """Divide una lista en lotes de tamaño especificado (máx 2000 por la API)."""
    for i in range(0, len(data), size):
        yield data[i:i + size]

def upload_to_gocontact(server_folder_path: str, file_name: str, campaign_name: str):
    """
    POST /poll/api/databases/{database_id}/contacts/batch
    Carga contactos a la única base activa de la campaña, en lotes de hasta 1,000.
    """
    global GOCONTACT_DATABASE_MAP

    clean_cmp = str(campaign_name).strip()

    print(f"\n📞 [GOCONTACT] Iniciando carga de '{file_name}' ➔ Campaña: '{clean_cmp}'")

    # GoContact asigna la carga a la única base activa disponible para la campaña.
    databases = fetch_databases_by_campaign_gocontact(clean_cmp)
    if len(databases) != 1:
        if databases:
            error_msg = (
                f"Se encontraron {len(databases)} bases activas para la campaña "
                f"'{clean_cmp}'; se requiere exactamente una."
            )
        else:
            error_msg = f"No se encontró una base activa y accesible para la campaña '{clean_cmp}'."
        print(f"❌ [GOCONTACT] {error_msg}")
        return {"success": False, "error": error_msg, "total": 0, "terminados": 0, "error_count": 0}

    database_name = databases[0]
    database_id = GOCONTACT_DATABASE_MAP.get(database_name)
    if not database_id:
        error_msg = f"No se encontró el ID de la base activa '{database_name}' para la campaña '{clean_cmp}'."
        print(f"❌ [GOCONTACT] {error_msg}")
        return {"success": False, "error": error_msg, "total": 0, "terminados": 0, "error_count": 0}

    # 2. Token JWT
    token = get_gocontact_token()
    if not token:
        error_msg = "No se pudo obtener el token de autenticación para GoContact."
        print(f"❌ [GOCONTACT] {error_msg}")
        return {"success": False, "error": error_msg, "total": 0, "terminados": 0, "error_count": 0}

    # 3. Extraer CSV desde el paquete ZIP en Descargas
    local_path = extract_csv_from_zip(file_name)
    if not local_path or not os.path.exists(local_path):
        error_msg = f"No se pudo extraer '{file_name}' de los paquetes ZIP locales."
        print(f"❌ [GOCONTACT] {error_msg}")
        return {"success": False, "error": error_msg, "total": 0, "terminados": 0, "error_count": 0}

    endpoint, _, _, _ = get_gocontact_config()
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json"
    }
    proxies = get_gocontact_proxies()

    total_registros = 0
    procesados = 0
    errores = 0
    start_time = time.time()

    # Detección de posibles nombres de columnas para teléfonos
    col_tel_1 = ["telefono", "telefono1", "telefono_1", "first_phone", "tel", "phone"]
    col_tel_2 = ["telefono2", "telefono_2", "second_phone", "celular", "tel2"]
    col_nombres = ["nombre", "cliente", "contact", "nombre_cliente", "name"]

    try:
        # 4. Lectura y armado del payload masivo
        contacts_payload = []
        with open(local_path, mode='r', encoding='utf-8', errors='ignore') as f:
            reader = list(csv.DictReader(f))
            total_registros = len(reader)

            if total_registros == 0:
                print(f"⚠️ [GOCONTACT] El archivo '{file_name}' está vacío.")
                if os.path.exists(local_path): os.remove(local_path)
                return {"success": True, "total": 0, "terminados": 0, "error": 0, "tiempo": "0 ms"}

            for row in reader:
                # Extraer teléfono 1
                phone1 = ""
                for k, v in row.items():
                    if k and k.lower() in col_tel_1:
                        phone1 = sanitize_phone(v)
                        if phone1: break

                # Fallback al primer campo si no coincide con los encabezados estándar
                if not phone1 and row:
                    phone1 = sanitize_phone(list(row.values())[0])

                if not phone1:
                    errores += 1
                    continue

                # Extraer teléfono 2 (si existe)
                phone2 = ""
                for k, v in row.items():
                    if k and k.lower() in col_tel_2:
                        phone2 = sanitize_phone(v)
                        if phone2: break

                # Extraer nombre del contacto
                contact_name = ""
                for k, v in row.items():
                    if k and k.lower() in col_nombres:
                        contact_name = str(v).strip()
                        if contact_name: break

                # Armar objeto de contacto según esquema
                contact_item = {
                    "contact": contact_name or "CLIENTE",
                    "first_phone": str(phone1),
                    "fields": {str(k): str(v) for k, v in row.items() if k}
                }
                if phone2:
                    contact_item["second_phone"] = str(phone2)

                contacts_payload.append(contact_item)

        # 5. Transmisión por bloques (Lotes de 1000 contactos, máx 2000)
        # Rutas candidatas para el batch
        urls_candidatas = [
            f"{endpoint}/poll/api/databases/{database_id}/contacts/batch",
            f"{endpoint}/poll/api/databases/{database_id}/contacts",
            f"{endpoint}/poll/api/databases/{database_id}/contacts/bulk"
        ]

        active_batch_url = None
        batches = list(chunk_list(contacts_payload, size=1000))
        print(f"📦 [GOCONTACT] Enviando {len(contacts_payload)} contactos en {len(batches)} lote(s) a la base automática {database_id}...")

        with requests.Session() as s:
            s.proxies.update(proxies)
            s.verify = False

            for idx, batch in enumerate(batches, start=1):
                enviado = False
                
                # Si aún no conocemos la ruta exacta del batch, probamos las candidatas
                urls_a_intentar = [active_batch_url] if active_batch_url else urls_candidatas

                for url in urls_a_intentar:
                    try:
                        r = s.post(url, json=batch, headers=headers, timeout=60)
                        
                        # 429: Rate Limit -> esperar 2 segundos y reintentar
                        if r.status_code == 429:
                            print("⏳ [GOCONTACT] Rate limit detectado. Esperando 2 segundos...")
                            time.sleep(2)
                            r = s.post(url, json=batch, headers=headers, timeout=60)

                        if r.status_code in (200, 201):
                            active_batch_url = url
                            resp_data = r.json()
                            nuevos_ids = len(resp_data) if isinstance(resp_data, list) else len(batch)
                            procesados += nuevos_ids
                            print(f"   ↳ Lote {idx}/{len(batches)} cargado exitosamente ({nuevos_ids} contactos).")
                            enviado = True
                            break
                        elif r.status_code == 404 and not active_batch_url:
                            continue  # Probar la siguiente URL candidata
                        else:
                            print(f"⚠️ [GOCONTACT] Error en Lote {idx} (HTTP {r.status_code}): {r.text[:200]}")
                            break
                    except Exception as req_err:
                        print(f"❌ [GOCONTACT] Excepción en petición de lote {idx}: {req_err}")
                        break

                if not enviado:
                    errores += len(batch)

        elapsed_ms = int((time.time() - start_time) * 1000)
        tiempo_str = f"{elapsed_ms} ms"

        if os.path.exists(local_path):
            os.remove(local_path)

        success = (procesados > 0 and errores == 0)
        summary = f"Carga GoContact finalizada: {procesados} cargados | {errores} errores | {tiempo_str}"
        print(f"🏁 [GOCONTACT] {summary}")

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
        print(f"❌ [GOCONTACT] Error general durante la carga: {e}")
        return {
            "success": False,
            "error": str(e),
            "total": total_registros,
            "terminados": procesados,
            "error_count": errores or 1,
            "tiempo": "0 ms"
        }