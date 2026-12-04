# Lógica de cada endpoint de Facturas. El router solo recibe la petición y llama a estas funciones.
from sqlalchemy.orm import Session

from app.core.alcance import Alcance
from app.modulos.clientes.schemas import ClienteOpcion, ClientePaginado
from app.modulos.facturas import errors, helpers, queries
from app.modulos.empresas.models import Empresa
from app.modulos.facturas.emisor import MONEDA
from app.modulos.facturas.helpers import ahora, cargar_factura, get_factura_or_404, numerar, sellar, validar
from app.modulos.facturas.models import FILTRO_ESTADOS, Orden
from app.modulos.facturas.pdf import generar_pdf
from app.modulos.facturas.schemas import (FacturaCreate, FacturaPaginado, FacturaResumen, FacturaUpdate, FirmaIn,
                                          RechazoIn)
from app.modulos.usuarios.models import Usuario


def listar_facturas(q: str | None, estado: str | None, page: int, limit: int, db: Session, alcance: Alcance):
    """Lista las facturas. El cliente solo ve las suyas (y no los borradores)."""
    estados = None
    if estado is not None:
        estado = estado.strip().lower()
        if estado not in FILTRO_ESTADOS:
            raise errors.estado_filtro_invalido()
        estados = FILTRO_ESTADOS[estado]  # "completada" = firmada + recibida

    # El dueño sale del token: admin todas, empresa las suyas, cliente las suyas, los demás solo las que crearon
    total, ordenes = queries.listar(db, alcance, q=q, estados=estados, page=page, limit=limit)
    return FacturaPaginado(
        data=[FacturaResumen(**helpers.factura_resumen(o)) for o in ordenes],
        total=total, page=page, limit=limit,
    )


def listar_clientes_para_facturar(q: str | None, page: int, limit: int, db: Session, usuario: Usuario):
    """DEPRECATED (GET /facturas/clientes): usar clientes.services.buscar_clientes."""
    total, clientes = queries.listar_clientes(db, q=q, page=page, limit=limit)
    return ClientePaginado(
        data=[ClienteOpcion.model_validate(c) for c in clientes],
        total=total, page=page, limit=limit,
    )


def obtener_factura(factura_id: int, db: Session, usuario: Usuario):
    """Devuelve una factura por su id (con las reglas de visibilidad del cliente)."""
    return helpers.factura_salida(get_factura_or_404(db, factura_id, usuario))


def descargar_pdf(factura_id: int, db: Session, usuario: Usuario) -> tuple[str, bytes]:
    """Genera el PDF de la factura. Devuelve (número de la factura, contenido del PDF)."""
    orden = get_factura_or_404(db, factura_id, usuario)
    return orden.numero, generar_pdf(helpers.factura_salida(orden))


def crear_factura(datos: FacturaCreate, db: Session, usuario: Usuario):
    """Crea la factura en estado emitida, con su número, sus líneas, sus totales y su CUFE."""
    encontrado = validar(db, cliente_id=datos.cliente_id, bodega_id=datos.bodega_id, usuario=usuario, lineas=datos.detalle)
    cliente, bodega = encontrado["cliente"], encontrado["bodega"]

    orden = Orden(
        fecha_emision=ahora(),
        fecha_vencimiento=datos.fecha_vencimiento,
        moneda=MONEDA,
        forma_pago=datos.forma_pago,
        medio_pago=datos.medio_pago or None,
        bodega_id=datos.bodega_id,
        cliente_id=cliente.id,
        bodeguero_id=usuario.id,
        empresa_id=bodega.empresa_id,  # la factura es de la empresa de su bodega
        emisor_datos=helpers.datos_emisor(bodega.empresa),  # el emisor es la empresa de la bodega
        adquiriente_datos=helpers.datos_adquiriente(cliente),
        observaciones=datos.observaciones or None,
        estado_orden="emitida",
        detalles=helpers.armar_detalles(datos.detalle, usuario.id),
        creado_por=usuario.id,
        actualizado_por=usuario.id,
    )
    numerar(db, orden, bodega.empresa_id)
    sellar(orden)
    db.add(orden)
    db.commit()
    return cargar_factura(db, orden.id)


def actualizar_factura(datos: FacturaUpdate, factura_id: int, db: Session, usuario: Usuario):
    """Edita una factura en estado emitida y recalcula totales y CUFE. Si pasa a la bodega de otra empresa (solo el admin
    puede), recibe el siguiente número de esa empresa."""
    orden = get_factura_or_404(db, factura_id, usuario)
    cambios = datos.model_dump(exclude_none=True, exclude={"detalle"})

    # Las líneas se revisan contra la bodega en la que va a quedar la factura: las nuevas si llegan; si solo cambia la
    # bodega, las actuales deben servir en la nueva
    lineas = datos.detalle if datos.detalle is not None else (orden.detalles if "bodega_id" in cambios else None)
    encontrado = validar(db, orden=orden, estados=("emitida",), cliente_id=cambios.get("cliente_id"),
                         bodega_id=cambios.get("bodega_id"), usuario=usuario, lineas=lineas,
                         ya_estaban={d.tipo_id for d in orden.detalles})
    if "cliente" in encontrado:
        orden.adquiriente_datos = helpers.datos_adquiriente(encontrado["cliente"])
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
        orden.detalles = helpers.armar_detalles(datos.detalle, usuario.id)  # reemplaza todas las líneas

    if cambia_empresa:
        orden.emisor_datos = helpers.datos_emisor(db.get(Empresa, orden.empresa_id) if orden.empresa_id else None)
        numerar(db, orden, orden.empresa_id)  # su número era de la otra empresa
    sellar(orden)
    orden.actualizado_por = usuario.id
    db.commit()
    return cargar_factura(db, factura_id)


def entregar_factura(factura_id: int, db: Session, usuario: Usuario):
    orden = get_factura_or_404(db, factura_id, usuario)
    validar(orden=orden, estados=("emitida",))
    orden.estado_orden = "entregada"
    orden.fecha_entrega = ahora()
    orden.actualizado_por = usuario.id
    db.commit()
    return cargar_factura(db, factura_id)


def aceptar_factura(datos: FirmaIn, factura_id: int, db: Session, usuario: Usuario):
    orden = get_factura_or_404(db, factura_id, usuario)
    validar(orden=orden, cliente_que_responde=usuario, estados=("entregada",))
    orden.estado_orden = "firmada"
    orden.firma = datos.firma
    orden.fecha_respuesta = ahora()
    orden.actualizado_por = usuario.id
    db.commit()
    return cargar_factura(db, factura_id)


def rechazar_factura(datos: RechazoIn, factura_id: int, db: Session, usuario: Usuario):
    orden = get_factura_or_404(db, factura_id, usuario)
    validar(orden=orden, cliente_que_responde=usuario, estados=("entregada",))
    orden.estado_orden = "rechazada"
    orden.motivo_rechazo = datos.motivo_rechazo
    orden.fecha_respuesta = ahora()
    orden.actualizado_por = usuario.id
    db.commit()
    return cargar_factura(db, factura_id)


def recibir_factura(factura_id: int, db: Session, usuario: Usuario):
    orden = get_factura_or_404(db, factura_id, usuario)
    validar(orden=orden, estados=("firmada",))
    orden.estado_orden = "recibida"
    orden.fecha_recepcion = ahora()
    orden.actualizado_por = usuario.id
    db.commit()
    return cargar_factura(db, factura_id)


def eliminar_factura(factura_id: int, db: Session, usuario: Usuario):
    orden = get_factura_or_404(db, factura_id, usuario)
    validar(orden=orden, estados=("emitida",))
    db.delete(orden)  # las líneas se borran en cascada
    db.commit()
