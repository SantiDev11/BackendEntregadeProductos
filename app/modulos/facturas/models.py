# Órdenes de entrega (la orden ES la factura) y sus líneas de detalle
from sqlalchemy import (JSON, Column, Computed, Date, DateTime, ForeignKey, Integer, Numeric, String, Text,
                        UniqueConstraint, func, text)
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.orm import deferred, relationship

from app.config.database import Base
from app.modulos.comun.mixins import EstadoAuditoriaMixin

# Estados por los que pasa una orden (factura)
ESTADOS_ORDEN = ["pendiente", "completada", "rechazada"]
# venta: para un cliente ocasional. traslado: entre dos bodegas de la misma empresa (sin cliente)
TIPOS_FACTURA = ["venta", "traslado"]


class Orden(EstadoAuditoriaMixin, Base):
    __tablename__ = "ordenes"
    __table_args__ = (
        # Serie de numeración: la empresa, o 0 si no tiene. La calcula MySQL y solo la usa el índice único (que no compara los
        # NULL entre sí, y las facturas sin empresa tampoco se pueden repetir)
        Column("serie", Integer, Computed("coalesce(empresa_id, 0)", persisted=False)),
        # el mismo consecutivo no se puede repetir dentro de una empresa y un prefijo (dos empresas sí pueden tener FE-0001)
        UniqueConstraint("serie", "prefijo", "consecutivo", name="uq_ordenes_serie_consecutivo"),
    )
    # serie no es un atributo de Orden: ninguna consulta la pide (ni count()), así que leer no depende de la migración 008
    __mapper_args__ = {"exclude_properties": ["serie"]}

    id = Column(Integer, primary_key=True, index=True)

    # Numeración y fechas
    prefijo = Column(String(10), nullable=False)  # prefijo de la factura, ej. "FE"
    consecutivo = Column(Integer, nullable=False)  # número consecutivo dentro de la empresa y el prefijo
    numero = Column(String(30), nullable=False)  # número completo, ej. "FE-0001" (se puede repetir entre empresas)
    fecha_emision = Column(DateTime, nullable=False, server_default=func.now())  # cuándo se emitió
    fecha_vencimiento = Column(Date, nullable=True)  # fecha límite de pago (solo si es a crédito)

    # Pago
    moneda = Column(String(3), nullable=False, default="COP", server_default="COP")  # moneda de la factura
    forma_pago = Column(String(20), nullable=False, default="contado", server_default="contado")  # contado o credito
    medio_pago = Column(String(30), nullable=True)  # efectivo, transferencia, tarjeta...

    # Venta o traslado entre bodegas (TIPOS_FACTURA)
    tipo_factura = Column(String(10), nullable=False, default="venta", server_default="venta")

    # Relaciones: bodega que despacha, bodega que recibe (solo en los traslados) y bodeguero que emite
    bodega_id = Column(Integer, ForeignKey("bodegas.id"), nullable=False)  # bodega desde donde se despacha
    bodega_destino_id = Column(Integer, ForeignKey("bodegas.id"), nullable=True)  # bodega que recibe el traslado (null en las ventas)
    # Ya no se usa: el usuario cliente de las facturas anteriores al cliente ocasional. Sus datos están en adquiriente_datos
    cliente_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    bodeguero_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)  # usuario que emite la factura
    empresa_id = Column(Integer, ForeignKey("empresas.id"), nullable=True)  # empresa que factura (null = anteriores)

    # Copias de los datos al momento de emitir (la factura no cambia si después se edita el cliente o las constantes)
    emisor_datos = Column(JSON, nullable=False)  # copia de EMISOR (app/core/emisor.py)
    adquiriente_datos = Column(JSON, nullable=False)  # datos del cliente ({} en los traslados)

    # Totales (los calcula el backend)
    subtotal = Column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))  # suma antes de descuentos e IVA
    descuento_total = Column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))  # suma de descuentos
    impuesto_total = Column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))  # suma del IVA
    total = Column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))  # valor a pagar

    observaciones = Column(Text, nullable=True)  # notas libres de la factura

    # Estado del flujo de la factura (NO confundir con "estado", el booleano activo/inactivo del mixin)
    estado_orden = Column(String(20), nullable=False, default="pendiente", server_default="pendiente", index=True)

    # Trazabilidad del flujo
    fecha_respuesta = Column(DateTime, nullable=True)  # cuándo se completó o se rechazó
    motivo_rechazo = Column(String(255), nullable=True)  # por qué se rechazó
    # Firma de quien recibió al completarla (el cliente en las ventas; la bodega en los traslados): PNG en base64 (data URL).
    # deferred: el listado no la carga; solo se lee al armar la factura completa
    firma = deferred(Column(LONGTEXT, nullable=True))

    # Validación electrónica SIMULADA (no se envía a la DIAN)
    cufe = Column(String(128), nullable=True)  # código único de la factura (hash simulado)
    fecha_validacion = Column(DateTime, nullable=True)  # cuándo se generó la validación

    # Relaciones con otros modelos (foreign_keys explícito porque hay dos FK a usuarios y dos a bodegas)
    bodega = relationship("Bodega", foreign_keys=[bodega_id])
    bodega_destino = relationship("Bodega", foreign_keys=[bodega_destino_id])
    empresa = relationship("Empresa")
    cliente = relationship("Usuario", foreign_keys=[cliente_id])
    bodeguero = relationship("Usuario", foreign_keys=[bodeguero_id])
    detalles = relationship(
        "OrdenDetalle",
        back_populates="orden",
        cascade="all, delete-orphan",  # al borrar la orden se borran sus líneas
        order_by="OrdenDetalle.linea",
    )


class ConsecutivoFactura(Base):
    """Último consecutivo entregado en cada serie. Su fila se bloquea al numerar una factura, hasta que esta se guarda:
    así dos facturas simultáneas de la misma empresa nunca reciben el mismo número."""
    __tablename__ = "consecutivos_factura"

    serie = Column(Integer, primary_key=True, autoincrement=False)  # id de la empresa (0 = facturas sin empresa)
    prefijo = Column(String(10), primary_key=True)
    ultimo = Column(Integer, nullable=False)


class OrdenDetalle(EstadoAuditoriaMixin, Base):
    __tablename__ = "orden_detalle"

    id = Column(Integer, primary_key=True, index=True)
    orden_id = Column(Integer, ForeignKey("ordenes.id", ondelete="CASCADE"), nullable=False)  # orden a la que pertenece
    linea = Column(Integer, nullable=False)  # número de línea dentro de la factura (1, 2, 3...)
    tipo_id = Column(Integer, ForeignKey("tipos.id"), nullable=True)  # tipo del catálogo (null = producto libre)
    producto_nombre = Column(String(100), nullable=True)  # nombre del producto al emitir: el del tipo, o el del producto libre
    descripcion = Column(String(255), nullable=False)  # descripción del producto
    unidad_medida = Column(String(20), nullable=False, default="UND", server_default="UND")  # unidad: UND, KG, CAJA...

    # Valores de la línea
    cantidad = Column(Numeric(12, 2), nullable=False)  # cantidad entregada
    precio_unitario = Column(Numeric(14, 2), nullable=False)  # precio de una unidad sin IVA
    descuento_porcentaje = Column(Numeric(5, 2), nullable=False, default=0, server_default=text("0"))  # % de descuento
    iva_porcentaje = Column(Numeric(5, 2), nullable=False, default=19, server_default=text("19"))  # % de IVA (0, 5 o 19)
    subtotal = Column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))  # cantidad x precio (antes del descuento)
    iva_valor = Column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))  # valor del IVA de la línea
    total = Column(Numeric(14, 2), nullable=False, default=0, server_default=text("0"))  # subtotal - descuento + IVA

    # Relaciones
    orden = relationship("Orden", back_populates="detalles")
    tipo = relationship("Tipo")
