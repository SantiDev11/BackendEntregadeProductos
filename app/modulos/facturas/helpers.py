# Lógica de negocio de las facturas: cálculos, numeración, CUFE simulado, armado de la respuesta
# y validaciones que usan los endpoints. Si algo no se cumple, lanzan el error de errors.py.
import hashlib
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.core.alcance import alcance_de
from app.modulos.facturas import errors, queries
from app.modulos.empresas.models import Empresa
from app.modulos.facturas.emisor import EMISOR, PREFIJO_FACTURA, RESOLUCION, SOFTWARE
from app.modulos.facturas.models import Orden, OrdenDetalle
from app.modulos.usuarios.models import Usuario

CENTAVOS = Decimal("0.01")


def redondear(valor: Decimal) -> Decimal:
    """Redondea a 2 decimales (0.005 -> 0.01)."""
    return Decimal(valor).quantize(CENTAVOS, rounding=ROUND_HALF_UP)


# ===== CÁLCULOS =====

def calcular_linea(cantidad, precio_unitario, descuento_porcentaje, iva_porcentaje) -> dict:
    """Calcula los valores de una línea:
    subtotal = cantidad × precio; descuento = subtotal × % / 100;
    iva = (subtotal − descuento) × % / 100; total = subtotal − descuento + iva."""
    subtotal = redondear(Decimal(cantidad) * Decimal(precio_unitario))
    valor_descuento = redondear(subtotal * Decimal(descuento_porcentaje) / 100)
    valor_iva = redondear((subtotal - valor_descuento) * Decimal(iva_porcentaje) / 100)
    total = subtotal - valor_descuento + valor_iva
    return {"subtotal": subtotal, "valor_descuento": valor_descuento, "valor_iva": valor_iva, "total": total}


def armar_detalles(lineas, usuario_id: int) -> list[OrdenDetalle]:
    """Convierte las líneas recibidas (DetalleIn) en OrdenDetalle con sus valores calculados y quién las creó."""
    detalles = []
    for numero, linea in enumerate(lineas, start=1):
        valores = calcular_linea(linea.cantidad, linea.precio_unitario, linea.descuento_porcentaje, linea.iva_porcentaje)
        detalles.append(OrdenDetalle(
            linea=numero,
            tipo_id=linea.tipo_id,
            descripcion=linea.descripcion,
            unidad_medida=linea.unidad_medida,
            cantidad=linea.cantidad,
            precio_unitario=linea.precio_unitario,
            descuento_porcentaje=linea.descuento_porcentaje,
            iva_porcentaje=linea.iva_porcentaje,
            subtotal=valores["subtotal"],
            iva_valor=valores["valor_iva"],
            total=valores["total"],
            creado_por=usuario_id,
            actualizado_por=usuario_id,
        ))
    return detalles


def actualizar_totales(orden: Orden) -> None:
    """Recalcula los totales de la orden a partir de sus líneas."""
    subtotal = descuento = iva = Decimal("0")
    for d in orden.detalles:
        valores = calcular_linea(d.cantidad, d.precio_unitario, d.descuento_porcentaje, d.iva_porcentaje)
        subtotal += valores["subtotal"]
        descuento += valores["valor_descuento"]
        iva += valores["valor_iva"]
    orden.subtotal = subtotal
    orden.descuento_total = descuento
    orden.impuesto_total = iva
    orden.total = subtotal - descuento + iva


# ===== NUMERACIÓN Y DATOS COPIADOS =====

def formatear_numero(consecutivo: int) -> str:
    """FE + consecutivo con al menos 4 dígitos: FE-0001."""
    return f"{PREFIJO_FACTURA}-{consecutivo:04d}"


def numerar(db: Session, orden: Orden, empresa_id: int | None) -> None:
    """Le da a la orden el siguiente número de la empresa. Va de último, justo antes de guardar: bloquea el contador
    de la empresa hasta el commit."""
    consecutivo = queries.siguiente_consecutivo(db, empresa_id)
    orden.prefijo, orden.consecutivo, orden.numero = PREFIJO_FACTURA, consecutivo, formatear_numero(consecutivo)


def datos_emisor(empresa: Empresa | None) -> dict:
    """Copia de los datos del emisor y de la resolución vigente, que se guarda en la orden al emitirla: si luego la empresa
    cambia sus datos, la factura conserva los de ese momento.
    - Factura de una empresa: los datos de la empresa. Lo que la empresa no registra (ciudad, régimen...) queda en null.
    - Factura sin empresa (anterior a las empresas): el emisor por defecto de emisor.py."""
    if empresa is None:
        return {**EMISOR, "resolucion": dict(RESOLUCION)}
    return {"nit": empresa.nit or "", "dv": empresa.dv or "", "razon_social": empresa.razon_social, "nombre_comercial": None,
            "direccion": empresa.direccion, "ciudad": None, "departamento": None, "telefono": empresa.telefono,
            "correo": empresa.correo, "regimen": None, "responsabilidad_fiscal": None, "resolucion": dict(RESOLUCION)}


def datos_adquiriente(cliente: Usuario) -> dict:
    """Copia de los datos del cliente al momento de emitir (se guarda en la orden)."""
    return {
        "id": cliente.id,
        "nombre": cliente.nombre,
        "tipo_documento": cliente.tipo_documento,
        "numero_documento": cliente.numero_documento,
        "direccion": cliente.direccion,
        "ciudad": cliente.ciudad,
        "telefono": cliente.telefono,
        "correo": cliente.correo,
    }


# ===== VALIDACIÓN ELECTRÓNICA SIMULADA =====

def generar_cufe(orden: Orden) -> str:
    """CUFE SIMULADO: SHA-384 de número, fecha, valores, NIT del emisor y documento del adquiriente."""
    fecha = orden.fecha_emision.strftime("%Y-%m-%d%H:%M:%S")
    nit = orden.emisor_datos.get("nit", "")
    documento = orden.adquiriente_datos.get("numero_documento") or ""
    base = f"{orden.numero}{fecha}{orden.subtotal:.2f}{orden.impuesto_total:.2f}{orden.total:.2f}{nit}{documento}"
    return hashlib.sha384(base.encode("utf-8")).hexdigest()


def texto_qr(orden: Orden) -> str | None:
    """Texto del código QR con los datos principales de la factura."""
    if not orden.cufe:
        return None
    return (f"NumFac:{orden.numero} FecFac:{orden.fecha_emision:%Y-%m-%d} "
            f"NitFac:{orden.emisor_datos.get('nit', '')} DocAdq:{orden.adquiriente_datos.get('numero_documento') or ''} "
            f"ValFac:{orden.subtotal:.2f} ValIva:{orden.impuesto_total:.2f} ValTotFac:{orden.total:.2f} CUFE:{orden.cufe}")


def pie_pagina(orden: Orden) -> str:
    """Texto legal del pie de la factura, con la resolución copiada al emitir."""
    res = orden.emisor_datos.get("resolucion") or RESOLUCION
    return (f"Resolución de facturación N.° {res['numero']} del {res['fecha']}, "
            f"rango {PREFIJO_FACTURA}-{res['rango_desde']} a {PREFIJO_FACTURA}-{res['rango_hasta']}. "
            "Validación electrónica SIMULADA: este documento no tiene validez fiscal ante la DIAN.")


# ===== RESPUESTA =====

def detalle_salida(d: OrdenDetalle) -> dict:
    valores = calcular_linea(d.cantidad, d.precio_unitario, d.descuento_porcentaje, d.iva_porcentaje)
    return {
        "linea": d.linea,
        "tipo_id": d.tipo_id,
        "descripcion": d.descripcion,
        "unidad_medida": d.unidad_medida,
        "cantidad": d.cantidad,
        "precio_unitario": d.precio_unitario,
        "descuento_porcentaje": d.descuento_porcentaje,
        "iva_porcentaje": d.iva_porcentaje,
        "subtotal": valores["subtotal"],
        "valor_descuento": valores["valor_descuento"],
        "valor_iva": valores["valor_iva"],
        "total_linea": valores["total"],
    }


def factura_salida(orden: Orden) -> dict:
    """Arma la factura completa con el formato del contrato."""
    bodega = orden.bodega
    emisor = {k: v for k, v in orden.emisor_datos.items() if k != "resolucion"}
    return {
        "id": orden.id,
        "numero": orden.numero,
        "empresa_id": orden.empresa_id,
        "empresa_nombre": orden.empresa.razon_social if orden.empresa else None,
        "estado": orden.estado_orden,
        "creado_por_id": orden.bodeguero_id,
        "creado_por_nombre": orden.bodeguero.nombre if orden.bodeguero else None,
        "fecha_emision": orden.fecha_emision,
        "fecha_vencimiento": orden.fecha_vencimiento,
        "forma_pago": orden.forma_pago,
        "medio_pago": orden.medio_pago,
        "moneda": orden.moneda,
        "emisor": emisor,
        "adquiriente": orden.adquiriente_datos,
        "bodega": {
            "id": bodega.id, "nombre": bodega.nombre, "codigo": bodega.codigo, "direccion": bodega.direccion,
            "ciudad": bodega.ciudad, "correo": bodega.correo, "recibe_nombre": bodega.recibe_nombre, "recibe_documento": bodega.recibe_documento,
            "recibe_cargo": bodega.recibe_cargo, "recibe_telefono": bodega.recibe_telefono,
        },
        "detalle": [detalle_salida(d) for d in orden.detalles],
        "totales": {
            "subtotal": orden.subtotal,
            "total_descuento": orden.descuento_total,
            "base_gravable": orden.subtotal - orden.descuento_total,
            "total_iva": orden.impuesto_total,
            "total": orden.total,
        },
        "observaciones": orden.observaciones,
        "pie_pagina": pie_pagina(orden),
        "validacion_electronica": {
            "cufe": orden.cufe, "qr": texto_qr(orden), "fecha_validacion": orden.fecha_validacion, "simulada": True,
        },
        "software": dict(SOFTWARE),
        "trazabilidad": {
            "creada_por": orden.bodeguero.nombre if orden.bodeguero else None,
            "bodeguero_id": orden.bodeguero_id,
            "fecha_entrega": orden.fecha_entrega,
            "fecha_respuesta": orden.fecha_respuesta,
            "motivo_rechazo": orden.motivo_rechazo,
            "firma": orden.firma,
            "fecha_recepcion": orden.fecha_recepcion,
        },
    }


def factura_resumen(orden: Orden) -> dict:
    """Una fila del listado."""
    return {
        "id": orden.id,
        "numero": orden.numero,
        "empresa_id": orden.empresa_id,
        "empresa_nombre": orden.empresa.razon_social if orden.empresa else None,
        "estado": orden.estado_orden,
        "fecha_emision": orden.fecha_emision,
        "cliente_id": orden.cliente_id,
        "cliente_nombre": orden.adquiriente_datos.get("nombre", ""),
        "bodega_nombre": orden.bodega.nombre if orden.bodega else "",
        "creado_por_id": orden.bodeguero_id,
        "creado_por_nombre": orden.bodeguero.nombre if orden.bodeguero else None,
        "total": orden.total,
    }


# ===== VALIDACIONES Y REGLAS QUE USAN LOS ENDPOINTS =====


def es_cliente(usuario: Usuario) -> bool:
    return usuario.rol.nombre == "cliente"


def ahora() -> datetime:
    return datetime.now().replace(microsecond=0)  # MySQL DATETIME no guarda microsegundos


def puede_ver_factura(orden: Orden, usuario: Usuario) -> bool:
    """La misma regla de queries.condiciones_visibles, pero sobre una factura ya cargada."""
    creada = orden.bodeguero_id == usuario.id
    if es_cliente(usuario):
        return creada or (orden.cliente_id == usuario.id and orden.estado_orden != "emitida")
    alcance = alcance_de(usuario)
    return alcance.incluye(orden) and (alcance.ve_toda_la_empresa or creada)


def get_factura_or_404(db: Session, factura_id: int, usuario: Usuario) -> Orden:
    """Devuelve la factura si existe y el usuario puede verla; si no es suya responde 404 (no 403),
    para no revelar que existe aunque tenga el link directo."""
    orden = queries.obtener_completa(db, factura_id)
    if orden is None or not puede_ver_factura(orden, usuario):
        raise errors.factura_no_encontrada()
    return orden


def cargar_factura(db: Session, factura_id: int) -> dict:
    """Recarga la factura (con bodega, bodeguero y líneas) para responder después de una acción.
    No aplica el filtro de visibilidad: quien la acaba de crear o modificar siempre recibe el resultado."""
    return factura_salida(queries.obtener_completa(db, factura_id))


def validar(db: Session | None = None, *, orden: Orden | None = None, estados: tuple[str, ...] = (),
            cliente_que_responde: Usuario | None = None, cliente_id: int | None = None, bodega_id: int | None = None,
            usuario: Usuario | None = None, lineas=None, ya_estaban: set[int] = frozenset()) -> dict:
    """El único validador de Facturas: revisa solo lo que se le envía y, si algo no se cumple, lanza el error.
    Devuelve lo que encontró: {"cliente": ..., "bodega": ...} (solo lo que se revisó).
    - orden + cliente_que_responde: solo el cliente de la factura puede aceptarla o rechazarla, ni siquiera el admin en
      su nombre (403).
    - orden + estados: 400 si la factura no está en alguno de esos estados.
    - cliente_id: el adquiriente debe ser un usuario con rol cliente y activo (400).
    - bodega_id (con usuario): la bodega debe existir, estar activa, ser de la empresa del usuario y, si factura un
      bodeguero, ser suya (400).
    - lineas: todos sus tipo_id deben existir y ser de la bodega de la factura (bodega_id o, si no llega, la de la
      orden) o no tener bodega. Un tipo inactivo (por ejemplo, sin stock) no se puede agregar; si ya estaba en la
      factura (ya_estaban), puede quedarse (400)."""
    encontrado = {}

    if orden is not None:
        if cliente_que_responde is not None and orden.cliente_id != cliente_que_responde.id:
            raise errors.solo_el_cliente()
        if estados and orden.estado_orden not in estados:
            raise errors.estado_invalido()

    if cliente_id is not None:
        cliente = queries.cliente_activo(db, cliente_id)
        if cliente is None:
            raise errors.cliente_invalido()
        encontrado["cliente"] = cliente

    if bodega_id is not None:
        bodega = queries.obtener_bodega(db, bodega_id)
        if bodega is None or not bodega.estado or not alcance_de(usuario).incluye(bodega):
            raise errors.bodega_invalida()
        if usuario.rol.nombre == "bodeguero" and bodega.bodeguero_id != usuario.id:
            raise errors.bodega_invalida()
        encontrado["bodega"] = bodega

    ids = {linea.tipo_id for linea in lineas if linea.tipo_id is not None} if lineas is not None else set()
    if ids:
        bodega_de_las_lineas = bodega_id if bodega_id is not None else orden.bodega_id
        tipos = queries.tipos_por_ids(db, ids)
        if len(tipos) != len(ids):
            raise errors.tipos_no_existen()
        if any(t.bodega_id not in (None, bodega_de_las_lineas) for t in tipos):
            raise errors.tipos_de_otra_bodega()
        # Un tipo general (sin bodega) de una empresa solo sirve en las facturas de esa empresa
        empresa_de_la_bodega = queries.obtener_bodega(db, bodega_de_las_lineas).empresa_id
        if any(t.bodega_id is None and t.empresa_id not in (None, empresa_de_la_bodega) for t in tipos):
            raise errors.tipos_de_otra_bodega()
        if any(not t.estado and t.id not in ya_estaban for t in tipos):
            raise errors.tipos_inactivos()

    return encontrado


def sellar(orden: Orden) -> None:
    """Recalcula totales y la validación electrónica simulada (CUFE)."""
    actualizar_totales(orden)
    orden.cufe = generar_cufe(orden)
    orden.fecha_validacion = datetime.now().replace(microsecond=0)
