import os
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import URL
from sqlalchemy.orm import sessionmaker

load_dotenv()

url = URL.create(
    "mssql+pyodbc",
    username=os.getenv("EMPRESA_DB_USER"),
    password=os.getenv("EMPRESA_DB_PASSWORD"),
    host=os.getenv("EMPRESA_DB_HOST"),
    port=int(os.getenv("EMPRESA_DB_PORT", "1433")),
    database=os.getenv("EMPRESA_DB_NAME"),
    query={
        "driver": "ODBC Driver 18 for SQL Server",
        "Encrypt": "yes",
        "TrustServerCertificate": "yes",
    },
)

engine_empresa = create_engine(url, pool_pre_ping=True, connect_args={"timeout": 10})
SessionEmpresa = sessionmaker(bind=engine_empresa, autoflush=False)


def get_db_empresa():
    db = SessionEmpresa()
    try:
        yield db
    finally:
        db.close()