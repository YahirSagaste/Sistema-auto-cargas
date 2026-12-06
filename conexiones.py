import os
import sys
from dotenv import load_dotenv
import paramiko

load_dotenv()

# --- LÓGICA PARA ENCONTRAR EL .ENV EXTERNO ---
if getattr(sys, 'frozen', False):
    # Si es un .exe, busca el .env en la misma carpeta donde el usuario guardó el .exe
    base_dir = os.path.dirname(sys.executable)
else:
    # Si es el script normal, busca en la carpeta del proyecto
    base_dir = os.path.dirname(os.path.abspath(__file__))

env_path = os.path.join(base_dir, '.env')
load_dotenv(env_path)
# ---------------------------------------------

class Conexiones:
    config_db_254 = {
        "host":     os.getenv("DB_HOST_254"),
        "port":     int(os.getenv("DB_PORT_254", "5432")),
        "user":     os.getenv("DB_USER_254"),
        "password": os.getenv("DB_PASS_254"),
        "dbname":   os.getenv("DB_NAME_254"),
    }

    # Configuraciones y accesos API heredados, actualmente sin referencias.
    # Genesys Engage carga su configuración desde config_manager.
    # config_db_mexico = {
    #     "host": os.getenv("DB_HOST_MEX"),
    #     "port": 5432,
    #     "user": os.getenv("DB_USER_MEX"),
    #     "password": os.getenv("DB_PASS_MEX"),
    #     "dbname": os.getenv("DB_NAME_MEX"),
    # }
    # config_api_engage = {
    #     "host": os.getenv("ENGAGE_HOST"),
    #     "path": os.getenv("ENGAGE_BASE_PATH"),
    #     "accion": os.getenv("ENGAGE_ACCION_PROCESO"),
    #     "version": os.getenv("ENGAGE_VERSION")
    # }
    # config_api_cloud = {
    #     "cloud_environment": os.getenv("GENESYS_CLOUD_ENVIRONMENT"),
    #     "ORG3_client_id": os.getenv("GENESYS_CLOUD_ORG3_CLIENT_ID"),
    #     "ORG3_client_secret": os.getenv("GENESYS_CLOUD_ORG3_CLIENT_SECRET")
    # }
    # config_api_goContact = {
    #     "user": os.getenv("GOCONTACT_USER"),
    #     "pass": os.getenv("GOCONTACT_PASS"),
    #     "path": os.getenv("GOCONTACT_ENDPOINT"),
    #     "domain": os.getenv("GOCONTACT_DOMAIN")
    # }
    # @staticmethod
    # def obtener_conexion_api_engage():
    #     return Conexiones.config_api_engage
    #
    # @staticmethod
    # def obtener_conexion_api_cloud():
    #     return Conexiones.config_api_cloud
    #
    # @staticmethod
    # def obtener_conexion_api_goContact():
    #     return Conexiones.config_api_goContact

    @staticmethod
    def _crear_sftp(host, port, user, password):
        try:
            ssh = paramiko.SSHClient()
            ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            ssh.connect(hostname=host, port=int(port), username=user, password=password)
            return ssh.open_sftp(), ssh
        except Exception as e:
            print(f"Error al conectar a SFTP {host}: {e}")
            return None, None

    @staticmethod
    def obtener_sftp_mexico():
        return Conexiones._crear_sftp(
            os.getenv("SFTP_HOST_MEX"), os.getenv("SFTP_PORT_MEX"),
            os.getenv("SFTP_USER_MEX"), os.getenv("SFTP_PASS_MEX"),
        )

    # @staticmethod
    # def obtener_sftp_254():
    #     return Conexiones._crear_sftp(
    #         os.getenv("SFTP_HOST_254"), os.getenv("SFTP_PORT_254"),
    #         os.getenv("SFTP_USER_254"), os.getenv("SFTP_PASS_254"),
    #     )
    
    # Las conexiones FTPS heredadas no tienen llamadas activas. La carga de
    # listas Engage actual se realiza por HTTPS en integrations/engage_api.py.
    # @staticmethod
    # def _crear_ftps_implicito(host, port, user, password):
    #     """Crea conexiones FTPS con TLS implícito por el puerto 990."""
    #     import ftplib
    #     import ssl
    #     import socket
    #
    #     class ImplicitFTP_TLS(ftplib.FTP_TLS):
    #         def connect(self, host='', port=0, timeout=-999, source_address=None):
    #             if host != '':
    #                 self.host = host
    #             if port > 0:
    #                 self.port = port
    #             if timeout != -999:
    #                 self.timeout = timeout
    #             self.sock = socket.create_connection(
    #                 (self.host, self.port), self.timeout, source_address
    #             )
    #             self.af = self.sock.family
    #             self.sock = self.context.wrap_socket(
    #                 self.sock, server_hostname=self.host
    #             )
    #             self.file = self.sock.makefile('r', encoding=self.encoding)
    #             self.welcome = self.getresp()
    #             return self.welcome
    #
    #     if not user or not password:
    #         raise ValueError(f"Faltan credenciales FTPS en el archivo .env para el host {host}")
    #     try:
    #         context = ssl.create_default_context()
    #         context.check_hostname = False
    #         context.verify_mode = ssl.CERT_NONE
    #         ftps = ImplicitFTP_TLS(context=context)
    #         ftps.connect(host, int(port), timeout=15)
    #         ftps.login(user, password)
    #         ftps.prot_p()
    #         return ftps
    #     except Exception as e:
    #         print(f"Error al conectar a FTPS {host}: {e}")
    #         return None
    #
    # @staticmethod
    # def obtener_ftps_engage():
    #     return Conexiones._crear_ftps_implicito(
    #         os.getenv("FTPS_HOST_ENGAGE"),
    #         os.getenv("FTPS_PORT_ENGAGE", "990"),
    #         os.getenv("FTPS_USER_ENGAGE"),
    #         os.getenv("FTPS_PASS_ENGAGE")
    #     )
    #
    # @staticmethod
    # def obtener_ftps_cloud(host: str = None):
    #     host_final = host or os.getenv("FTPS_HOST_CLOUD")
    #     return Conexiones._crear_ftps_implicito(
    #         host_final,
    #         os.getenv("FTPS_PORT_CLOUD", "990"),
    #         os.getenv("FTPS_USER_CLOUD"),
    #         os.getenv("FTPS_PASS_CLOUD")
    #     )