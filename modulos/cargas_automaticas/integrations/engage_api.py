import csv
import tempfile
import os
import glob
import zipfile
import requests
import urllib3
import requests
import re

from modulos.cargas_automaticas.config.config_manager import load_config
# Desactivar advertencias de certificados SSL no verificados
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Bypass explícito de proxies locales
NO_PROXY = {"http": None, "https": None}

CAMPAIGN_VALUE_MAP = {}
CALLING_LIST_VALUE_MAP = {}


def clean_env_var(value: str, default: str = "") -> str:
    if not value:
        return default
    return str(value).strip("'\" ")


def clean_env_var(value: str, default: str = "") -> str:
    if not value:
        return default
    return str(value).strip("'\" ")


def get_engage_base_url() -> str:
    """
    Retorna la base HTTPS activa para Genesys Engage.
    """
    config = load_config()
    host = clean_env_var(config.get("ENGAGE_HOST"), "10.50.242.23")
    base_path = clean_env_var(config.get("ENGAGE_BASE_PATH"), "/CoppelReglasAPI").strip('/')
    return f"https://{host}/{base_path}"

# ==========================================
# 1. CONSULTA DE CATÁLOGOS (GET)
# ==========================================

def fetch_campaigns_from_api():
    """GET /Genesys/obtenerCampanias - Mapea labels a sus values reales con ID en Genesys"""
    global CAMPAIGN_VALUE_MAP
    base_url = get_engage_base_url()
    url = f"{base_url}/Genesys/obtenerCampanias"
    
    try:
        response = requests.get(
            url, 
            params={"page": 1, "size": 300}, 
            proxies=NO_PROXY, 
            verify=False, 
            timeout=8
        )
        if response.status_code == 200:
            json_res = response.json()
            
            items = []
            if isinstance(json_res, dict) and "data" in json_res:
                data_field = json_res.get("data", {})
                if isinstance(data_field, dict):
                    items = data_field.get("items", [])
                elif isinstance(data_field, list):
                    items = data_field
            elif isinstance(json_res, list):
                items = json_res

            for item in items:
                if isinstance(item, dict):
                    raw_val = item.get("value") or item.get("id") or item.get("idCampania") or item.get("nombre") or ""
                    raw_lbl = item.get("label") or item.get("nombre") or raw_val
                    
                    if raw_lbl:
                        clean_lbl = str(raw_lbl).strip()
                        clean_val = str(raw_val).strip() if raw_val else clean_lbl
                        CAMPAIGN_VALUE_MAP[clean_lbl] = clean_val
            
            return items

    except Exception as e:
        print(f"Error al consultar campañas desde API Engage: {e}")
        
    return []


def fetch_calling_lists_by_campaign(campaign_label: str):
    """
    GET /Genesys/obtenerCallingList
    Obtiene las Calling Lists asociadas a una campaña y guarda sus IDs compuestos.
    """
    global CALLING_LIST_VALUE_MAP
    if not campaign_label:
        return []
        
    base_url = get_engage_base_url()
    url = f"{base_url}/Genesys/obtenerCallingList"
    
    clean_label = str(campaign_label).strip().strip("'\"")

    # Recuperar el ID compuesto si existe en memoria (ej. "512.CP_CCM_PRUEBAS_COBRANZA_20260109")
    target_value = CAMPAIGN_VALUE_MAP.get(clean_label, clean_label)

    attempts = []
    if target_value and target_value not in attempts:
        attempts.append(target_value)
    if clean_label not in attempts:
        attempts.append(clean_label)

    all_lists = []

    for target_cmp in attempts:
        params = {
            "campania": target_cmp,
            "page": 1,
            "size": 1000
        }
        
        try:
            print(f"Consultando Calling Lists en API para campaña: '{target_cmp}'")
            response = requests.get(
                url, 
                params=params, 
                proxies=NO_PROXY, 
                verify=False, 
                timeout=12
            )

            if response.status_code == 200:
                json_res = response.json()
                data_obj = json_res.get("data", {}) if isinstance(json_res, dict) else {}
                
                items = []
                if isinstance(data_obj, dict):
                    items = data_obj.get("items") or data_obj.get("callingLists") or []
                elif isinstance(data_obj, list):
                    items = data_obj

                for item in items:
                    raw_val = ""
                    clean_name = ""
                    
                    if isinstance(item, dict):
                        raw_val = item.get("value") or item.get("id") or item.get("label") or ""
                        raw_name = item.get("label") or item.get("nombre") or raw_val
                        
                        if "." in str(raw_name):
                            parts = str(raw_name).split(".", 1)
                            clean_name = parts[1] if len(parts) > 1 and parts[1].startswith("CL_") else raw_name
                        else:
                            clean_name = raw_name
                    elif isinstance(item, str):
                        raw_val = item
                        clean_name = item
                    
                    clean_name = str(clean_name).strip()
                    raw_val = str(raw_val).strip()
                    
                    if clean_name:
                        if raw_val:
                            CALLING_LIST_VALUE_MAP[clean_name] = raw_val
                        if clean_name not in all_lists:
                            all_lists.append(clean_name)

                if all_lists:
                    print(f"Calling Lists obtenidas ({len(all_lists)}): {all_lists}")
                    return all_lists

        except Exception as e:
            print(f"Error al consultar Calling Lists para '{target_cmp}': {e}")
            
    return all_lists


def _bttc_calling_list_target(file_name: str) -> str:
    stem = os.path.splitext(os.path.basename(file_name))[0]
    stem = re.sub(r"^\d{8}_", "", stem)
    stem = re.sub(r"_\d+$", "", stem)
    if not stem.upper().endswith("_BTTC"):
        return ""
    if re.search(r"_[A-Z]_BTTC$", stem, re.IGNORECASE):
        return re.sub(r"_[A-Z]_BTTC$", "_BTC", stem, flags=re.IGNORECASE)
    return re.sub(r"_BTTC$", "_BTC", stem, flags=re.IGNORECASE)


def fetch_full_catalog_from_api(country: str = "MX"):
    """Carga rápida de campañas para poblar los buscadores en la interfaz"""
    raw_campaigns = fetch_campaigns_from_api()
    catalog = {}

    for cmp in raw_campaigns:
        cmp_name = ""
        if isinstance(cmp, dict):
            cmp_name = cmp.get("label", cmp.get("value", cmp.get("nombre", "")))
        elif isinstance(cmp, str):
            cmp_name = cmp

        if cmp_name:
            catalog[cmp_name] = []

    return catalog


# ==========================================
# 2. EXTRACCIÓN LOCAL Y TRANSMISIÓN A API
# ==========================================

def get_latest_engage_zip(downloads_path: str = None, target_csv_name: str = "") -> str:
    """
    Busca en la carpeta Descargas el paquete .zip de hoy que contenga el archivo .csv objetivo.
    """
    if not downloads_path:
        downloads_path = os.path.join(os.path.expanduser("~"), "Downloads")

    if not os.path.exists(downloads_path):
        print(f"[ENGAGE ZIP] Ruta de descargas no encontrada: {downloads_path}")
        return None

    search_pattern = os.path.join(downloads_path, "*.zip")
    zip_files = glob.glob(search_pattern)

    if not zip_files:
        print(f"[ENGAGE ZIP] No se encontraron archivos '.zip' en: {downloads_path}")
        return None

    # 1. Búsqueda por contenido exacto de CSV
    if target_csv_name:
        for zip_path in zip_files:
            try:
                with zipfile.ZipFile(zip_path, 'r') as z:
                    for member in z.namelist():
                        if os.path.basename(member).lower() == target_csv_name.lower():
                            print(f"[ENGAGE ZIP] Archivo '{target_csv_name}' encontrado en: {os.path.basename(zip_path)}")
                            return zip_path
            except Exception:
                continue

    # 2. Fallback: ZIP de Engage más reciente
    engage_zips = [
        f for f in zip_files 
        if any(k in os.path.basename(f).upper() for k in ["ENGAGE", "LISTAS", "PERDIDOS", "QUEBRANTO"])
    ]

    if engage_zips:
        return max(engage_zips, key=os.path.getmtime)

    return None


def extract_csv_from_zip(target_csv_name: str, local_dir: str = "./temp_downloads") -> str:
    """
    Abre el ZIP correspondiente en Descargas y extrae el archivo .csv especificado.
    """
    os.makedirs(local_dir, exist_ok=True)
    zip_path = get_latest_engage_zip(target_csv_name=target_csv_name)

    if not zip_path or not os.path.exists(zip_path):
        print(f"[ENGAGE ZIP] No se encontró ningún archivo .zip que contenga '{target_csv_name}'.")
        return None

    try:
        with zipfile.ZipFile(zip_path, 'r') as z:
            file_list = z.namelist()
            matched_file = None
            
            for item in file_list:
                if os.path.basename(item).lower() == target_csv_name.lower():
                    matched_file = item
                    break

            if not matched_file:
                print(f"El archivo '{target_csv_name}' no se encontró dentro de {os.path.basename(zip_path)}")
                return None

            print(f"📂 Extrayendo '{matched_file}' desde '{os.path.basename(zip_path)}'...")
            z.extract(matched_file, local_dir)
            extracted_path = os.path.join(local_dir, matched_file)
            
            return extracted_path

    except Exception as e:
        print(f"Error al descomprimir el archivo ZIP ({zip_path}): {e}")
        return None

# Código de color ANSI para texto en rojo
RED = "\033[91m"
RESET = "\033[0m"

def parse_engage_response(response_json: dict, file_name: str) -> dict:
    """
    Interpreta la respuesta de Engage, priorizando los campos nativos de la API
    (total, terminados, error) y extrayendo detalles adicionales del log.
    """
    if not isinstance(response_json, dict):
        return {
            "success": True, 
            "message": "Carga completada", 
            "total": 0, 
            "terminados": 0, 
            "error": 0, 
            "tiempo": "0 ms"
        }

    status_str = str(response_json.get("Status", ""))
    data_obj = response_json.get("data", {}) if isinstance(response_json.get("data"), dict) else {}
    
    code = data_obj.get("code")
    mensaje = data_obj.get("mensaje", "")
    lista_mensajes = data_obj.get("listaMensajes", [])

    def _to_int(val):
        try:
            return int(val)
        except (ValueError, TypeError):
            return 0

    # 1. Obtener contadores nativos proporcionados por la API
    total = _to_int(data_obj.get("total") or data_obj.get("total_registros"))
    terminados = _to_int(data_obj.get("terminados") or data_obj.get("procesados"))
    errores_count = _to_int(data_obj.get("error"))

    # 2. Extraer tiempos e información adicional de listaMensajes
    rows_copied = 0
    time_ms = 0
    full_log_str = " ".join([str(m) for m in lista_mensajes])
    
    import re
    
    match_rows = re.search(r"RowsCopied:\s*(\d+)", full_log_str, re.IGNORECASE)
    if match_rows:
        rows_copied = _to_int(match_rows.group(1))

    match_time = re.search(r"Insert Completado en\s*(\d+)\s*ms", full_log_str, re.IGNORECASE)
    if match_time:
        time_ms = _to_int(match_time.group(1))

    tiempo_str = f"{time_ms} ms" if time_ms > 0 else "N/A"

    # 3. Fallback: Si la API no mandó contadores, intentar deducirlos del log
    if total == 0 and rows_copied > 0:
        total = rows_copied
    if terminados == 0 and errores_count == 0 and rows_copied > 0:
        terminados = rows_copied

    # 4. Evaluación de errores
    has_errors = (
        "error" in status_str.lower() or 
        errores_count > 0 or 
        code == 4 or 
        "cargado con errores" in str(mensaje).lower()
    )

    if has_errors:
        error_line = ""
        for msg in lista_mensajes:
            if isinstance(msg, str) and ("cannot be converted" in msg.lower() or "error en insert" in msg.lower() or "exception" in msg.lower()):
                error_line = msg
                break

        pattern = r"The given value '([^']+)' of type (\w+) from the data source cannot be converted to type (\w+) for Column \d+ \[([^\]]+)\]"
        match = re.search(pattern, error_line)

        if match:
            valor_insertar = match.group(1)
            tipo_origen = match.group(2)
            tipo_esperado = match.group(3)
            columna_error = match.group(4)

            formatted_msg = (
                f"La lista no realizó una carga correcta ({errores_count} registro(s) con error). "
                f"Tipo esperado [{tipo_esperado}] e intentando insertar [{valor_insertar}] ({tipo_origen}). "
                f"Revisa la columna [{columna_error}] en [{file_name}]."
            )
        else:
            details = []
            if code is not None:
                details.append(f"código API: {code}")
            if mensaje:
                details.append(str(mensaje))

            if isinstance(lista_mensajes, list):
                message_texts = [str(msg).strip() for msg in lista_mensajes if msg]
                error_markers = (
                    "error", "exception", "fail", "duplicate", "cannot",
                    "no se pudo", "fallo", "inválid", "constraint",
                    "violation", "timeout",
                )
                relevant_messages = [
                    msg for msg in message_texts
                    if any(marker in msg.casefold() for marker in error_markers)
                ]
                messages_to_show = relevant_messages[-5:] or message_texts[-5:]
                details.extend(messages_to_show)

            detail_text = "; ".join(details) or error_line or status_str or "sin detalle de la API"
            formatted_msg = f"Error al cargar [{file_name}]: {detail_text[:1200]}"

        print(f"\n{RED}❌ {formatted_msg}{RESET}\n")

        return {
            "success": False,
            "error_msg": formatted_msg,
            "total": total,
            "terminados": terminados,
            "error": errores_count or 1,  # Asegura que mínimo cuente 1 error si falló
            "tiempo": tiempo_str
        }

    # Respuesta exitosa formateada
    summary_msg = f"carga exitosa: {terminados} procesados | {errores_count} con error | {tiempo_str}"
    
    return {
        "success": True,
        "message": summary_msg,
        "total": total,
        "terminados": terminados,
        "error": 0,
        "tiempo": tiempo_str
    }
    
def clean_csv_for_engage(input_path: str) -> str:
    """
    Sanea exhaustivamente las columnas de control de enteros (daily_from, chain_id, etc.)
    en TODAS las filas para permitir que SqlBulkCopy procese el lote completo.
    Si el último registro es un 'Verificador/Verficador', se elimina para evitar
    que haga fallar la inserción masiva.
    """
    if not input_path or not os.path.exists(input_path):
        return input_path

    temp_path = input_path + ".tmp"
    try:
        with open(input_path, 'r', encoding='utf-8', errors='ignore') as infile:
            reader = list(csv.reader(infile))

        if not reader:
            return input_path

        headers = reader[0]
        rows = reader[1:]

        # Verificar si la última fila es el registro inyectado de prueba
        if rows:
            last_row_str = " ".join(rows[-1]).lower()
            if "verificador" in last_row_str or "verficador" in last_row_str:
                print(f"🗑️ [SANEADOR] Registro verificador detectado al final de {os.path.basename(input_path)}. Eliminando...")
                rows.pop()  # Elimina el último registro

        with open(temp_path, 'w', newline='', encoding='utf-8') as outfile:
            writer = csv.writer(outfile)
            writer.writerow(headers)

            for row in rows:
                if not row:
                    continue

                # Rellenar vacíos en columnas de tipo INT para evitar que falle el lote entero de 5000
                for i in range(len(row)):
                    if i >= 2 and row[i].strip() == '':
                        row[i] = '0'

                writer.writerow(row)

        os.replace(temp_path, input_path)
        print(f"[SANEADOR] CSV saneado completamente en sitio: {os.path.basename(input_path)}")
        return input_path

    except Exception as e:
        print(f"[SANEADOR] Error al procesar el CSV ({e}), usando original...")
        if os.path.exists(temp_path):
            os.remove(temp_path)
        return input_path


def upload_to_engage(
    server_folder_path: str,
    file_name: str,
    campaign_name: str,
    calling_list_name: str = "",
    eliminar_override: str = None,
    source_file_name: str = None,
    manual_file_path: str = None,
):
    """
    POST /CallingList/cargarArchivo vía HTTPS
    Detecta automáticamente si el archivo es una parte subsecuente (_2, _3...) para no borrar datos previos.
    """
    base_url = get_engage_base_url()
    url = f"{base_url}/CallingList/cargarArchivo"
    
    clean_cmp_label = campaign_name.strip()
    clean_cl_label = calling_list_name.strip()
    if not CAMPAIGN_VALUE_MAP:
        print("[ENGAGE AUTO-RESOLVER] Cargando mapa de Campañas desde la API...")
        fetch_campaigns_from_api()

    bttc_calling_list = _bttc_calling_list_target(file_name)
    if bttc_calling_list:
        available_calling_lists = fetch_calling_lists_by_campaign(clean_cmp_label)
        matched_bttc_list = next(
            (
                name
                for name in available_calling_lists
                if name.casefold() == bttc_calling_list.casefold()
            ),
            None,
        )
        if matched_bttc_list and (
            not clean_cl_label
            or clean_cl_label.casefold() == matched_bttc_list.casefold()
        ):
            clean_cl_label = matched_bttc_list
        elif not clean_cl_label:
            error_msg = (
                f"No se encontró la CallingList preferida para BTTC "
                f"'{bttc_calling_list}' ni se seleccionó una alternativa."
            )
            print(f"{RED}❌ {error_msg}{RESET}")
            return {"success": False, "error": error_msg}
        else:
            print(
                f"[BTTC] Se respetará la CallingList seleccionada "
                f"'{clean_cl_label}' en lugar de la preferida '{bttc_calling_list}'."
            )

    # 🟢 1. Asegurar mapeos de API
    if clean_cmp_label and clean_cl_label and (clean_cl_label not in CALLING_LIST_VALUE_MAP):
        print(f"[ENGAGE AUTO-RESOLVER] Cargando mapa de Calling Lists para '{clean_cmp_label}'...")
        fetch_calling_lists_by_campaign(clean_cmp_label)

    # 🟢 2. Determinar si se debe borrar la lista (Eliminar = 'true' o 'false')
    if eliminar_override is not None:
        eliminar_flag = str(eliminar_override).lower()
    else:
        eliminar_flag = 'true'
        name_no_ext = os.path.splitext(os.path.basename(file_name))[0]
        match_part = re.search(r'_(\d+)$', name_no_ext)
        if match_part:
            part_num = int(match_part.group(1))
            if part_num > 1:
                eliminar_flag = 'false'
                print(f"[SPLIT DETECTADO] '{file_name}' es la Parte {part_num}. Se enviará Eliminar = 'false' para no borrar registros previos.")

    real_campaign_val = CAMPAIGN_VALUE_MAP.get(clean_cmp_label, clean_cmp_label)
    real_calling_list_val = CALLING_LIST_VALUE_MAP.get(clean_cl_label, clean_cl_label)

    cmp_pure = clean_cmp_label.split(".", 1)[-1] if "." in clean_cmp_label else clean_cmp_label
    cl_pure = clean_cl_label.split(".", 1)[-1] if "." in clean_cl_label else clean_cl_label

    file_ext = os.path.splitext(file_name)[1].replace('.', '') or 'csv'

    # 3. Extraer CSV del ZIP local
    local_path = manual_file_path or extract_csv_from_zip(source_file_name or file_name)

    if not local_path or not os.path.exists(local_path):
        source_description = (
            "el archivo seleccionado manualmente"
            if manual_file_path
            else "el paquete ZIP local en Downloads"
        )
        error_msg = f"No se pudo obtener '{file_name}' desde {source_description}."
        print(f"{RED}❌ {error_msg}{RESET}")
        return {"success": False, "error": error_msg}

    # 4. Saneamiento de datos
    clean_csv_for_engage(local_path)

    # 5. FormData con el flag de Eliminar dinámico
    data = {
        'extension_archivo': file_ext,
        'Base': real_campaign_val,
        'Estructura': real_calling_list_val,
        'FileCarga': file_name,
        'Eliminar': eliminar_flag
    }
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)',
        'Accept': 'application/json, text/plain, */*',
        'Expect': ''
    }

    try:
        print("\n" + "="*60)
        print(f"DEPURACIÓN DE PARÁMETROS ENVIADOS A ENGAGE:{RESET}")
        print(f"  • extension_archivo : '{file_ext}'")
        print(f"  • Base (sent)       : '{real_campaign_val}' (Limpio: '{cmp_pure}')")
        print(f"  • Estructura (sent) : '{real_calling_list_val}' (Limpio: '{cl_pure}')")
        print(f"  • FileCarga         : '{file_name}'")
        print(f"  • Eliminar          : '{eliminar_flag}'")
        print("="*60 + "\n")

        with open(local_path, 'rb') as f:
            files = {'file': (file_name, f, 'text/csv')}
            response = requests.post(
                url, 
                data=data, 
                files=files, 
                headers=headers,
                proxies=NO_PROXY, 
                verify=False,
                timeout=120
            )

        if not manual_file_path and os.path.exists(local_path):
            os.remove(local_path)

        print(f"Respuesta Engage HTTP {response.status_code}: {response.text}")

        if response.status_code in (200, 201):
            try:
                json_res = response.json()
                return parse_engage_response(json_res, file_name)
            except Exception:
                return {"success": True, "data": response.text}
        else:
            err_msg = f"HTTP {response.status_code}: {response.text}"
            print(f"{RED}❌ {err_msg}{RESET}")
            return {"success": False, "error": err_msg}

    except Exception as e:
        print(f"{RED}Error al transmitir a Engage API: {e}{RESET}")
        if not manual_file_path and local_path and os.path.exists(local_path):
            os.remove(local_path)
        return {"success": False, "error": str(e)}