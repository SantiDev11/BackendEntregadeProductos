# Consultas a la base de datos del módulo Facturas
from sqlalchemy import and_, collate, func, or_, select
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.alcance import Alcance
from app.modulos.bodegas.models import Bodega
from app.modulos.comun.busqueda import coincide
from app.modulos.empresas.models import Empresa
from app.modulos.facturas.emisor import PREFIJO_FACTURA, RESOLUCION
from app.modulos.facturas.models import ConsecutivoFactura, Orden
from app.modulos.tipos.models import Tipo


def consulta_completa(db: Session):
    """Consulta de órdenes con bodegas, bodeguero, empresa y líneas cargados de una vez."""
    return db.query(Orden).options(
        joinedload(Orden.bodega), joinedload(Orden.bodega_destino), joinedload(Orden.bodeguero), joinedload(Orden.empresa),
        selectinload(Orden.detalles)
    )


def obtener_completa(db: Session, factura_id: int) -> Orden | None:
    """Factura por id con todo lo necesario para la respuesta, o None si no existe."""
    return consulta_completa(db).filter(Orden.id == factura_id).first()


def condiciones_visibles(alcance: Alcance) -> list:
    """Condiciones de "facturas que puede ver" el usuario (la misma regla de helpers.puede_ver_factura):
    - admin, empresa y roles personalizados: todas las de su alcance. El bodeguero: de esas, las que creó y los traslados
      hacia las bodegas que tiene a cargo hoy.
    - cliente (rol retirado): las que creó + las que son para él, de cualquier empresa."""
    usuario_id = alcance.usuario.id
    creadas = Orden.bodeguero_id == usuario_id  # bodeguero_id = quien creó la factura
    if alcance.usuario.rol.nombre == "cliente":
        return [or_(creadas, Orden.cliente_id == usuario_id)]
    condiciones = alcance.condiciones(Orden.empresa_id)
    if alcance.ve_toda_la_empresa:
        return condiciones
    a_cargo = select(Bodega.id).where(Bodega.bodeguero_id == usuario_id)
    return [*condiciones, or_(creadas, and_(Orden.tipo_factura == "traslado", Orden.bodega_destino_id.in_(a_cargo)))]


def dato_cliente(campo: str):
    """Un dato del cliente de la factura (nombre, numero_documento...) como texto, para buscar o comparar."""
    return collate(Orden.adquiriente_datos[campo].as_string(), "utf8mb4_unicode_ci")  # el JSON distingue tildes y mayúsculas


def listar(db: Session, alcance: Alcance, q: str | None, estado: str | None, tipo_factura: str | None,
           page: int, limit: int) -> tuple[int, list[Orden]]:
    """Devuelve (total que cumple los filtros, facturas de la página), de la más reciente a la más antigua.
    Solo trae las facturas que el usuario puede ver según `alcance`. `q` busca en el número, el cliente (nombre o
    documento) y la empresa (sin importar mayúsculas, tildes ni signos)."""
    query = (db.query(Orden).outerjoin(Empresa, Orden.empresa_id == Empresa.id)
             .filter(*condiciones_visibles(alcance)))
    if q:
        query = query.filter(coincide(q, Orden.numero, dato_cliente("nombre"), dato_cliente("numero_documento"),
                                      Empresa.razon_social))
    if estado:
        query = query.filter(Orden.estado_orden == estado)
    if tipo_factura:
        query = query.filter(Orden.tipo_factura == tipo_factura)

    total = query.count()  # total que cumple los filtros, antes de paginar
    ordenes = (
        query.options(joinedload(Orden.bodega), joinedload(Orden.bodega_destino), joinedload(Orden.bodeguero),
                      joinedload(Orden.empresa))
        .order_by(Orden.id.desc())
        .offset((page - 1) * limit)
        .limit(limit)
        .all()
    )
    return total, ordenes


def obtener_bodega(db: Session, bodega_id: int) -> Bodega | None:
    """Bodega por id, o None si no existe."""
    return db.get(Bodega, bodega_id)


def tipos_por_ids(db: Session, ids: set[int]) -> list[Tipo]:
    """Tipos cuyos ids están en la lista (los que no existan simplemente no vienen)."""
    return db.query(Tipo).filter(Tipo.id.in_(ids)).all()


def tipo_por_nombre(db: Session, bodega_id: int, nombre: str) -> Tipo | None:
    """Tipo de esa bodega con ese nombre (sin distinguir mayúsculas), o None. Si hay uno activo, ese primero."""
    return (db.query(Tipo).filter(Tipo.bodega_id == bodega_id, func.lower(Tipo.nombre) == nombre.lower())
            .order_by(Tipo.estado.desc(), Tipo.id).first())


def bodegas_destino(db: Session, alcance: Alcance, origen: Bodega | None) -> list[Bodega]:
    """Bodegas activas del alcance del usuario. Con la bodega de origen: solo las de su misma empresa, sin ella."""
    query = db.query(Bodega).options(joinedload(Bodega.bodeguero)).filter(
        *alcance.condiciones(Bodega.empresa_id), Bodega.estado.is_(True))
    if origen is not None:
        query = query.filter(Bodega.id != origen.id, Bodega.empresa_id.is_not_distinct_from(origen.empresa_id))
    return query.order_by(Bodega.nombre, Bodega.id).all()


def siguiente_consecutivo(db: Session, empresa_id: int | None) -> int:
    """Siguiente consecutivo de la empresa en el prefijo actual (empieza en el rango_desde de la resolución).
    Deja bloqueado el contador de la empresa hasta el commit: si otra petición numera al mismo tiempo, espera su turno.
    Un número ya entregado no se vuelve a usar, aunque la factura se elimine."""
    serie = empresa_id or 0
    # El máximo ya guardado solo importa si el contador no existe o quedó atrás (facturas que el backfill pasó a la empresa).
    # Puede ser una lectura vieja, pero nunca mayor que el contador de una factura numerada aquí
    ultimo = db.query(func.max(Orden.consecutivo)).filter(
        Orden.prefijo == PREFIJO_FACTURA,
        Orden.empresa_id.is_(None) if empresa_id is None else Orden.empresa_id == empresa_id,
    ).scalar()
    usado = ultimo or RESOLUCION["rango_desde"] - 1

    contador = insert(ConsecutivoFactura).values(serie=serie, prefijo=PREFIJO_FACTURA, ultimo=usado + 1)
    db.execute(contador.on_duplicate_key_update(ultimo=func.greatest(ConsecutivoFactura.ultimo, usado) + 1))
    return db.execute(select(ConsecutivoFactura.ultimo).where(
        ConsecutivoFactura.serie == serie, ConsecutivoFactura.prefijo == PREFIJO_FACTURA)).scalar_one()
