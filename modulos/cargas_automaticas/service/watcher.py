import os
import datetime
import re
import zipfile
from pathlib import Path
import psycopg2
from conexiones import Conexiones

def get_db_mappings() -> dict:
    mappings = {}
    conn = None
    try:
        conn = psycopg2.connect(**Conexiones.config_db_254, client_encoding="utf8")
        with conn.cursor() as cur:
            cur.execute("""
                SELECT nombre_archivo, campana, calling_list, plataforma
                FROM config_cargas_automaticas_mapeos
            """)
            rows = cur.fetchall()
            for r in rows:
                mappings[r[0]] = {
                    "campaign": r[1],
                    "calling_list": r[2],
                    "platform": r[3]
                }
        print(f"📊 [WATCHER DB] Mapeos cargados desde DB: {len(mappings)}")
    except Exception as e:
        print(f"⚠️ [WATCHER DB] Error al obtener mapeos de DB: {e}")
    finally:
        if conn:
            try: conn.close()
            except: pass
    return mappings

def detect_platform_from_filename(zip_name: str) -> str:
    """Clasifica la plataforma según el nombre del archivo ZIP."""
    name_upper = zip_name.upper()
    if "GOCONTACT" in name_upper or "GO_CONTACT" in name_upper:
        return "GOCONTACT"
    elif "ENGAGE" in name_upper:
        return "ENGAGE"
    elif "CLOUD" in name_upper:
        return "GENESYS_CLOUD"
    elif "GENESYS" in name_upper:
        return "GENESYS_CLOUD"
    return "ENGAGE"


def detect_client_from_filename(file_name: str) -> str:
    """Identifica el cliente por el prefijo del nombre de la lista."""
    source_name = os.path.basename(file_name)
    source_name = re.sub(r"^\d{8}_", "", source_name)
    if source_name.upper().startswith("CL_CCM"):
        return "COPPEL"
    if source_name.upper().startswith("CL_CBM"):
        return "BANCO"
    return "OTRO"


def _normalize_engage_filenames(file_names: list) -> dict:
    """Quita fecha y agrega número a la parte 1 cuando el CSV está dividido."""
    names_by_stem = {}
    for file_name in file_names:
        basename = os.path.basename(file_name)
        stem, extension = os.path.splitext(basename)
        clean_stem = re.sub(r"^\d{8}_", "", stem)
        names_by_stem[clean_stem] = extension

    bttc_entries = {}
    for stem, extension in names_by_stem.items():
        match = re.match(r"^(.*)_([A-Z])_BTTC(?:_(\d+))?$", stem, re.IGNORECASE)
        if match:
            prefix, letter, part = match.groups()
            bttc_entries.setdefault(prefix, []).append(
                (letter.upper(), int(part or 1), stem, extension)
            )

    normalized = {}
    for prefix, entries in bttc_entries.items():
        entries.sort(key=lambda entry: (entry[0], entry[1], entry[2].casefold()))
        for sequence, (letter, _, stem, extension) in enumerate(entries, start=1):
            normalized[stem] = f"{prefix}_{letter}_BTTC_{sequence}{extension}"

    split_groups = {}
    for stem in names_by_stem:
        if stem in normalized:
            continue
        match = re.match(r"^(.*)_(\d+)$", stem)
        if match and int(match.group(2)) >= 2:
            split_groups.setdefault(match.group(1), set()).add(int(match.group(2)))

    for stem, extension in names_by_stem.items():
        if stem in normalized:
            continue
        match = re.match(r"^(.*)_(\d+)$", stem)
        if match and int(match.group(2)) >= 1:
            root, part_number = match.group(1), int(match.group(2))
            if root in split_groups:
                clean_stem = f"{root}_{part_number}"
            else:
                clean_stem = stem
        elif stem in split_groups:
            clean_stem = f"{stem}_1"
        else:
            clean_stem = stem
        normalized[stem] = f"{clean_stem}{extension}"

    return normalized


def scan_files_today() -> list:
    """
    Escanea Descargas en busca de ZIPs de hoy de Genesys Engage.
    """
    detected_list = []
    db_mappings = get_db_mappings()
    
    #  1. Ruta de Downloads del usuario
    downloads_path = Path.home() / "Downloads"
    if not downloads_path.exists():
        print(f"❌ [WATCHER] No se encontró la carpeta Downloads en: {downloads_path}")
        return []

    #  2. Fecha de hoy (AAAAMMDD, ej: 20261002)
    today_str = datetime.datetime.now().strftime("%Y%m%d")
    
    try:
        all_files = os.listdir(downloads_path)
        
        # 3. Filtro expandido: detecta zips del día que inicien con 'Listas_' o contengan palabras clave
        zip_files = [
            f for f in all_files 
            if f.lower().endswith('.zip') and today_str in f
            and any(k in f.upper() for k in ["ENGAGE", "GOCONTACT", "CLOUD", "GENESYS", "QUEBRANTO", "PERDIDOS"])
        ]

        print(f"[WATCHER] Archivos .zip detectados hoy ({today_str}): {len(zip_files)}")

        for zip_name in zip_files:
            zip_full_path = downloads_path / zip_name
            # Determinar si el paquete es ENGAGE, GOCONTACT o GENESYS_CLOUD
            file_platform = detect_platform_from_filename(zip_name)
            if file_platform != "ENGAGE":
                print(f"[WATCHER] ZIP omitido temporalmente por plataforma: {zip_name}")
                continue

            try:
                with zipfile.ZipFile(zip_full_path, 'r') as z:
                    csv_in_zip = []
                    for archive_name in z.namelist():
                        if not archive_name.lower().endswith('.csv'):
                            continue
                        source_name = os.path.basename(archive_name)
                        if re.match(r"^(?:\d{8}_)?CL_(?:CCM|CBM)", source_name, re.IGNORECASE):
                            csv_in_zip.append(archive_name)

                    normalized_names = _normalize_engage_filenames(csv_in_zip)

                    for csv_file in csv_in_zip:
                        source_file_name = os.path.basename(csv_file)
                        if not source_file_name:
                            continue
                        source_stem = os.path.splitext(source_file_name)[0]
                        source_stem = re.sub(r"^\d{8}_", "", source_stem)
                        file_name = normalized_names[source_stem]

                        # Si la DB ya tenía un mapeo previo, respetamos la plataforma guardada
                        mapping_info = db_mappings.get(file_name, db_mappings.get(source_file_name, {}))
                        campaign = mapping_info.get("campaign", "")
                        calling_list = mapping_info.get("calling_list", "")
                        platform_db = mapping_info.get("platform", "")
                        
                        if platform_db and str(platform_db).upper().replace("_", " ") != "ENGAGE":
                            campaign = ""
                            calling_list = ""
                        has_mapping = bool(campaign and calling_list)

                        detected_list.append({
                            "country": "MX",
                            "file_name": file_name,
                            "source_file_name": source_file_name,
                            "client": detect_client_from_filename(source_file_name),
                            "zip_container": zip_name,
                            "server_name": str(zip_full_path).replace('\\', '/'),
                            "campaign": campaign,
                            "calling_list": calling_list,
                            "has_db_mapping": has_mapping,
                            "exists_today": True,
                            "platform": "ENGAGE"
                        })

            except Exception as e_zip:
                print(f"[WATCHER] Error al leer el ZIP '{zip_name}': {e_zip}")

        print(f"[WATCHER] Total de listas .csv detectadas dentro de ZIPs: {len(detected_list)}")

    except Exception as e:
        print(f"[WATCHER] Error crítico al escanear carpeta Downloads: {e}")

    return detected_list