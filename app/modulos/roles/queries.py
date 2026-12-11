# Consultas a la base de datos del módulo Roles
from sqlalchemy import delete, func, insert, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.permisos import ROLES_RETIRADOS
from app.modulos.bodegas.models import Bodega
from app.modulos.empresas.models import Empresa
from app.modulos.permisos.models import Permiso
from app.modulos.roles.models import Rol
from app.modulos.usuarios.models import Usuario, usuario_permisos
from app.modulos.comun.busqueda import coincide


def obtener(db: Session, rol_id: int) -> Rol | None:
    """Rol por id, o None si no existe."""
    return db.get(Rol, rol_id)


def existe_nombre(db: Session, nombre: str, excluir_id: int | None = None) -> bool:
    """True si ya hay un rol con ese nombre (sin distinguir mayúsculas), sin contar `excluir_id`."""
    query = db.query(Rol).filter(func.lower(Rol.nombre) == nombre.lower())
    if excluir_id is not None:
        query = query.filter(Rol.id != excluir_id)  # al editar, no compararse consigo mismo
    return query.first() is not None


def listar(db: Session, q: str | None, estado: bool | None, page: int, limit: int) -> tuple[int, list[Rol]]:
    """Devuelve (total que cumple los filtros, roles de la página con sus permisos), ordenados por id. Sin los roles retirados."""
    query = db.query(Rol).filter(Rol.nombre.not_in(ROLES_RETIRADOS))
    if q:
        query = query.filter(coincide(q, Rol.nombre))  # contiene, sin importar mayúsculas, tildes ni signos
    if estado is not None:
        query = query.filter(Rol.estado == estado)  # si no viene, devuelve activos e inactivos

    total = query.count()  # total que cumple el filtro, antes de paginar
    roles = (
        query.options(selectinload(Rol.permisos))  # trae los permisos de todos los roles en una sola consulta extra
        .order_by(Rol.id)
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    return total, roles


def permisos_por_ids(db: Session, ids: set[int]) -> list[Permiso]:
    """Permisos cuyos ids están en la lista (los que no existan simplemente no vienen)."""
    return db.query(Permiso).filter(Permiso.id.in_(ids)).all() if ids else []


def tiene_usuarios(db: Session, rol_id: int) -> bool:
    """True si algún usuario tiene este rol."""
    return db.query(Usuario).filter(Usuario.rol_id == rol_id).first() is not None


def desactivar_usuarios(db: Session, rol_id: int, por: int) -> None:
    """Desactiva los usuarios activos del rol y los marca, para reactivar solo esos después. También marca a los que ya
    estaban inactivos por la suspensión de su empresa: si reactivan la empresa, siguen inactivos mientras el rol lo esté.
    Las bodegas que tenían a cargo quedan sin bodeguero (como al desactivar un bodeguero). No hace commit."""
    db.query(Usuario).filter(Usuario.rol_id == rol_id, or_(Usuario.estado.is_(True), Usuario.desactivado_por_empresa.is_(True))).update(
        {Usuario.estado: False, Usuario.desactivado_por_rol: True, Usuario.actualizado_por: por}, synchronize_session=False)
    del_rol = select(Usuario.id).where(Usuario.rol_id == rol_id, Usuario.desactivado_por_rol.is_(True))
    db.query(Bodega).filter(Bodega.bodeguero_id.in_(del_rol)).update({Bodega.bodeguero_id: None, Bodega.actualizado_por: por},
                                                                     synchronize_session=False)


def reactivar_usuarios(db: Session, rol_id: int, por: int) -> None:
    """Vuelve a activar solo los usuarios que desactivó el rol. Si su empresa no está activa (suspendida, pendiente o
    rechazada), pasan a esperar a la empresa: siguen inactivos y los reactivará ella al quedar activa. No hace commit."""
    marcados = (Usuario.rol_id == rol_id, Usuario.desactivado_por_rol.is_(True))
    empresa_no_activa = Usuario.empresa_id.in_(select(Empresa.id).where(Empresa.estado != "activa"))
    db.query(Usuario).filter(*marcados, empresa_no_activa).update(
        {Usuario.desactivado_por_rol: False, Usuario.desactivado_por_empresa: True, Usuario.actualizado_por: por},
        synchronize_session=False)
    db.query(Usuario).filter(*marcados).update(
        {Usuario.estado: True, Usuario.desactivado_por_rol: False, Usuario.actualizado_por: por}, synchronize_session=False)


def propagar_permisos(db: Session, rol_id: int, agregados: set[int], quitados: set[int], por: int) -> None:
    """Aplica a los usuarios que ya tienen el rol (activos o no) solo lo que cambió en su plantilla: les agrega los
    permisos nuevos que no tengan y les quita los retirados. Los permisos extra que se les dieron aparte no se tocan.
    No hace commit."""
    if not agregados and not quitados:
        return
    db.query(Usuario).filter(Usuario.rol_id == rol_id).update({Usuario.actualizado_por: por}, synchronize_session=False)
    del_rol = select(Usuario.id).where(Usuario.rol_id == rol_id)
    if quitados:
        db.execute(delete(usuario_permisos).where(usuario_permisos.c.usuario_id.in_(del_rol),
                                                  usuario_permisos.c.permiso_id.in_(quitados)))
    for permiso_id in agregados:
        ya_lo_tienen = select(usuario_permisos.c.usuario_id).where(usuario_permisos.c.permiso_id == permiso_id)
        faltan = select(Usuario.id, permiso_id).where(Usuario.rol_id == rol_id, Usuario.id.not_in(ya_lo_tienen))
        db.execute(insert(usuario_permisos).from_select(["usuario_id", "permiso_id"], faltan))
