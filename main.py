import ctypes
import logging
import os
import sys
import tkinter as tk
import eel

import modulos.cargas_automaticas.logic as cargas_automaticas_logic
from conexiones import Conexiones

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger(__name__)

# Mantener deshabilitada la verificación y descarga remota mientras el proyecto
# se ejecute localmente.
UPDATES_ENABLED = True


def resource_path(relative_path):
    if getattr(sys, "_MEIPASS", False):
        return os.path.join(sys._MEIPASS, relative_path)
    return os.path.join(os.path.abspath("."), relative_path)


def obtener_version_actual():
    """Lee la versión incluida en el ejecutable."""
    try:
        ruta_version = resource_path("version.txt")
        with open(ruta_version, "r") as version_file:
            return float(version_file.read().strip())
    except Exception as error:
        log.error("No se pudo leer la versión local: %s", error)
        return 1.0


def limpiar_archivos_viejos():
    """Elimina en segundo plano un ejecutable anterior de la actualización."""
    import threading
    import time

    if not getattr(sys, "frozen", False):
        return

    def intentar_borrar():
        archivo_viejo = os.path.join(
            os.path.dirname(sys.executable),
            "Procesos_CC_MX.old",
        )
        for _ in range(5):
            if not os.path.exists(archivo_viejo):
                return
            try:
                os.remove(archivo_viejo)
                return
            except OSError:
                time.sleep(2)

    threading.Thread(target=intentar_borrar, daemon=True).start()


def check_for_updates():
    """Verifica si hay una versión más reciente disponible."""
    if not getattr(sys, "frozen", False):
        return {"update_available": False}

    current_version = obtener_version_actual()
    sftp = None
    ssh = None
    try:
        log.info("Buscando actualizaciones en el servidor.")
        sftp, ssh = Conexiones.obtener_sftp_254()
        if not sftp:
            return {"update_available": False}

        with sftp.open("/sysx/basecreacion/Coppel/actualizaciones/version.txt", "r") as version_file:
            remote_version = float(version_file.read().strip())

        if remote_version > current_version:
            log.info("Nueva versión detectada: %s.", remote_version)
            return {"update_available": True, "version": remote_version}
        return {"update_available": False}
    except Exception as error:
        log.error("Error al consultar actualizaciones: %s", error)
        return {"update_available": False}
    finally:
        if sftp:
            sftp.close()
        if ssh:
            ssh.close()


def perform_update():
    """Descarga la actualización y reinicia la aplicación."""
    import subprocess
    import time

    if not getattr(sys, "frozen", False):
        return

    sftp = None
    ssh = None
    try:
        sftp, ssh = Conexiones.obtener_sftp_254()
        if not sftp:
            return

        exe_actual = sys.executable
        directorio_actual = os.path.dirname(exe_actual)
        archivo_viejo = os.path.join(directorio_actual, "Sistema_Auto_Cargas.old")
        env_local = os.path.join(directorio_actual, ".env")

        if os.path.exists(archivo_viejo):
            try:
                os.remove(archivo_viejo)
            except OSError:
                pass

        os.rename(exe_actual, archivo_viejo)
        try:
            sftp.get(
                "/sysx/basecreacion/Coppel/actualizaciones/Sistema_Auto_Cargas.exe",
                exe_actual,
            )
            try:
                if os.path.exists(env_local):
                    os.remove(env_local)
                sftp.get(
                    "/sysx/basecreacion/Coppel/actualizaciones/.env",
                    env_local,
                )
                log.info("Archivo .env actualizado correctamente.")
            except Exception as error:
                log.warning("No se pudo actualizar el .env: %s", error)
        except Exception:
            os.rename(archivo_viejo, exe_actual)
            raise

        if sftp:
            sftp.close()
            sftp = None
        if ssh:
            ssh.close()
            ssh = None

        time.sleep(1)
        app_mutex = globals().get("app_mutex")
        if app_mutex:
            ctypes.windll.kernel32.CloseHandle(app_mutex)

        subprocess.Popen(
            ["explorer.exe", exe_actual],
            cwd=directorio_actual,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )
        time.sleep(10)

        try:
            eel.cerrarVentanaUI()()
            time.sleep(0.5)
        except Exception:
            pass

        os._exit(0)
    except Exception as error:
        log.error("Error al descargar la actualización: %s", error)
    finally:
        if sftp:
            sftp.close()
        if ssh:
            ssh.close()


if UPDATES_ENABLED:
    eel.expose(check_for_updates)
    eel.expose(perform_update)


def _on_close(page, sockets):
    log.info("Ventana cerrada. Cerrando aplicación.")
    logging.shutdown()
    os._exit(0)


def forzar_maximizacion():
    """Maximiza la ventana del navegador después de abrir la aplicación."""
    import threading
    import time

    time.sleep(1)
    hwnd = ctypes.windll.user32.FindWindowW(None, "Sistema de cargas automáticas")
    if hwnd:
        ctypes.windll.user32.ShowWindow(hwnd, 3)


if __name__ == "__main__":
    import threading

    app_mutex = ctypes.windll.kernel32.CreateMutexW(
        None,
        False,
        "Cargas_Automaticas_App_Mutex",
    )

    if ctypes.windll.kernel32.GetLastError() == 183:
        root = tk.Tk()
        root.withdraw()

        alert = tk.Toplevel(root)
        alert.overrideredirect(True)
        alert.attributes("-topmost", True)

        window_width = 1980
        window_height = 1080
        screen_width = alert.winfo_screenwidth()
        screen_height = alert.winfo_screenheight()
        x_cord = int((screen_width / 2) - (window_width / 2))
        y_cord = int((screen_height / 2) - (window_height / 2))
        alert.geometry(f"{window_width}x{window_height}+{x_cord}+{y_cord}")

        main_frame = tk.Frame(
            alert,
            bg="#1C1F23",
            highlightbackground="#48505A",
            highlightthickness=1,
        )
        main_frame.pack(fill="both", expand=True)
        tk.Frame(main_frame, bg="#E74C3C", height=4).pack(fill="x", side="top")

        title = tk.Label(
            main_frame,
            text="SISTEMA EN EJECUCION",
            bg="#1C1F23",
            fg="#E74C3C",
            font=("Segoe UI", 12, "bold"),
        )
        title.pack(pady=(20, 10))
        message = tk.Label(
            main_frame,
            text="Ya existe una instancia del sistema abierta.\n"
            "Por favor, revisa tu barra de tareas.",
            bg="#1C1F23",
            fg="#ECF0F4",
            font=("Segoe UI", 10),
        )
        message.pack(pady=(0, 20))

        def close_alert():
            alert.destroy()
            root.destroy()
            sys.exit(0)

        close_button = tk.Button(
            main_frame,
            text="ENTENDIDO",
            bg="#E74C3C",
            fg="white",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            activebackground="#C0392B",
            activeforeground="white",
            cursor="hand2",
            command=close_alert,
            width=15,
        )
        close_button.pack(pady=(0, 20))
        alert.mainloop()
        sys.exit(0)

    if UPDATES_ENABLED:
        limpiar_archivos_viejos()
    eel.init(resource_path("web"))
    log.info("Iniciando Cargas Automáticas.")

    threading.Thread(target=forzar_maximizacion, daemon=True).start()
    eel.start(
        "index.html",
        size=None,
        port=0,
        mode="chrome",
        cmdline_args=["--force-device-scale-factor=1.1"],
        close_callback=_on_close,
    )
