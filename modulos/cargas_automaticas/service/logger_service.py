import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import date
from conexiones import Conexiones
    
def normalize_platform(platform: str, file_name: str = "", campaign: str = "", calling_list: str = "") -> str:
    """
    Normaliza y asegura el valor correcto de plataforma entre ENGAGE, GOCONTACT y GENESYS CLOUD.
    """
    plat_raw = str(platform or "").strip().upper()
    combo = f"{file_name} {campaign} {calling_list}".upper()

    # Una elección explícita debe prevalecer sobre nombres que coincidan con otros catálogos.
    if "GOCONTACT" in plat_raw or "GO_CONTACT" in plat_raw or "GO CONTACT" in plat_raw:
        return "GOCONTACT"
    if "CLOUD" in plat_raw:
        return "GENESYS CLOUD"
    if "ENGAGE" in plat_raw:
        return "ENGAGE"

    # Rescate por palabras clave en archivo, campaña o lista.
    if any(k in combo for k in ["GOCONTACT", "GO_CONTACT", "_GO_", "-GO-"]):
        return "GOCONTACT"
    if any(k in combo for k in ["GENESYS_CLOUD", "GENESYS CLOUD", "_CLOUD_"]):
        return "GENESYS CLOUD"

    return "ENGAGE"

def insert_cargas_log(
    file_name: str = "",
    campaign: str = "",
    calling_list: str = "",
    platform: str = None,
    tipo_log: str = None,
    mensaje: str = "",
    total: int = 0,
    procesados: int = 0,
    errores: int = 0,
    tiempo: str = "",
    country: str = "MEX"
) -> bool:
    """
    Inserta una entrada en log_cargas_automaticas adaptada para ENGAGE, GOCONTACT y GENESYS CLOUD.
    """
    # 🟢 1. Normalización y autodetección de plataforma
    plataforma_final = normalize_platform(platform, file_name, campaign, calling_list)

    # 🟢 2. Conversión segura de enteros
    try: total = int(total or 0)
    except: total = 0
    try: procesados = int(procesados or 0)
    except: procesados = 0
    try: errores = int(errores or 0)
    except: errores = 0

    # 🟢 3. Ajuste inteligente del tipo de log para la semaforización visual
    msg_lower = str(mensaje or "").lower()
    if errores > 0 or tipo_log.lower() == "error":
        tipo_log = "error"
    elif tipo_log.lower() in ("warn", "warning") or any(k in msg_lower for k in ["eliminad", "borrad", "alerta"]):
        tipo_log = "warn"
    else:
        tipo_log = "success"

    query = """
        INSERT INTO log_cargas_automaticas (
            pais, nombre_archivo, campana, calling_list, plataforma, 
            tipo_log, mensaje, registros_totales, registros_procesados, 
            registros_error, tiempo_ejecucion
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
    """

    conn = None
    try:
        conn = psycopg2.connect(**Conexiones.config_db_254, client_encoding="utf8")
        with conn.cursor() as cur:
            cur.execute(query, (
                country, 
                file_name, 
                campaign, 
                calling_list, 
                plataforma_final,
                tipo_log, 
                mensaje, 
                total, 
                procesados, 
                errores, 
                tiempo or "N/A"
            ))
        conn.commit()
        print(f"📝 [LOGGER DB] Log guardado [{plataforma_final}] '{file_name}' | Proc: {procesados} | Err: {errores}")
        return True

    except Exception as e:
        print(f"⚠️ [LOGGER DB] Error al guardar log en PostgreSQL: {e}")
        if conn:
            conn.rollback()
        return False

    finally:
        if conn:
            try: conn.close()
            except: pass
            
def get_cargas_logs(fecha: str = None) -> list:
    """
    Obtiene los registros de log_cargas_automaticas filtrados por fecha (YYYY-MM-DD).
    Si no se envía fecha, consulta los registros del día actual.
    """
    if not fecha:
        fecha = date.today().strftime("%Y-%m-%d")

    # Ajusta 'fecha' al nombre exacto de la columna de timestamp de tu tabla si difiere (ej. created_at, fecha_registro)
    query = """
        SELECT 
            id,
            fecha_hora,
            pais,
            nombre_archivo,
            campana,
            calling_list,
            plataforma,
            tipo_log,
            mensaje,
            registros_totales,
            registros_procesados,
            registros_error,
            tiempo_ejecucion
        FROM log_cargas_automaticas
        WHERE fecha_hora::date = %s
        ORDER BY fecha_hora 
    """
    conn = None
    try:
        conn = psycopg2.connect(**Conexiones.config_db_254, client_encoding="utf8")
        # RealDictCursor devuelve cada registro como un diccionario listo para JSON
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(query, (fecha,))
            logs = cur.fetchall()
            
            # Convertir fechas a string para serialización JSON limpia
            for row in logs:
                if row.get("fecha_hora"):
                    row["fecha_hora"] = str(row["fecha_hora"])
            return logs
    except Exception as e:
        print(f"⚠️ [LOGGER DB] Error al consultar logs para la fecha {fecha}: {e}")
        return []
    finally:
        if conn:
            try: conn.close()
            except: pass


def get_uploaded_file_statuses(file_names: list) -> dict:
    """Devuelve qué archivos tienen una carga exitosa registrada hoy."""
    normalized_names = sorted({
        str(file_name).strip().casefold()
        for file_name in file_names or []
        if str(file_name).strip()
    })
    if not normalized_names:
        return {}

    query = """
        SELECT
            LOWER(nombre_archivo) AS file_name,
            BOOL_OR(
                LOWER(tipo_log) = 'success'
                AND COALESCE(registros_error, 0) = 0
                AND (
                    COALESCE(registros_procesados, 0) > 0
                    OR POSITION('carga exitosa:' IN LOWER(mensaje)) > 0
                )
            ) AS uploaded
        FROM log_cargas_automaticas
        WHERE LOWER(nombre_archivo) = ANY(%s)
          AND fecha_hora::date = %s
        GROUP BY LOWER(nombre_archivo)
    """

    conn = None
    try:
        conn = psycopg2.connect(**Conexiones.config_db_254, client_encoding="utf8")
        with conn.cursor() as cur:
            cur.execute(query, (normalized_names, date.today()))
            return {row[0]: bool(row[1]) for row in cur.fetchall()}
    except Exception as error:
        print(f"⚠️ [LOGGER DB] Error al consultar estado de cargas: {error}")
        raise
    finally:
        if conn:
            try: conn.close()
            except: pass