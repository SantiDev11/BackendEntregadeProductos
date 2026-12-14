# Consultas a la base de datos del módulo Usuarios
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.alcance import Alcance
from app.core.permisos import ROLES_RETIRADOS
from app.modulos.bodegas.models import Bodega
from app.modulos.facturas.models import Orden
from app.modulos.permisos.models import Permiso
from app.modulos.roles.models import Rol
from app.modulos.usuarios.models import Usuario
from app.modulos.comun.busqueda import coincide


def obtener(db: Session, usuario_id: int) -> Usuario | None:
    """Usuario por id, o None si no existe."""
    return db.get(Usuario, usuario_id)


def obtener_rol(db: Session, rol_id: int) -> Rol | None:
    """Rol por id, o None si no existe."""
    return db.get(Rol, rol_id)


def rol_por_nombre(db: Session, nombre: str) -> Rol:
    """Rol con ese nombre (los roles base existen siempre: los crea el seed)."""
    return db.query(Rol).filter(Rol.nombre == nombre).one()


def obtener_permiso(db: Session, permiso_id: int) -> Permiso | None:
    """Permiso por id, o None si no existe."""
    return db.get(Permiso, permiso_id)


def existe_correo(db: Session, correo: str, excluir_id: int | None = None) -> bool:
    """True si otro usuario ya tiene ese correo (sin distinguir mayúsculas)."""
    query = db.query(Usuario).filter(func.lower(Usuario.correo) == correo.lower())
    if excluir_id is not None:
        query = query.filter(Usuario.id != excluir_id)  # al editar, no compararse consigo mismo
    return query.first() is not None


def existe_documento(db: Session, numero_documento: str, excluir_id: int | None = None) -> bool:
    """True si otro usuario ya tiene ese número de documento."""
    query = db.query(Usuario).filter(Usuario.numero_documento == numero_documento)
    if excluir_id is not None:
        query = query.filter(Usuario.id != excluir_id)  # al editar, no compararse consigo mismo
    return query.first() is not None


def listar(db: Session, alcance: Alcance, q: str | None, estado: bool | None, rol: str | None, rol_id: int | None,
           page: int, limit: int) -> tuple[int, list[Usuario]]:
    """Devuelve (total que cumple los filtros, usuarios de la página con rol y permisos), ordenados por id.
    Sin las cuentas de empresa (se gestionan en /empresas) ni las de roles retirados (cliente). Todos los filtros van en la
    consulta, antes del COUNT y del LIMIT: cada página trae `limit` filas reales si las hay."""
    ocultos = select(Rol.id).where(Rol.nombre.in_(("empresa", *ROLES_RETIRADOS)))
    query = db.query(Usuario).filter(*alcance.condiciones(Usuario.empresa_id), Usuario.rol_id.not_in(ocultos))
    if alcance.solo_bodegueros:
        query = query.filter(Usuario.rol_id.in_(select(Rol.id).where(Rol.nombre == "bodeguero")))
    if rol:
        query = query.join(Usuario.rol).filter(func.lower(Rol.nombre) == rol.strip().lower())
    if q:
        # contiene, sin importar mayúsculas, tildes ni signos, en nombre o correo
        query = query.filter(coincide(q, Usuario.nombre, Usuario.correo))
    if estado is not None:
        query = query.filter(Usuario.estado == estado)  # si no viene, devuelve activos e inactivos
    if rol_id is not None:
        query = query.filter(Usuario.rol_id == rol_id)

    total = query.count()  # total que cumple los filtros, antes de paginar
    usuarios = (
        # trae rol, permisos y bodegas a cargo de una vez
        query.options(joinedload(Usuario.rol), selectinload(Usuario.permisos), selectinload(Usuario.bodegas_a_cargo))
        .order_by(Usuario.id)
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    return total, usuarios


def permisos_por_ids(db: Session, ids: set[int]) -> list[Permiso]:
    """Permisos cuyos ids están en la lista (los que no existan simplemente no vienen)."""
    return db.query(Permiso).filter(Permiso.id.in_(ids)).all() if ids else []


def tiene_facturas(db: Session, usuario_id: int) -> bool:
    """True si el usuario aparece en alguna factura, como cliente o como emisor."""
    return db.query(Orden).filter(or_(Orden.cliente_id == usuario_id, Orden.bodeguero_id == usuario_id)).first() is not None


def soltar_bodegas(db: Session, usuario_id: int, por: int) -> None:
    """Las bodegas que tenía a cargo quedan sin bodeguero, a la espera de otro. No hace commit."""
    db.query(Bodega).filter(Bodega.bodeguero_id == usuario_id).update({Bodega.bodeguero_id: None, Bodega.actualizado_por: por},
                                                                      synchronize_session=False)
