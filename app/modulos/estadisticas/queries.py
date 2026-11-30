# Consultas a la base de datos del módulo Estadísticas (conteos y sumas sobre las facturas).
# Todas reciben `condiciones`: el periodo y el filtro de dueño (qué facturas puede contar el usuario).
from datetime import date, datetime, time

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.core.alcance import Alcance
from app.modulos.bodegas.models import Bodega
from app.modulos.empresas.models import Empresa
from app.modulos.facturas.models import Orden, OrdenDetalle
from app.modulos.facturas.queries import condiciones_visibles
from app.modulos.roles.models import Rol
from app.modulos.tipos.models import Tipo
from app.modulos.usuarios.models import Usuario

# Grupos de estados de la factura (los mismos nombres que usa el filtro ?estado=)
PENDIENTES, COMPLETADAS, RECHAZADAS = ("emitida", "entregada"), ("firmada", "recibida"), ("rechazada",)
GRUPOS = {"pendientes": PENDIENTES, "completadas": COMPLETADAS, "aceptadas": COMPLETADAS, "rechazadas": RECHAZADAS}
SIN_EMPRESA = "Sin empresa"  # facturas anteriores a las empresas
SIN_MOTIVO = "Sin motivo"  # rechazadas antes de que el motivo fuera obligatorio


def condiciones_facturas(alcance: Alcance, desde: date, hasta: date) -> list:
    """Facturas emitidas entre `desde` y `hasta` (ambos incluidos) que el usuario puede ver
    (la misma regla de dueño de GET /facturas)."""
    return [
        Orden.fecha_emision >= datetime.combine(desde, time.min),
        Orden.fecha_emision <= datetime.combine(hasta, time.max.replace(microsecond=0)),
        *condiciones_visibles(alcance),
    ]


def conteo_por_estado(db: Session, condiciones: list) -> dict[str, int]:
    """{estado: cantidad de facturas}."""
    filas = db.query(Orden.estado_orden, func.count(Orden.id)).filter(*condiciones).group_by(Orden.estado_orden).all()
    return {estado: cantidad for estado, cantidad in filas}


def bodegas_del_usuario(db: Session, alcance: Alcance) -> list[int]:
    """Ids de las bodegas del usuario: todas las de su alcance si ve toda la empresa; si no, de las que es dueño."""
    query = db.query(Bodega.id).filter(*alcance.condiciones(Bodega.empresa_id))
    if not alcance.ve_toda_la_empresa:
        query = query.filter(Bodega.bodeguero_id == alcance.usuario.id)
    return [i for (i,) in query.all()]


def obtener_bodega(db: Session, bodega_id: int) -> Bodega | None:
    return db.get(Bodega, bodega_id)


def condiciones_panel(alcance: Alcance, perfil: str, f, desde: date, hasta: date) -> list:
    """Las facturas del panel: el periodo y lo que el usuario puede ver (condiciones_facturas) MÁS los filtros pedidos.
    Los filtros solo reducen: nunca abren algo fuera del alcance. `f` son los Filtros ya validados."""
    condiciones = condiciones_facturas(alcance, desde, hasta)
    if perfil == "cliente":
        condiciones.append(Orden.cliente_id == alcance.usuario.id)  # solo las que son para él
        if f.empresa_id is not None:
            condiciones.append(Orden.empresa_id == f.empresa_id)
    if f.bodega_id is not None:
        condiciones.append(Orden.bodega_id == f.bodega_id)
    if f.bodeguero_id is not None:
        condiciones.append(Orden.bodeguero_id == f.bodeguero_id)
    if f.tipo_id is not None:
        condiciones.append(Orden.detalles.any(OrdenDetalle.tipo_id == f.tipo_id))
    if f.estado is not None:
        condiciones.append(Orden.empresa_id.in_(select(Empresa.id).where(Empresa.estado == f.estado)) if perfil == "admin"
                           else Orden.estado_orden.in_(GRUPOS[f.estado]))
    return condiciones


def _sumar(estados: tuple[str, ...]):
    """Cuántas de las facturas agrupadas están en esos estados."""
    return func.coalesce(func.sum(case((Orden.estado_orden.in_(estados), 1), else_=0)), 0)


def _agrupadas(columna, condiciones: list):
    """Subconsulta {clave, total, completadas, rechazadas} de las facturas, agrupadas por la columna."""
    return (select(columna.label("clave"), func.count(Orden.id).label("total"), _sumar(COMPLETADAS).label("completadas"),
                   _sumar(RECHAZADAS).label("rechazadas")).where(*condiciones).group_by(columna).subquery())


# ===== ADMIN =====

def por_empresa(db: Session, alcance: Alcance, condiciones: list, estado: str | None, limite: int = 10) -> list[tuple]:
    """[(id, empresa, bodegas, facturas, completadas, rechazadas)]: las de más facturas primero, aunque no tengan ninguna."""
    n = _agrupadas(Orden.empresa_id, condiciones)
    bodegas = select(func.count(Bodega.id)).where(Bodega.empresa_id == Empresa.id).correlate(Empresa).scalar_subquery()
    total = func.coalesce(n.c.total, 0)
    consulta = (select(Empresa.id, Empresa.razon_social, bodegas, total, func.coalesce(n.c.completadas, 0),
                       func.coalesce(n.c.rechazadas, 0))
                .outerjoin(n, n.c.clave == Empresa.id).where(*alcance.condiciones(Empresa.id)))
    if estado is not None:
        consulta = consulta.where(Empresa.estado == estado)
    return db.execute(consulta.order_by(total.desc(), Empresa.razon_social, Empresa.id).limit(limite)).all()


def empresas_por_estado(db: Session) -> dict[str, int]:
    return dict(db.execute(select(Empresa.estado, func.count(Empresa.id)).group_by(Empresa.estado)).all())


def clientes_registrados(db: Session) -> int:
    return db.scalar(select(func.count(Usuario.id)).join(Rol, Usuario.rol_id == Rol.id).where(Rol.nombre == "cliente"))


# ===== EMPRESA =====

def por_bodega(db: Session, alcance: Alcance, condiciones: list, bodega_id: int | None) -> list[tuple]:
    """[(id, bodega, bodeguero a cargo, facturas, completadas, rechazadas)] de las bodegas de la empresa, aunque no tengan facturas."""
    n = _agrupadas(Orden.bodega_id, condiciones)
    total = func.coalesce(n.c.total, 0)
    consulta = (select(Bodega.id, Bodega.nombre, Usuario.nombre, total, func.coalesce(n.c.completadas, 0),
                       func.coalesce(n.c.rechazadas, 0))
                .outerjoin(Usuario, Bodega.bodeguero_id == Usuario.id)
                .outerjoin(n, n.c.clave == Bodega.id).where(*alcance.condiciones(Bodega.empresa_id)))
    if bodega_id is not None:
        consulta = consulta.where(Bodega.id == bodega_id)
    return db.execute(consulta.order_by(total.desc(), Bodega.nombre, Bodega.id)).all()


def motivos_rechazo(db: Session, condiciones: list, limite: int = 5) -> tuple[list[tuple[str, int]], int]:
    """([(motivo, cantidad)] de los más repetidos, total de rechazadas). Los motivos iguales se agrupan sin importar
    mayúsculas ni espacios al inicio o al final (la intercalación de MySQL no distingue mayúsculas)."""
    motivo = func.coalesce(func.nullif(func.trim(Orden.motivo_rechazo), ""), SIN_MOTIVO)
    rechazadas = (*condiciones, Orden.estado_orden.in_(RECHAZADAS))
    cantidad = func.count(Orden.id)
    filas = db.execute(select(func.min(motivo), cantidad).where(*rechazadas).group_by(motivo)
                       .order_by(cantidad.desc(), func.min(motivo)).limit(limite)).all()
    total = db.scalar(select(func.count(Orden.id)).where(*rechazadas))
    return [(m, int(c)) for m, c in filas], int(total or 0)


def por_bodeguero(db: Session, alcance: Alcance, condiciones: list, bodeguero_id: int | None) -> list[tuple]:
    """[(id, nombre, facturas, completadas)] de los bodegueros de la empresa, aunque no hayan creado facturas."""
    n = _agrupadas(Orden.bodeguero_id, condiciones)
    consulta = (select(Usuario.id, Usuario.nombre, func.coalesce(n.c.total, 0), func.coalesce(n.c.completadas, 0))
                .join(Rol, Usuario.rol_id == Rol.id).outerjoin(n, n.c.clave == Usuario.id)
                .where(Rol.nombre == "bodeguero", *alcance.condiciones(Usuario.empresa_id)))
    if bodeguero_id is not None:
        consulta = consulta.where(Usuario.id == bodeguero_id)
    return db.execute(consulta).all()


def bodegas_a_cargo(db: Session, usuarios_ids: list[int]) -> dict[int, list[str]]:
    """{id del bodeguero: [nombres de las bodegas que tiene a cargo hoy]}."""
    if not usuarios_ids:
        return {}
    a_cargo: dict[int, list[str]] = {}
    for usuario_id, nombre in db.execute(select(Bodega.bodeguero_id, Bodega.nombre).where(Bodega.bodeguero_id.in_(usuarios_ids))
                                         .order_by(Bodega.nombre)).all():
        a_cargo.setdefault(usuario_id, []).append(nombre)
    return a_cargo


def unidades_por_tipo(db: Session, condiciones: list) -> list[tuple[str, object]]:
    """[(tipo, unidades vendidas)] de mayor a menor, sin las facturas rechazadas. Las líneas sin tipo no cuentan."""
    cantidad = func.sum(OrdenDetalle.cantidad)
    return db.execute(select(Tipo.nombre, cantidad).select_from(OrdenDetalle)
                      .join(Orden, OrdenDetalle.orden_id == Orden.id).join(Tipo, OrdenDetalle.tipo_id == Tipo.id)
                      .where(*condiciones, Orden.estado_orden.not_in(RECHAZADAS))
                      .group_by(Tipo.id, Tipo.nombre).order_by(cantidad.desc(), Tipo.nombre, Tipo.id)).all()


# ===== BODEGUERO =====

def por_tipo(db: Session, condiciones: list, tipo_id: int | None) -> list[tuple]:
    """[(tipo, facturas, completadas, rechazadas)]: cada factura cuenta una vez por tipo, aunque lo repita en sus líneas."""
    def facturas(estados):
        return func.count(case((Orden.estado_orden.in_(estados), Orden.id)).distinct())

    total = func.count(Orden.id.distinct())
    consulta = (select(Tipo.nombre, total, facturas(COMPLETADAS), facturas(RECHAZADAS)).select_from(OrdenDetalle)
                .join(Orden, OrdenDetalle.orden_id == Orden.id).join(Tipo, OrdenDetalle.tipo_id == Tipo.id).where(*condiciones))
    if tipo_id is not None:
        consulta = consulta.where(Tipo.id == tipo_id)
    return db.execute(consulta.group_by(Tipo.id, Tipo.nombre).order_by(total.desc(), Tipo.nombre, Tipo.id)).all()


def ultimas_rechazadas(db: Session, condiciones: list, limite: int = 5) -> list[tuple]:
    """[(id, número, cliente, motivo, fecha del rechazo)], de la más reciente a la más antigua."""
    fecha = func.coalesce(Orden.fecha_respuesta, Orden.fecha_emision)
    return db.execute(select(Orden.id, Orden.numero, Usuario.nombre, Orden.motivo_rechazo, fecha)
                      .join(Usuario, Orden.cliente_id == Usuario.id)
                      .where(*condiciones, Orden.estado_orden.in_(RECHAZADAS))
                      .order_by(fecha.desc(), Orden.id.desc()).limit(limite)).all()


# ===== CLIENTE =====

def por_proveedora(db: Session, condiciones: list) -> list[tuple]:
    """[(id, empresa, nit, dv, facturas, aceptadas, rechazadas)] de las empresas que le facturaron al cliente."""
    total = func.count(Orden.id)
    return db.execute(select(Orden.empresa_id, func.coalesce(Empresa.razon_social, SIN_EMPRESA), Empresa.nit, Empresa.dv,
                             total, _sumar(COMPLETADAS), _sumar(RECHAZADAS))
                      .select_from(Orden).outerjoin(Empresa, Orden.empresa_id == Empresa.id).where(*condiciones)
                      .group_by(Orden.empresa_id, Empresa.razon_social, Empresa.nit, Empresa.dv)
                      .order_by(total.desc(), Empresa.razon_social)).all()


def ultimos_movimientos(db: Session, condiciones: list, limite: int = 5) -> list[tuple]:
    """[(id, número, empresa, estado, fecha del último cambio)], del más reciente al más antiguo. Los cambios siguen el
    orden emisión -> entrega -> respuesta -> recepción, así que la primera fecha que exista de atrás hacia adelante es la última."""
    fecha = func.coalesce(Orden.fecha_recepcion, Orden.fecha_respuesta, Orden.fecha_entrega, Orden.fecha_emision)
    return db.execute(select(Orden.id, Orden.numero, func.coalesce(Empresa.razon_social, SIN_EMPRESA), Orden.estado_orden, fecha)
                      .outerjoin(Empresa, Orden.empresa_id == Empresa.id).where(*condiciones)
                      .order_by(fecha.desc(), Orden.id.desc()).limit(limite)).all()


def empresas_proveedoras(db: Session, condiciones: list) -> int:
    return db.scalar(select(func.count(Orden.empresa_id.distinct())).where(*condiciones))


# ===== COMÚN =====

def por_dia(db: Session, condiciones: list) -> dict[date, tuple[int, int]]:
    """{día de emisión: (completadas, rechazadas)}."""
    dia = func.date(Orden.fecha_emision)
    filas = db.execute(select(dia, _sumar(COMPLETADAS), _sumar(RECHAZADAS)).where(*condiciones).group_by(dia)).all()
    return {d: (int(c), int(r)) for d, c, r in filas}


# ===== OPCIONES DE LOS FILTROS =====
# [(id, nombre)] por nombre. No dependen del periodo ni de los demás filtros.

def opciones_empresas(db: Session) -> list[tuple]:
    return db.execute(select(Empresa.id, Empresa.razon_social).order_by(Empresa.razon_social, Empresa.id)).all()


def opciones_proveedoras(db: Session, alcance: Alcance) -> list[tuple]:
    """Las empresas que ya le facturaron al cliente (sin contar los borradores, que no ve)."""
    suyas = select(Orden.empresa_id).where(*condiciones_visibles(alcance), Orden.cliente_id == alcance.usuario.id)
    return db.execute(select(Empresa.id, Empresa.razon_social).where(Empresa.id.in_(suyas))
                      .order_by(Empresa.razon_social, Empresa.id)).all()


def opciones_bodegas(db: Session, alcance: Alcance) -> list[tuple]:
    return db.execute(select(Bodega.id, Bodega.nombre).where(*alcance.condiciones(Bodega.empresa_id))
                      .order_by(Bodega.nombre, Bodega.id)).all()


def opciones_bodegueros(db: Session, alcance: Alcance) -> list[tuple]:
    return db.execute(select(Usuario.id, Usuario.nombre).join(Rol, Usuario.rol_id == Rol.id)
                      .where(Rol.nombre == "bodeguero", *alcance.condiciones(Usuario.empresa_id))
                      .order_by(Usuario.nombre, Usuario.id)).all()


def opciones_tipos(db: Session, bodegas_ids: list[int]) -> list[tuple]:
    """Los tipos del catálogo de esas bodegas."""
    return db.execute(select(Tipo.id, Tipo.nombre).where(Tipo.bodega_id.in_(bodegas_ids)).order_by(Tipo.nombre, Tipo.id)).all()
