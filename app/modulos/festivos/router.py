from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.config.database_empresa import get_db_empresa
from app.core.deps import require_roles
from app.modulos.festivos.models import DiaFestivo
from app.modulos.festivos.schemas import DiaFestivoOut

router = APIRouter(
    prefix="/festivos",
    tags=["Festivos"],
    dependencies=[Depends(require_roles("admin"))],
)


@router.get("", response_model=list[DiaFestivoOut], summary="Listar días festivos (SQL Server)")
def listar_festivos(db: Session = Depends(get_db_empresa)):
    try:
        return db.scalars(select(DiaFestivo).order_by(DiaFestivo.fecha.desc())).all()
    except DBAPIError:
        raise HTTPException(status_code=503, detail="No se pudo consultar la base de la empresa")