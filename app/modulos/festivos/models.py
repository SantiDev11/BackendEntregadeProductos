from sqlalchemy import Column, DateTime, Integer, UnicodeText
from sqlalchemy.orm import declarative_base

# Base propia: así create_all (que usa la Base de MySQL) nunca toca SQL Server
BaseEmpresa = declarative_base()


class DiaFestivo(BaseEmpresa):
    __tablename__ = "GENDIAFES"
    __table_args__ = {"schema": "dbo"}

    # nombre en Python = Column("nombre real en la tabla")
    id = Column("OID", Integer, primary_key=True)
    fecha = Column("CDFDIAFES", DateTime)
    motivo = Column("CDFMOTIVO", UnicodeText)