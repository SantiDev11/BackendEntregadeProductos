# Consultas a la base de datos del módulo Estadísticas (conteos y sumas sobre las facturas).
# Todas reciben `condiciones`: el periodo y el filtro de dueño (qué facturas puede contar el usuario).
from datetime import date, datetime, time

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.orm import Session, aliased

from app.core.alcance import Alcance
from app.modulos.bodegas.models import Bodega
from app.modulos.empresas.models import Empresa
from app.modulos.facturas.models import Orden, OrdenDetalle
from app.modulos.facturas.queries import condiciones_visibles, dato_cliente
from app.modulos.roles.models import Rol
from app.modulos.tipos.models import Tipo
from app.modulos.usuarios.models import Usuario

# Estados de la factura
PENDIENTE, COMPLETADA, RECHAZADA = "pendiente", "completada", "rechazada"
GRUPOS = {"pendientes": PENDIENTE, "completadas": COMPLETADA, "rechazadas": RECHAZADA}  # valores del filtro ?estado=
# Lo facturado: solo las ventas completadas (un traslado mueve productos, pero no es una venta)
VENDIDA = and_(Orden.tipo_factura == "venta", Orden.estado_orden == COMPLETADA)
SIN_MOTIVO = "Sin motivo"  # rechazadas antes de que el motivo fuera obligatorio


def fin_del_dia(dia: date) -> datetime:
    return datetime.combine(dia, time.max.replace(microsecond=0))


def condiciones_facturas(alcance: Alcance, desde: date | None, hasta: date | None) -> list:
    """Facturas emitidas entre `desde` y `hasta` (ambos incluidos; el que sea None no limita) que el usuario puede ver
    (la misma regla de dueño de GET /facturas). Sin ninguno: todo el histórico."""
    condiciones = condiciones_visibles(alcance)
    if desde is not None:
        condiciones = [*condiciones, Orden.fecha_emision >= datetime.combine(desde, time.min)]
    if hasta is not None:
        condiciones = [*condiciones, Orden.fecha_emision <= fin_del_dia(hasta)]
    return condiciones


def rango_emision(db: Session, condiciones: list) -> tuple[date | None, date | None]:
    """(día de la primera factura, día de la última) de las facturas del panel, o (None, None) si no hay."""
    primera, ultima = db.execute(select(func.min(Orden.fecha_emision), func.max(Orden.fecha_emision)).where(*condiciones)).one()
    return (primera.date() if primera else None), (ultima.date() if ultima else None)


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


def condiciones_panel(alcance: Alcance, perfil: str, f, desde: date | None, hasta: date | None) -> list:
    """Las facturas del panel: el periodo y lo que el usuario puede ver (condiciones_facturas) MÁS los filtros pedidos.
    Los filtros solo reducen: nunca abren algo fuera del alcance. `f` son los Filtros ya validados."""
    condiciones = condiciones_facturas(alcance, desde, hasta)
    if f.bodega_id is not None:
        # Un traslado es de su bodega de origen y de la de destino (en las ventas el destino es null)
        condiciones.append(or_(Orden.bodega_id == f.bodega_id, Orden.bodega_destino_id == f.bodega_id))
    if f.bodeguero_id is not None:
        condiciones.append(Orden.bodeguero_id == f.bodeguero_id)
    if f.tipo_id is not None:
        condiciones.append(Orden.detalles.any(OrdenDetalle.tipo_id == f.tipo_id))
    if f.estado is not None:
        condiciones.append(Orden.empresa_id.in_(select(Empresa.id).where(Empresa.estado == f.estado)) if perfil == "admin"
                           else Orden.estado_orden == GRUPOS[f.estado])
    return condiciones


def solo_tipo(condiciones: list, tipo_factura: str) -> list:
    """Las mismas condiciones, solo para las ventas o solo para los traslados."""
    return [*condiciones, Orden.tipo_factura == tipo_factura]


def _sumar(estado: str):
    """Cuántas de las facturas agrupadas están en ese estado."""
    return func.coalesce(func.sum(case((Orden.estado_orden == estado, 1), else_=0)), 0)


def _facturado():
    """Suma en $ (total con IVA) de las ventas completadas."""
    return func.coalesce(func.sum(case((VENDIDA, Orden.total), else_=0)), 0)


def _agrupadas(columna, condiciones: list):
    """Subconsulta {clave, total, completadas, rechazadas, pendientes, facturado} de las facturas, agrupadas por la columna."""
    return (select(columna.label("clave"), func.count(Orden.id).label("total"), _sumar(COMPLETADA).label("completadas"),
                   _sumar(RECHAZADA).label("rechazadas"), _sumar(PENDIENTE).label("pendientes"),
                   _facturado().label("facturado"))
            .where(*condiciones).group_by(columna).subquery())


# ===== ADMIN =====

def por_empresa(db: Session, alcance: Alcance, condiciones: list, estado: str | None) -> list[tuple]:
    """[(id, empresa, bodegas, facturas, completadas, rechazadas, facturado)] de todas las empresas, aunque no tengan
    facturas: las de más facturas primero."""
    n = _agrupadas(Orden.empresa_id, condiciones)
    bodegas = select(func.count(Bodega.id)).where(Bodega.empresa_id == Empresa.id).correlate(Empresa).scalar_subquery()
    total = func.coalesce(n.c.total, 0)
    consulta = (select(Empresa.id, Empresa.razon_social, bodegas, total, func.coalesce(n.c.completadas, 0),
                       func.coalesce(n.c.rechazadas, 0), func.coalesce(n.c.facturado, 0))
                .outerjoin(n, n.c.clave == Empresa.id).where(*alcance.condiciones(Empresa.id)))
    if estado is not None:
        consulta = consulta.where(Empresa.estado == estado)
    return db.execute(consulta.order_by(total.desc(), Empresa.razon_social, Empresa.id)).all()


def empresas_por_estado(db: Session, hasta: date | None) -> dict[str, int]:
    """{estado: empresas} de las registradas hasta ese día (None: todas). El estado es el de hoy."""
    consulta = select(Empresa.estado, func.count(Empresa.id)).group_by(Empresa.estado)
    if hasta is not None:
        consulta = consulta.where(Empresa.creado_en <= fin_del_dia(hasta))
    return dict(db.execute(consulta).all())


def clientes_atendidos(db: Session, hasta: date | None) -> int:
    """Clientes distintos (por su documento) de las ventas hasta ese día (None: todas)."""
    cliente = func.coalesce(dato_cliente("numero_documento"), dato_cliente("nombre"))
    consulta = select(func.count(cliente.distinct())).where(Orden.tipo_factura == "venta")
    if hasta is not None:
        consulta = consulta.where(Orden.fecha_emision <= fin_del_dia(hasta))
    return db.scalar(consulta)


# ===== EMPRESA =====

def por_bodega(db: Session, alcance: Alcance, condiciones: list, bodega_id: int | None) -> list[tuple]:
    """[(id, bodega, bodeguero a cargo, facturas, completadas, rechazadas, pendientes)] de las bodegas de la empresa, aunque
    no tengan facturas."""
    n = _agrupadas(Orden.bodega_id, condiciones)
    total = func.coalesce(n.c.total, 0)
    consulta = (select(Bodega.id, Bodega.nombre, Usuario.nombre, total, func.coalesce(n.c.completadas, 0),
                       func.coalesce(n.c.rechazadas, 0), func.coalesce(n.c.pendientes, 0))
                .outerjoin(Usuario, Bodega.bodeguero_id == Usuario.id)
                .outerjoin(n, n.c.clave == Bodega.id).where(*alcance.condiciones(Bodega.empresa_id)))
    if bodega_id is not None:
        consulta = consulta.where(Bodega.id == bodega_id)
    return db.execute(consulta.order_by(total.desc(), Bodega.nombre, Bodega.id)).all()


def motivos_rechazo(db: Session, condiciones: list, limite: int = 5) -> tuple[list[tuple[str, int]], int]:
    """([(motivo, cantidad)] de los más repetidos, total de rechazadas). Los motivos iguales se agrupan sin importar
    mayúsculas ni espacios al inicio o al final (la intercalación de MySQL no distingue mayúsculas)."""
    motivo = func.coalesce(func.nullif(func.trim(Orden.motivo_rechazo), ""), SIN_MOTIVO)
    rechazadas = (*condiciones, Orden.estado_orden == RECHAZADA)
    cantidad = func.count(Orden.id)
    filas = db.execute(select(func.min(motivo), cantidad).where(*rechazadas).group_by(motivo)
                       .order_by(cantidad.desc(), func.min(motivo)).limit(limite)).all()
    total = db.scalar(select(func.count(Orden.id)).where(*rechazadas))
    return [(m, int(c)) for m, c in filas], int(total or 0)


def por_bodeguero(db: Session, alcance: Alcance, condiciones: list, bodeguero_id: int | None) -> list[tuple]:
    """[(id, nombre, facturas, completadas, facturado)] de los bodegueros de la empresa, aunque no hayan creado facturas."""
    n = _agrupadas(Orden.bodeguero_id, condiciones)
    consulta = (select(Usuario.id, Usuario.nombre, func.coalesce(n.c.total, 0), func.coalesce(n.c.completadas, 0),
                       func.coalesce(n.c.facturado, 0))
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


def _producto():
    """Nombre del producto de la línea: su tipo o, si es un producto libre, el nombre con el que se emitió."""
    return func.coalesce(Tipo.nombre, OrdenDetalle.producto_nombre, func.trim(OrdenDetalle.descripcion))


def productos_facturados(db: Session, condiciones: list) -> list[tuple[str, object, object]]:
    """[(producto, unidades, monto)] de las ventas completadas, del que más facturó al que menos. El producto es el tipo de
    la línea; los productos libres se agrupan por su nombre. El monto es el total de las líneas (con IVA)."""
    nombre = _producto()
    monto = func.sum(OrdenDetalle.total)
    return db.execute(select(nombre, func.sum(OrdenDetalle.cantidad), monto).select_from(OrdenDetalle)
                      .join(Orden, OrdenDetalle.orden_id == Orden.id).outerjoin(Tipo, OrdenDetalle.tipo_id == Tipo.id)
                      .where(*condiciones, VENDIDA)
                      .group_by(OrdenDetalle.tipo_id, nombre).order_by(monto.desc(), nombre)).all()


# ===== BODEGUERO =====

def por_tipo(db: Session, condiciones: list, tipo_id: int | None) -> list[tuple]:
    """[(producto, facturas, completadas, rechazadas)], también los libres: cada factura cuenta una vez por producto, aunque
    lo repita en sus líneas."""
    def facturas(estado):
        return func.count(case((Orden.estado_orden == estado, Orden.id)).distinct())

    total, nombre = func.count(Orden.id.distinct()), _producto()
    consulta = (select(nombre, total, facturas(COMPLETADA), facturas(RECHAZADA)).select_from(OrdenDetalle)
                .join(Orden, OrdenDetalle.orden_id == Orden.id).outerjoin(Tipo, OrdenDetalle.tipo_id == Tipo.id)
                .where(*condiciones))
    if tipo_id is not None:
        consulta = consulta.where(OrdenDetalle.tipo_id == tipo_id)
    return db.execute(consulta.group_by(OrdenDetalle.tipo_id, nombre).order_by(total.desc(), nombre)).all()


def ultimas_rechazadas(db: Session, condiciones: list, limite: int = 5) -> list[tuple]:
    """[(id, número, cliente o None si es un traslado, motivo, fecha del rechazo)], de la más reciente a la más antigua."""
    fecha = func.coalesce(Orden.fecha_respuesta, Orden.fecha_emision)
    return db.execute(select(Orden.id, Orden.numero, dato_cliente("nombre"), Orden.motivo_rechazo, fecha)
                      .where(*condiciones, Orden.estado_orden == RECHAZADA)
                      .order_by(fecha.desc(), Orden.id.desc()).limit(limite)).all()


# ===== TRASLADOS =====

def rutas_traslados(db: Session, condiciones: list, limite: int = 10) -> list[tuple]:
    """[(id origen, origen, id destino, destino, total, pendientes, completados, rechazados)], de la ruta con más traslados a
    la que menos. `condiciones`: solo los traslados."""
    origen, destino, total = aliased(Bodega), aliased(Bodega), func.count(Orden.id)
    return db.execute(select(origen.id, origen.nombre, destino.id, destino.nombre, total, _sumar(PENDIENTE), _sumar(COMPLETADA),
                             _sumar(RECHAZADA)).select_from(Orden)
                      .join(origen, Orden.bodega_id == origen.id).join(destino, Orden.bodega_destino_id == destino.id)
                      .where(*condiciones).group_by(origen.id, origen.nombre, destino.id, destino.nombre)
                      .order_by(total.desc(), origen.nombre, destino.nombre, origen.id, destino.id).limit(limite)).all()


def traslados_rechazados(db: Session, condiciones: list, limite: int = 5) -> list[tuple]:
    """[(id, número, origen, destino, motivo, fecha del rechazo)], del más reciente al más antiguo. `condiciones`: solo los
    traslados."""
    origen, destino = aliased(Bodega), aliased(Bodega)
    fecha = func.coalesce(Orden.fecha_respuesta, Orden.fecha_emision)
    return db.execute(select(Orden.id, Orden.numero, origen.nombre, destino.nombre, Orden.motivo_rechazo, fecha).select_from(Orden)
                      .outerjoin(origen, Orden.bodega_id == origen.id).outerjoin(destino, Orden.bodega_destino_id == destino.id)
                      .where(*condiciones, Orden.estado_orden == RECHAZADA)
                      .order_by(fecha.desc(), Orden.id.desc()).limit(limite)).all()


# ===== COMÚN =====

def por_dia(db: Session, condiciones: list) -> dict[date, tuple]:
    """{día de emisión: (facturas, pendientes, completadas, rechazadas, facturado)}."""
    dia = func.date(Orden.fecha_emision)
    filas = db.execute(select(dia, func.count(Orden.id), _sumar(PENDIENTE), _sumar(COMPLETADA), _sumar(RECHAZADA), _facturado())
                       .where(*condiciones).group_by(dia)).all()
    return {d: (int(n), int(p), int(c), int(r), facturado) for d, n, p, c, r, facturado in filas}


# ===== OPCIONES DE LOS FILTROS =====
# [(id, nombre)] por nombre. No dependen del periodo ni de los demás filtros.

def opciones_empresas(db: Session) -> list[tuple]:
    return db.execute(select(Empresa.id, Empresa.razon_social).order_by(Empresa.razon_social, Empresa.id)).all()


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
