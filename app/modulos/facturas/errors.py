# Errores del módulo Facturas: los mensajes, las funciones que los lanzan y los ejemplos que muestra /docs.
from app.core.docs import respuesta_error
from app.core.errors import error_422, error_400, error_403, error_404
from app.modulos.facturas.schemas import (MSG_FIRMA_FORMATO, MSG_FIRMA_GRANDE, MSG_MOTIVO_CORTO, MSG_MOTIVO_FALTA, MSG_MOTIVO_LARGO, MSG_NUMERO,
                                          MSG_SIN_PRODUCTO)

# ===== MENSAJES =====

MSG_NO_ENCONTRADA = "Factura no encontrada"
MSG_SOLO_QUIEN_LA_CREO = "Solo quien creó la factura o su empresa puede modificarla"
MSG_SOLO_DESTINO = "Solo el bodeguero de la bodega de destino o la empresa puede completar o rechazar el traslado"
MSG_SIN_PERMISO = "No tiene permiso para esta acción"
MSG_ESTADO_INVALIDO = "La factura no está en un estado válido para esta acción"
MSG_BODEGA = "La bodega indicada no existe, está inactiva o no le pertenece"
MSG_DESTINO = "La bodega de destino no existe, está inactiva o no es de la misma empresa"
MSG_DESTINO_IGUAL = "La bodega de destino debe ser distinta a la de origen"
MSG_TIPOS = "Uno o más tipos no existen"
MSG_TIPOS_BODEGA = "Uno o más tipos no pertenecen a la bodega de la factura"
MSG_TIPOS_INACTIVOS = "Uno o más tipos están inactivos"
MSG_FIRMA_FALTA = "es obligatoria para completar una venta"


# ===== FUNCIONES QUE LANZAN EL ERROR (uso: raise errors.factura_no_encontrada()) =====

def factura_no_encontrada():
    return error_404(MSG_NO_ENCONTRADA)


def solo_quien_la_creo():
    return error_403(MSG_SOLO_QUIEN_LA_CREO)


def solo_el_destino():
    return error_403(MSG_SOLO_DESTINO)


def sin_permiso():
    return error_403(MSG_SIN_PERMISO)


def estado_invalido():
    return error_400(MSG_ESTADO_INVALIDO)


def bodega_invalida():
    return error_400(MSG_BODEGA)


def destino_invalido():
    return error_400(MSG_DESTINO)


def destino_igual_al_origen():
    return error_400(MSG_DESTINO_IGUAL)


def tipos_no_existen():
    return error_400(MSG_TIPOS)


def tipos_de_otra_bodega():
    return error_400(MSG_TIPOS_BODEGA)


def tipos_inactivos():
    return error_400(MSG_TIPOS_INACTIVOS)


def estado_filtro_invalido():
    """422 del filtro ?estado= del listado (mismo formato que los 422 de FastAPI)."""
    return error_422("estado", "debe ser pendiente, completada o rechazada", origen="query")


def tipo_factura_filtro_invalido():
    """422 del filtro ?tipo_factura= del listado."""
    return error_422("tipo_factura", "debe ser venta o traslado", origen="query")


def fecha_vencimiento_obligatoria():
    """422 cuando la forma de pago es crédito y no llega fecha_vencimiento."""
    return error_422("fecha_vencimiento", "es obligatoria cuando la forma de pago es crédito")


def firma_obligatoria():
    """422 al completar una venta sin la firma del cliente."""
    return error_422("firma", MSG_FIRMA_FALTA)


# ===== EJEMPLOS DE ERROR PARA /docs =====

DOC_404 = respuesta_error("No existe la factura o el usuario no puede verla", no_existe=MSG_NO_ENCONTRADA)
DOC_422_ID = respuesta_error("El id de la ruta no es un número", id_invalido="factura_id: tiene un formato inválido")
DOC_400_ESTADO = respuesta_error("La acción no corresponde al estado actual de la factura", estado_invalido=MSG_ESTADO_INVALIDO)
DOC_403_CREAR = respuesta_error("Sin el permiso, o es el `admin`. También al guardar un producto en el catálogo sin el permiso "
                                "`tipos_create`", sin_permiso=MSG_SIN_PERMISO)
DOC_403_LISTAR_DESTINOS = respuesta_error("Sin el permiso", sin_permiso=MSG_SIN_PERMISO)
DOC_403_EDITAR = respuesta_error("Sin el permiso, es el `admin`, o la factura la creó otro usuario",
                                 sin_permiso=MSG_SIN_PERMISO, no_la_creo=MSG_SOLO_QUIEN_LA_CREO)
DOC_403_RESPONDER = respuesta_error("Sin el permiso, es el `admin`, o no le corresponde responder la venta o el traslado",
                                    sin_permiso=MSG_SIN_PERMISO, no_la_creo=MSG_SOLO_QUIEN_LA_CREO, no_es_el_destino=MSG_SOLO_DESTINO)
DOC_422_LISTAR_FACTURAS = respuesta_error(
    "Algún parámetro de la consulta no es válido",
    estado_invalido="estado: debe ser pendiente, completada o rechazada",
    tipo_factura_invalido="tipo_factura: debe ser venta o traslado",
    limit_maximo="limit: debe ser menor o igual a 100",
    page_minimo="page: debe ser mayor o igual a 1",
)
DOC_400_BODEGA = respuesta_error("La bodega de origen no es válida", bodega=MSG_BODEGA)
DOC_400_CREAR = respuesta_error("Bodegas o tipos inválidos", bodega=MSG_BODEGA, destino=MSG_DESTINO,
                             destino_igual=MSG_DESTINO_IGUAL, tipos=MSG_TIPOS, tipos_otra_bodega=MSG_TIPOS_BODEGA, tipos_inactivos=MSG_TIPOS_INACTIVOS)
DOC_422_CREAR = respuesta_error(
    "El cuerpo no cumple las validaciones",
    faltantes="bodega_id: es obligatorio; cliente_nombre: es obligatorio; cliente_documento: es obligatorio; "
              "forma_pago: es obligatorio; medio_pago: es obligatorio; detalle: es obligatorio",
    traslado_sin_destino="bodega_destino_id: es obligatorio",
    linea_sin_producto=f"producto_nombre: {MSG_SIN_PRODUCTO}",
    linea_incompleta="unidad_medida: es obligatorio; cantidad: es obligatorio",
    detalle_vacio="detalle: debe tener al menos 1 elemento(s)",
    cantidad="cantidad: debe ser mayor que 0",
    numero_como_texto=f"cantidad: {MSG_NUMERO}; precio_unitario: {MSG_NUMERO}",
    iva="iva_porcentaje: debe ser 0, 5 o 19",
    credito="fecha_vencimiento: es obligatoria cuando la forma de pago es crédito",
    forma_pago="forma_pago: debe ser contado o credito",
    tipo_factura="tipo_factura: debe ser venta o traslado",
)
DOC_400_ACTUALIZAR = respuesta_error("Estado inválido, o bodegas o tipos inválidos",
    estado_invalido=MSG_ESTADO_INVALIDO, bodega=MSG_BODEGA, destino=MSG_DESTINO, destino_igual=MSG_DESTINO_IGUAL, tipos=MSG_TIPOS,
tipos_otra_bodega=MSG_TIPOS_BODEGA, tipos_inactivos=MSG_TIPOS_INACTIVOS)
DOC_422_ACTUALIZAR = respuesta_error(
    "El id o el cuerpo no cumplen las validaciones",
    id_invalido="factura_id: tiene un formato inválido",
    credito="fecha_vencimiento: es obligatoria cuando la forma de pago es crédito",
    cantidad="cantidad: debe ser mayor que 0",
    numero_como_texto=f"cantidad: {MSG_NUMERO}; precio_unitario: {MSG_NUMERO}",
)
DOC_422_COMPLETAR = respuesta_error(
    "El id o la firma no son válidos",
    id_invalido="factura_id: tiene un formato inválido",
    falta=f"firma: {MSG_FIRMA_FALTA}",
    formato=f"firma: {MSG_FIRMA_FORMATO}",
    grande=f"firma: {MSG_FIRMA_GRANDE}",
)
DOC_422_RECHAZAR = respuesta_error(
    "El motivo no es válido",
    faltante=f"motivo_rechazo: {MSG_MOTIVO_FALTA}",
    corto=f"motivo_rechazo: {MSG_MOTIVO_CORTO}",
    largo=f"motivo_rechazo: {MSG_MOTIVO_LARGO}",
)
