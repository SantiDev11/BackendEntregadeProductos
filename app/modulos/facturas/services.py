# Lógica de cada endpoint de Facturas. El router solo recibe la petición y llama a estas funciones.
from sqlalchemy.orm import Session

from app.core.alcance import Alcance, alcance_de
from app.modulos.facturas import errors, helpers, queries
from app.modulos.empresas.models import Empresa
from app.modulos.facturas.emisor import MONEDA
from app.modulos.facturas.helpers import ahora, cargar_factura, get_factura_or_404, numerar, sellar, validar
from app.modulos.facturas.models import ESTADOS_ORDEN, TIPOS_FACTURA, Orden
from app.modulos.facturas.pdf import generar_pdf
from app.modulos.facturas.schemas import (BodegaDestinoOut, BodegasDestinoOut, FacturaCreate, FacturaPaginado,
                                          FacturaResumen, FacturaUpdate, FirmaIn, RechazoIn)
from app.modulos.usuarios.models import Usuario


def listar_facturas(q: str | None, estado: str | None, tipo_factura: str | None, page: int, limit: int, db: Session,
                    alcance: Alcance):
    """Lista las facturas que el usuario puede ver. Los filtros vacíos no filtran."""
    estado, tipo_factura = (v.strip().lower() if v else None for v in (estado, tipo_factura))
    if estado and estado not in ESTADOS_ORDEN:
        raise errors.estado_filtro_invalido()
    if tipo_factura and tipo_factura not in TIPOS_FACTURA:
        raise errors.tipo_factura_filtro_invalido()

    # El dueño sale del token: admin todas, empresa las suyas, el bodeguero las que creó, las de sus bodegas y los traslados que recibe
    total, ordenes = queries.listar(db, alcance, q=q, estado=estado, tipo_factura=tipo_factura, page=page, limit=limit)
    return FacturaPaginado(
        data=[FacturaResumen(**helpers.factura_resumen(o)) for o in ordenes],
        total=total, page=page, limit=limit,
    )


def listar_bodegas_destino(bodega_id: int | None, db: Session, usuario: Usuario):
    """Bodegas a las que se puede hacer un traslado (desde bodega_id, si llega)."""
    origen = validar(db, bodega_id=bodega_id, usuario=usuario).get("bodega")
    bodegas = queries.bodegas_destino(db, alcance_de(usuario), origen)
    return BodegasDestinoOut(data=[
        BodegaDestinoOut(id=b.id, nombre=b.nombre, codigo=b.codigo, ciudad=b.ciudad, empresa_id=b.empresa_id,
                         bodeguero_id=b.bodeguero_id, bodeguero_nombre=b.bodeguero.nombre if b.bodeguero else None)
        for b in bodegas])


def obtener_factura(factura_id: int, db: Session, usuario: Usuario):
    """Devuelve una factura por su id (si el usuario puede verla)."""
    return helpers.factura_salida(get_factura_or_404(db, factura_id, usuario))


def descargar_pdf(factura_id: int, db: Session, usuario: Usuario) -> tuple[str, bytes]:
    """Genera el PDF de la factura. Devuelve (número de la factura, contenido del PDF)."""
    orden = get_factura_or_404(db, factura_id, usuario)
    return orden.numero, generar_pdf(helpers.factura_salida(orden))


def crear_factura(datos: FacturaCreate, db: Session, usuario: Usuario):
    """Crea la venta (queda completada) o el traslado (queda pendiente: lo confirma la bodega de destino), con su número, sus
    líneas, sus totales y su CUFE."""
    venta = datos.tipo_factura == "venta"  # en un traslado se ignoran el cliente y el pago; en una venta, el destino
    encontrado = validar(db, bodega_id=datos.bodega_id, bodega_destino_id=None if venta else datos.bodega_destino_id,
                         usuario=usuario, lineas=datos.detalle)
    bodega = encontrado["bodega"]
    tipos = encontrado["tipos"] | helpers.guardar_en_catalogo(db, datos.detalle, bodega, usuario)

    emision = ahora()
    orden = Orden(
        tipo_factura=datos.tipo_factura,
        fecha_emision=emision,
        fecha_vencimiento=datos.fecha_vencimiento if venta else None,
        moneda=MONEDA,
        forma_pago=datos.forma_pago if venta else "contado",
        medio_pago=datos.medio_pago if venta else None,
        bodega_id=datos.bodega_id,
        bodega_destino_id=None if venta else datos.bodega_destino_id,
        bodeguero_id=usuario.id,
        empresa_id=bodega.empresa_id,  # la factura es de la empresa de su bodega
        emisor_datos=helpers.datos_emisor(bodega.empresa),  # el emisor es la empresa de la bodega
        adquiriente_datos=helpers.datos_adquiriente(datos) if venta else {},
        observaciones=datos.observaciones or None,
        estado_orden="completada" if venta else "pendiente",
        fecha_respuesta=emision if venta else None,
        detalles=helpers.armar_detalles(datos.detalle, usuario.id, tipos),
        creado_por=usuario.id,
        actualizado_por=usuario.id,
    )
    numerar(db, orden, bodega.empresa_id)
    sellar(orden)
    db.add(orden)
    db.commit()
    return cargar_factura(db, orden.id)


def actualizar_factura(datos: FacturaUpdate, factura_id: int, db: Session, usuario: Usuario):
    """Edita una factura pendiente y recalcula totales y CUFE. Si pasa a la bodega de otra empresa (solo puede un rol
    personalizado sin empresa), recibe el siguiente número de esa empresa."""
    orden = get_factura_or_404(db, factura_id, usuario)
    venta = orden.tipo_factura == "venta"

    # Los datos del cliente van aparte: se guardan juntos. El teléfono y el correo se pueden borrar ("" o null)
    cliente = {guardado: getattr(datos, campo) for campo, guardado in helpers.CAMPOS_CLIENTE.items()
               if campo in datos.model_fields_set and (getattr(datos, campo) is not None or guardado in ("telefono", "correo"))}
    cambios = datos.model_dump(exclude_none=True, exclude={"detalle", *helpers.CAMPOS_CLIENTE})
    for campo in ("bodega_destino_id",) if venta else ("forma_pago", "medio_pago", "fecha_vencimiento"):
        cambios.pop(campo, None)

    # Las líneas se revisan contra la bodega en la que va a quedar la factura: las nuevas si llegan; si solo cambia la
    # bodega, las actuales deben servir en la nueva. Lo mismo con la bodega de destino de un traslado
    lineas = datos.detalle if datos.detalle is not None else (orden.detalles if "bodega_id" in cambios else None)
    destino = cambios.get("bodega_destino_id", orden.bodega_destino_id if "bodega_id" in cambios else None)
    encontrado = validar(db, orden=orden, quien_edita=usuario, estados=("pendiente",), bodega_id=cambios.get("bodega_id"),
                         bodega_destino_id=destino, usuario=usuario, lineas=lineas,
                         ya_estaban={d.tipo_id for d in orden.detalles})
    actual = orden.adquiriente_datos or {}
    if venta and any(actual.get(guardado) != valor for guardado, valor in cliente.items()):
        # Diccionario nuevo: los datos que traía un cliente registrado (dirección, ciudad...) ya no son de este cliente
        orden.adquiriente_datos = {g: actual.get(g) for g in helpers.CAMPOS_CLIENTE.values()} | cliente
        orden.cliente_id = None
    if "bodega" in encontrado:
        cambios["empresa_id"] = encontrado["bodega"].empresa_id
    cambia_empresa = cambios.get("empresa_id", orden.empresa_id) != orden.empresa_id
    if cambios.get("observaciones") == "":
        cambios["observaciones"] = None  # "" borra las observaciones

    for campo, valor in cambios.items():
        setattr(orden, campo, valor)

    if orden.forma_pago == "credito" and orden.fecha_vencimiento is None:
        raise errors.fecha_vencimiento_obligatoria()

    if datos.detalle is not None:
        bodega = encontrado.get("bodega") or orden.bodega
        tipos = encontrado["tipos"] | helpers.guardar_en_catalogo(db, datos.detalle, bodega, usuario)
        orden.detalles = helpers.armar_detalles(datos.detalle, usuario.id, tipos)  # reemplaza todas las líneas

    if cambia_empresa:
        orden.emisor_datos = helpers.datos_emisor(db.get(Empresa, orden.empresa_id) if orden.empresa_id else None)
        numerar(db, orden, orden.empresa_id)  # su número era de la otra empresa
    sellar(orden)
    orden.actualizado_por = usuario.id
    db.commit()
    return cargar_factura(db, factura_id)


def completar_factura(datos: FirmaIn | None, factura_id: int, db: Session, usuario: Usuario):
    return _responder(factura_id, db, usuario, "completada", firma=datos.firma if datos else None)


def rechazar_factura(datos: RechazoIn, factura_id: int, db: Session, usuario: Usuario):
    return _responder(factura_id, db, usuario, "rechazada", datos.motivo_rechazo)


def _responder(factura_id: int, db: Session, usuario: Usuario, estado: str, motivo: str | None = None,
               firma: str | None = None):
    """Cierra una factura pendiente: completada (venta entregada o traslado recibido, con la firma de quien recibe) o
    rechazada."""
    orden = get_factura_or_404(db, factura_id, usuario)
    validar(orden=orden, quien_responde=usuario, estados=("pendiente",))
    orden.estado_orden = estado
    orden.motivo_rechazo = motivo
    orden.firma = firma
    orden.fecha_respuesta = ahora()
    orden.actualizado_por = usuario.id
    db.commit()
    return cargar_factura(db, factura_id)


def eliminar_factura(factura_id: int, db: Session, usuario: Usuario):
    orden = get_factura_or_404(db, factura_id, usuario)
    validar(orden=orden, quien_edita=usuario, estados=("pendiente",))
    db.delete(orden)  # las líneas se borran en cascada
    db.commit()
