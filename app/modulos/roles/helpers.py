# Validaciones del módulo Roles. Si algo no se cumple, lanzan el error de errors.py.
from sqlalchemy.orm import Session

from app.core.permisos import PLANTILLAS, ROLES_RETIRADOS
from app.modulos.roles import errors, queries
from app.modulos.roles.models import Rol
from app.modulos.usuarios.models import Usuario


def get_rol_or_404(db: Session, rol_id: int) -> Rol:
    """Devuelve el rol o lanza 404 si no existe (o si está retirado)."""
    rol = queries.obtener(db, rol_id)
    if rol is None or rol.nombre in ROLES_RETIRADOS:
        raise errors.rol_no_encontrado()
    return rol


def validar(db: Session, *, nombre: str | None = None, rol: Rol | None = None, estado: bool | None = None,
            usuario: Usuario | None = None) -> None:
    """El único validador de Roles: revisa solo lo que se le envía y, si algo no se cumple, lanza el error.
    `rol` es el rol que se edita (al crear no llega) y `usuario`, quien hace el cambio.
    - nombre: 400 si ya existe otro rol con ese nombre (sin distinguir mayúsculas) o si es el de un rol retirado. Al editar, 403 si quien no es admin
      intenta cambiarle el nombre a un rol base (admin, bodeguero, empresa): el acceso del admin depende del
      nombre, y podría renombrarlo y llamar "admin" a su propio rol.
    - estado (al editar): 400 si se intenta desactivar el rol admin, o el propio rol de quien hace el cambio (se quedaría
      sin acceso). Los demás roles sí se pueden desactivar: dejan de asignarse y sus usuarios quedan inactivos hasta que
      se reactive."""
    if nombre is not None:
        if rol is not None and rol.nombre in PLANTILLAS and nombre != rol.nombre and usuario.rol.nombre != "admin":
            raise errors.rol_base()
        if nombre.lower() in ROLES_RETIRADOS or queries.existe_nombre(db, nombre, rol.id if rol is not None else None):
            raise errors.nombre_duplicado()

    if estado is False and rol is not None:
        if rol.nombre == "admin":
            raise errors.admin_no_se_desactiva()
        if usuario.rol_id == rol.id:
            raise errors.propio_rol()
