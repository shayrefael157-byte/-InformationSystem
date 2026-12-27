import os
from dotenv import load_dotenv
import mysql.connector

load_dotenv()

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CERT_PATH = os.path.join(BASE_DIR, "DigiCertGlobalRootG2.crt.pem")


def get_db_connection():
    port_raw = (os.environ.get("DB_PORT") or "3306").strip()
    return mysql.connector.connect(
        host=os.environ.get("DB_HOST"),
        port=int(port_raw),
        user=os.environ.get("DB_USER"),
        password=os.environ.get("DB_PASSWORD"),
        database=os.environ.get("DB_NAME"),
        ssl_ca=CERT_PATH,
        ssl_verify_cert=True,
    )


get_connection = get_db_connection
