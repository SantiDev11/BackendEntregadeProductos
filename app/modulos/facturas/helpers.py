# Lógica de negocio de las facturas: cálculos, numeración, CUFE simulado, armado de la respuesta
# y validaciones que usan los endpoints. Si algo no se cumple, lanzan el error de errors.py.
import hashlib
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.core.alcance import alcance_de
from app.modulos.facturas import errors, queries
from app.modulos.bodegas.models import Bodega
from app.modulos.empresas.models import Empresa
from app.modulos.facturas.emisor import EMISOR, PREFIJO_FACTURA, RESOLUCION, SOFTWARE
from app.modulos.facturas.models import Orden, OrdenDetalle
from app.modulos.tipos.models import Tipo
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


def armar_detalles(lineas, usuario_id: int, tipos: dict[int, Tipo]) -> list[OrdenDetalle]:
    """Convierte las líneas recibidas (DetalleIn) en OrdenDetalle con sus valores calculados y quién las creó.
    `tipos`: los del catálogo que usan las líneas, por id (el nombre del producto sale de ahí)."""
    detalles = []
    for numero, linea in enumerate(lineas, start=1):
        nombre = tipos[linea.tipo_id].nombre if linea.tipo_id is not None else linea.producto_nombre
        valores = calcular_linea(linea.cantidad, linea.precio_unitario, linea.descuento_porcentaje, linea.iva_porcentaje)
        detalles.append(OrdenDetalle(
            linea=numero,
            tipo_id=linea.tipo_id,
            producto_nombre=nombre,
            descripcion=linea.descripcion or nombre,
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


# Cómo llega cada dato del cliente en la petición -> cómo se guarda en adquiriente_datos
CAMPOS_CLIENTE = {"cliente_nombre": "nombre", "cliente_documento": "numero_documento", "cliente_telefono": "telefono",
                  "cliente_correo": "correo"}


def datos_adquiriente(datos) -> dict:
    """Los datos del cliente ocasional que llegaron al crear la factura (se guardan en la orden)."""
    return {guardado: getattr(datos, campo) for campo, guardado in CAMPOS_CLIENTE.items()}


def guardar_en_catalogo(db: Session, lineas, bodega: Bodega, usuario: Usuario) -> dict[int, Tipo]:
    """Crea como tipos de la bodega los productos libres que llegaron con guardar_en_catalogo y deja su id en la línea (si
    ya existe uno con ese nombre, usa ese). Devuelve los tipos usados, por id. Sin commit: se guardan con la factura."""
    tipos = {}
    for linea in lineas:
        if linea.tipo_id is not None or not linea.guardar_en_catalogo:
            continue
        tipo = queries.tipo_por_nombre(db, bodega.id, linea.producto_nombre)
        if tipo is None:
            tipo = Tipo(nombre=linea.producto_nombre, bodega_id=bodega.id, empresa_id=bodega.empresa_id, estado=True,
                        creado_por=usuario.id, actualizado_por=usuario.id)
            db.add(tipo)
            db.flush()  # para tener su id, y para que otra línea con el mismo nombre lo encuentre
        linea.tipo_id = tipo.id
        tipos[tipo.id] = tipo
    return tipos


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
        "producto_nombre": d.producto_nombre or d.descripcion,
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


def bodega_salida(bodega: Bodega | None) -> dict | None:
    if bodega is None:
        return None
    return {
        "id": bodega.id, "nombre": bodega.nombre, "codigo": bodega.codigo, "direccion": bodega.direccion,
        "ciudad": bodega.ciudad, "correo": bodega.correo, "recibe_nombre": bodega.recibe_nombre,
        "recibe_documento": bodega.recibe_documento, "recibe_cargo": bodega.recibe_cargo,
        "recibe_telefono": bodega.recibe_telefono, "bodeguero_id": bodega.bodeguero_id,
    }


def factura_salida(orden: Orden) -> dict:
    """Arma la factura completa con el formato del contrato."""
    cliente = orden.adquiriente_datos or {}  # vacío en los traslados
    emisor = {k: v for k, v in orden.emisor_datos.items() if k != "resolucion"}
    return {
        "id": orden.id,
        "numero": orden.numero,
        "empresa_id": orden.empresa_id,
        "empresa_nombre": orden.empresa.razon_social if orden.empresa else None,
        "tipo_factura": orden.tipo_factura,
        "estado": orden.estado_orden,
        "creado_por_id": orden.bodeguero_id,
        "creado_por_nombre": orden.bodeguero.nombre if orden.bodeguero else None,
        "fecha_emision": orden.fecha_emision,
        "fecha_vencimiento": orden.fecha_vencimiento,
        "forma_pago": orden.forma_pago,
        "medio_pago": orden.medio_pago,
        "moneda": orden.moneda,
        "emisor": emisor,
        "adquiriente": cliente or None,
        **{campo: cliente.get(guardado) for campo, guardado in CAMPOS_CLIENTE.items()},
        "bodega": bodega_salida(orden.bodega),
        "bodega_destino": bodega_salida(orden.bodega_destino),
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
            "fecha_respuesta": orden.fecha_respuesta,
            "motivo_rechazo": orden.motivo_rechazo,
            "firma": orden.firma,
        },
    }


def factura_resumen(orden: Orden) -> dict:
    """Una fila del listado."""
    cliente = orden.adquiriente_datos or {}  # vacío en los traslados
    return {
        "id": orden.id,
        "numero": orden.numero,
        "empresa_id": orden.empresa_id,
        "empresa_nombre": orden.empresa.razon_social if orden.empresa else None,
        "tipo_factura": orden.tipo_factura,
        "estado": orden.estado_orden,
        "fecha_emision": orden.fecha_emision,
        "cliente_nombre": cliente.get("nombre"),
        "cliente_documento": cliente.get("numero_documento"),
        "bodega_id": orden.bodega_id,
        "bodega_nombre": orden.bodega.nombre if orden.bodega else "",
        "bodega_destino_id": orden.bodega_destino_id,
        "bodega_destino_nombre": orden.bodega_destino.nombre if orden.bodega_destino else None,
        "creado_por_id": orden.bodeguero_id,
        "creado_por_nombre": orden.bodeguero.nombre if orden.bodeguero else None,
        "total": orden.total,
    }


# ===== VALIDACIONES Y REGLAS QUE USAN LOS ENDPOINTS =====


def ahora() -> datetime:
    return datetime.now().replace(microsecond=0)  # MySQL DATETIME no guarda microsegundos


def puede_ver_factura(orden: Orden, usuario: Usuario) -> bool:
    """La misma regla de queries.condiciones_visibles, pero sobre una factura ya cargada."""
    creada = orden.bodeguero_id == usuario.id
    de_su_bodega = orden.bodega is not None and orden.bodega.bodeguero_id == usuario.id  # sale de una bodega a su cargo
    alcance = alcance_de(usuario)
    return alcance.incluye(orden) and (alcance.ve_toda_la_empresa or creada or de_su_bodega
                                       or recibe_el_traslado(orden, usuario))


def recibe_el_traslado(orden: Orden, usuario: Usuario) -> bool:
    """True si es un traslado hacia una bodega que el usuario tiene a cargo hoy."""
    return (orden.tipo_factura == "traslado" and orden.bodega_destino is not None
            and orden.bodega_destino.bodeguero_id == usuario.id)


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
            quien_edita: Usuario | None = None, quien_responde: Usuario | None = None, bodega_id: int | None = None,
            bodega_destino_id: int | None = None, usuario: Usuario | None = None, lineas=None,
            ya_estaban: set[int] = frozenset(), completar: bool = False, firma: str | None = None) -> dict:
    """El único validador de Facturas: revisa solo lo que se le envía y, si algo no se cumple, lanza el error.
    Devuelve lo que encontró: {"bodega": ..., "tipos": {id: tipo}} (solo lo que se revisó).
    - orden + quien_edita: solo quien creó la factura, o quien ve toda la empresa, puede editarla o eliminarla (403).
    - orden + quien_responde: solo quien creó la venta, o quien recibe el traslado (el bodeguero de la bodega de destino),
      puede completarla o rechazarla; también quien ve toda la empresa (403).
    - orden + estados: 400 si la factura no está en alguno de esos estados.
    - orden + completar: una venta exige la firma del cliente (422); en un traslado es opcional.
    - bodega_id (con usuario): la bodega debe existir, estar activa, ser de la empresa del usuario y, si factura un
      bodeguero, ser suya (400).
    - bodega_destino_id: la bodega que recibe el traslado debe existir, estar activa, ser de la misma empresa que la de
      origen (bodega_id o, si no llega, la de la orden) y distinta a ella (400).
    - lineas: todos sus tipo_id deben existir y ser de la bodega de la factura (bodega_id o, si no llega, la de la
      orden) o no tener bodega. Un tipo inactivo (por ejemplo, sin stock) no se puede agregar; si ya estaba en la
      factura (ya_estaban), puede quedarse (400). Guardar productos libres en el catálogo exige (con usuario) el permiso
      tipos_create (403), y que en la bodega no haya uno inactivo con ese nombre (400)."""
    encontrado = {"tipos": {}}

    if orden is not None:
        if quien_edita is not None and orden.bodeguero_id != quien_edita.id and not alcance_de(quien_edita).ve_toda_la_empresa:
            raise errors.solo_quien_la_creo()
        if quien_responde is not None and not alcance_de(quien_responde).ve_toda_la_empresa:
            if orden.tipo_factura == "traslado" and not recibe_el_traslado(orden, quien_responde):
                raise errors.solo_el_destino()
            if orden.tipo_factura != "traslado" and orden.bodeguero_id != quien_responde.id:
                raise errors.solo_quien_la_creo()
        if estados and orden.estado_orden not in estados:
            raise errors.estado_invalido()
        if completar and orden.tipo_factura == "venta" and not firma:
            raise errors.firma_obligatoria()

    if bodega_id is not None:
        bodega = queries.obtener_bodega(db, bodega_id)
        if bodega is None or not bodega.estado or not alcance_de(usuario).incluye(bodega):
            raise errors.bodega_invalida()
        if usuario.rol.nombre == "bodeguero" and bodega.bodeguero_id != usuario.id:
            raise errors.bodega_invalida()
        encontrado["bodega"] = bodega

    if bodega_destino_id is not None:
        origen = encontrado.get("bodega") or orden.bodega
        destino = queries.obtener_bodega(db, bodega_destino_id)
        if destino is None or not destino.estado or destino.empresa_id != origen.empresa_id:
            raise errors.destino_invalido()
        if destino.id == origen.id:
            raise errors.destino_igual_al_origen()

    # Productos libres que se guardan en el catálogo (las líneas ya guardadas, de OrdenDetalle, no traen este dato)
    nuevos = [n for n in lineas or () if n.tipo_id is None and getattr(n, "guardar_en_catalogo", False)]
    if nuevos:
        if not any(p.nombre == "tipos_create" and p.estado for p in usuario.permisos):
            raise errors.sin_permiso()
        for linea in nuevos:
            tipo = queries.tipo_por_nombre(db, bodega_id if bodega_id is not None else orden.bodega_id, linea.producto_nombre)
            if tipo is not None and not tipo.estado:
                raise errors.tipos_inactivos()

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
        encontrado["tipos"] = {t.id: t for t in tipos}

    return encontrado


def sellar(orden: Orden) -> None:
    """Recalcula totales y la validación electrónica simulada (CUFE)."""
    actualizar_totales(orden)
    orden.cufe = generar_cufe(orden)
    orden.fecha_validacion = datetime.now().replace(microsecond=0)
