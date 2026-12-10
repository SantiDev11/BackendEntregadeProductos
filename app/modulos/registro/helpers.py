# Validaciones y ayudas del registro público. Si algo no se cumple, lanzan el error que corresponde.
from sqlalchemy.orm import Session

from app.modulos.empresas import helpers as empresas
from app.modulos.empresas.schemas import EmpresaCreate
from app.modulos.roles.models import Rol
from app.modulos.usuarios import helpers as usuarios


def validar(db: Session, datos: EmpresaCreate) -> None:
    """El único validador del registro: lanza 400 si el correo o el NIT ya están registrados. Usa los validadores de
    Usuarios y de Empresas."""
    usuarios.validar(db, correo=datos.correo)
    empresas.validar(db, nit=datos.nit.split("-")[0])


def rol_por_nombre(db: Session, nombre: str) -> Rol:
    """El rol del nuevo usuario. Si no existe es un error de instalación (falta el seed o la migración 007)."""
    return db.query(Rol).filter(Rol.nombre == nombre).one()
