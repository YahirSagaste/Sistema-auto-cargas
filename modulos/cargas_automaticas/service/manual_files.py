import base64
import binascii
import io
import os
import re
import tempfile
import uuid
import zipfile
from pathlib import Path

from .watcher import (
    _normalize_engage_filenames,
    detect_client_from_filename,
    get_db_mappings,
)


_manual_upload_temp = tempfile.TemporaryDirectory(prefix="cargas-manuales-")
_MANUAL_UPLOAD_DIR = Path(_manual_upload_temp.name)


def _is_supported_list_name(file_name: str) -> bool:
    basename = os.path.basename(file_name)
    return bool(
        re.match(r"^(?:\d{8}_)?CL_(?:CCM|CBM)", basename, re.IGNORECASE)
    )


def _decode_content(upload: dict) -> bytes:
    file_name = os.path.basename(str(upload.get("file_name", "")))
    content = upload.get("content_base64")
    if not file_name or not isinstance(content, str):
        raise ValueError("La selección manual contiene un archivo sin nombre o contenido.")
    try:
        return base64.b64decode(content, validate=True)
    except (binascii.Error, ValueError) as error:
        raise ValueError(f"No se pudo leer el archivo seleccionado '{file_name}'.") from error


def prepare_manual_files(upload_files: list) -> dict:
    if not isinstance(upload_files, list) or not upload_files:
        raise ValueError("Selecciona al menos un archivo CSV o ZIP.")

    candidates = []
    ignored_count = 0
    ignored_files = []

    for upload in upload_files:
        if not isinstance(upload, dict):
            raise ValueError("La selección manual contiene un elemento inválido.")

        file_name = os.path.basename(str(upload.get("file_name", "")))
        extension = Path(file_name).suffix.lower()
        if extension not in {".csv", ".zip"}:
            ignored_count += 1
            ignored_files.append(f"{file_name} (extensión no compatible)")
            continue

        content = _decode_content(upload)
        if extension == ".csv":
            if _is_supported_list_name(file_name):
                candidates.append((file_name, content))
            else:
                ignored_count += 1
                ignored_files.append(f"{file_name} (no inicia con CL_CCM o CL_CBM)")
            continue

        zip_csv_count = 0
        try:
            with zipfile.ZipFile(io.BytesIO(content), "r") as archive:
                for member in archive.namelist():
                    if not member.lower().endswith(".csv"):
                        continue
                    source_name = os.path.basename(member)
                    if not _is_supported_list_name(source_name):
                        continue
                    candidates.append((source_name, archive.read(member)))
                    zip_csv_count += 1
        except zipfile.BadZipFile as error:
            raise ValueError(f"El archivo '{file_name}' no es un ZIP válido.") from error

        if not zip_csv_count:
            ignored_count += 1
            ignored_files.append(
                f"{file_name} (no contiene CSV con prefijo CL_CCM o CL_CBM)"
            )

    unique_candidates = {}
    for source_name, content in candidates:
        key = source_name.casefold()
        if key in unique_candidates:
            ignored_count += 1
            ignored_files.append(f"{source_name} (duplicado)")
            continue
        unique_candidates[key] = (source_name, content)

    if not unique_candidates:
        rejected_details = "; ".join(ignored_files[:10])
        omitted_count = max(0, len(ignored_files) - 10)
        details = f" Archivos revisados: {rejected_details}."
        if omitted_count:
            details += f" Y {omitted_count} más."
        raise ValueError(
            "No se encontraron CSV válidos con extensión .csv y prefijo "
            f"CL_CCM o CL_CBM.{details if ignored_files else ''}"
        )

    source_names = [source_name for source_name, _ in unique_candidates.values()]
    normalized_names = _normalize_engage_filenames(source_names)
    db_mappings = get_db_mappings()
    prepared_files = []

    for source_name, content in unique_candidates.values():
        source_stem = os.path.splitext(source_name)[0]
        source_stem = re.sub(r"^\d{8}_", "", source_stem)
        file_name = normalized_names[source_stem]
        manual_file_path = _MANUAL_UPLOAD_DIR / f"{uuid.uuid4().hex}.csv"
        manual_file_path.write_bytes(content)

        mapping_info = db_mappings.get(
            file_name,
            db_mappings.get(source_name, {}),
        )
        campaign = mapping_info.get("campaign", "")
        calling_list = mapping_info.get("calling_list", "")
        platform = mapping_info.get("platform", "")
        if platform and str(platform).upper().replace("_", " ") != "ENGAGE":
            campaign = ""
            calling_list = ""

        prepared_files.append(
            {
                "country": "MX",
                "file_name": file_name,
                "source_file_name": source_name,
                "manual_file_path": str(manual_file_path),
                "zip_container": "Selección manual",
                "server_name": "MANUAL",
                "campaign": campaign,
                "calling_list": calling_list,
                "has_db_mapping": bool(campaign and calling_list),
                "exists_today": True,
                "platform": "ENGAGE",
                "client": detect_client_from_filename(source_name),
                "manual": True,
            }
        )

    return {
        "items": prepared_files,
        "ignored_count": ignored_count,
        "ignored_files": ignored_files,
    }
