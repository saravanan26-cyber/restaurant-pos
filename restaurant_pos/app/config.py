import os
from dotenv import load_dotenv
load_dotenv()
DB_URL = os.getenv(
    "POS_DB_URL",
    "mssql+pyodbc://@localhost/restaurant_pos"
    "?trusted_connection=yes"
    "&driver=ODBC+Driver+18+for+SQL+Server"
    "&TrustServerCertificate=yes",
)
BOOTSTRAP_ADMIN_PASSWORD = os.getenv("POS_ADMIN_PASSWORD", "")  # set in .env for first run
RESTAURANT_NAME = os.getenv("POS_NAME", "My Restaurant")
