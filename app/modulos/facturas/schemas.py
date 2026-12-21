# Esquemas de Facturas (la orden ES la factura): entrada, acciones, salida y listado paginado
import base64
import binascii
import unicodedata
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, List, Optional

from pydantic import (AfterValidator, BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, PlainSerializer,
                      StringConstraints, ValidationInfo, WithJsonSchema, field_validator)
from pydantic_core import PydanticCustomError

# ===== TIPOS REUTILIZABLES =====

MSG_NUMERO = "debe ser un número"
MSG_SIN_PRODUCTO = "es obligatorio si no se envía tipo_id"


def _exigir_numero(valor):
    """Solo deja pasar números del JSON (10 o 10.5). Rechaza textos ("10"), true/false y listas.
    null sigue su curso normal: lo permite o lo rechaza el propio campo."""
    if valor is not None and (isinstance(valor, bool) or not isinstance(valor, (int, float, Decimal))):
        raise PydanticCustomError("no_es_numero", MSG_NUMERO)
    return valor


# Va después de las demás reglas del número en Annotated, para que se ejecute ANTES que ellas
SoloNumero = BeforeValidator(_exigir_numero)

# Id enviado como número en el JSON: 3, no "3"
Entero = Annotated[int, SoloNumero]


def numero_en_docs(**limites) -> WithJsonSchema:
    """En /docs el campo sale como número y nada más (Decimal por defecto sale como "número o texto")."""
    return WithJsonSchema({"type": "number", **limites})


# Dinero: se calcula con Decimal, pero en el JSON sale como número (no como texto)
Dinero = Annotated[Decimal, PlainSerializer(float, return_type=float, when_used="json")]

FORMAS_PAGO = ("contado", "credito")
MEDIOS_PAGO = ("efectivo", "transferencia", "tarjeta")
IVAS_PERMITIDOS = (Decimal("0"), Decimal("5"), Decimal("19"))
TIPOS_FACTURA = ("venta", "traslado")
FIRMA_PREFIJO = "data:image/png;base64,"
FIRMA_MAX_CARACTERES = 500_000  # ~500 KB de texto
MSG_FIRMA_FORMATO = "debe ser una imagen PNG en base64 (data:image/png;base64,...)"
MSG_FIRMA_GRANDE = "es demasiado grande (máximo 500 KB)"


def _sin_tildes_minuscula(valor):
    """'Crédito ' -> 'credito' (quita espacios, tildes y mayúsculas) antes de validar."""
    if not isinstance(valor, str):
        return valor
    texto = unicodedata.normalize("NFKD", valor.strip().lower())
    return "".join(c for c in texto if not unicodedata.combining(c))


def _validar_forma_pago(valor: str) -> str:
    if valor not in FORMAS_PAGO:
        raise PydanticCustomError("forma_pago", "debe ser contado o credito")
    return valor


def _validar_medio_pago(valor: str) -> str:
    if valor not in MEDIOS_PAGO:
        raise PydanticCustomError("medio_pago", "debe ser efectivo, transferencia o tarjeta")
    return valor


def _validar_iva(valor: Decimal) -> Decimal:
    if valor not in IVAS_PERMITIDOS:
        raise PydanticCustomError("iva_porcentaje", "debe ser 0, 5 o 19")
    return valor


def _validar_tipo_factura(valor: str) -> str:
    if valor not in TIPOS_FACTURA:
        raise PydanticCustomError("tipo_factura", "debe ser venta o traslado")
    return valor


def _vacio_a_null(valor):
    """"" o solo espacios -> None."""
    return None if isinstance(valor, str) and not valor.strip() else valor


def _texto_opcional(maximo: int):
    """Texto opcional: "" o solo espacios es lo mismo que no enviarlo."""
    texto = Annotated[str, StringConstraints(strip_whitespace=True, max_length=maximo)]
    return Annotated[Optional[texto], BeforeValidator(_vacio_a_null)]


def _exigir_en(tipo: str, valor, info: ValidationInfo):
    """El campo es obligatorio en las facturas de ese tipo (en el otro se ignora). El error queda asociado al campo."""
    if valor is None and info.data.get("tipo_factura") == tipo:
        raise PydanticCustomError("obligatorio", "es obligatorio")
    return valor


FormaPago = Annotated[str, BeforeValidator(_sin_tildes_minuscula), AfterValidator(_validar_forma_pago)]
MedioPago = Annotated[str, BeforeValidator(_sin_tildes_minuscula), AfterValidator(_validar_medio_pago)]
# Números de la línea: solo números en el JSON (10 o 10.5), nunca textos ("10")
Cantidad = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2), SoloNumero,
                     numero_en_docs(exclusiveMinimum=0)]
Precio = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2), SoloNumero, numero_en_docs(minimum=0)]
Porcentaje = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2), SoloNumero,
                       numero_en_docs(minimum=0, maximum=100)]
IvaPorcentaje = Annotated[Decimal, AfterValidator(_validar_iva), SoloNumero, numero_en_docs(enum=[0, 5, 19])]
TipoFactura = Annotated[str, BeforeValidator(_sin_tildes_minuscula), AfterValidator(_validar_tipo_factura),
                        WithJsonSchema({"type": "string", "enum": list(TIPOS_FACTURA)})]
Descripcion = _texto_opcional(255)
NombreProducto = _texto_opcional(100)
NombreCliente = _texto_opcional(100)
DocumentoCliente = _texto_opcional(30)
TelefonoCliente = _texto_opcional(30)
CorreoCliente = Annotated[Optional[EmailStr], BeforeValidator(_vacio_a_null)]
UnidadMedida = Annotated[str, StringConstraints(strip_whitespace=True, to_upper=True, min_length=1, max_length=20)]
Observaciones = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]


MSG_MOTIVO_FALTA = "es obligatorio"
MSG_MOTIVO_CORTO = "debe tener al menos 10 caracteres"
MSG_MOTIVO_LARGO = "es demasiado largo"


def _exigir_motivo(valor):
    """null es lo mismo que no enviarlo."""
    if valor is None:
        raise PydanticCustomError("motivo", MSG_MOTIVO_FALTA)
    return valor


def _validar_motivo(valor: str) -> str:
    if len(valor) < 10:
        raise PydanticCustomError("motivo", MSG_MOTIVO_CORTO)
    if len(valor) > 255:
        raise PydanticCustomError("motivo", MSG_MOTIVO_LARGO)
    return valor


# Motivo de rechazo: se quitan los espacios al inicio y al final y luego debe tener de 10 a 255 caracteres
MotivoRechazo = Annotated[str, BeforeValidator(_exigir_motivo), StringConstraints(strip_whitespace=True),
                          AfterValidator(_validar_motivo), WithJsonSchema({"type": "string", "minLength": 10, "maxLength": 255})]


def _validar_firma(valor: str) -> str:
    """La firma debe ser una imagen PNG en base64 con el prefijo data:image/png;base64,"""
    if len(valor) > FIRMA_MAX_CARACTERES:
        raise PydanticCustomError("firma", MSG_FIRMA_GRANDE)
    if not valor.startswith(FIRMA_PREFIJO):
        raise PydanticCustomError("firma", MSG_FIRMA_FORMATO)
    try:
        datos = base64.b64decode(valor[len(FIRMA_PREFIJO):], validate=True)
    except (binascii.Error, ValueError):
        raise PydanticCustomError("firma", MSG_FIRMA_FORMATO)
    if not datos.startswith(b"\x89PNG"):
        raise PydanticCustomError("firma", MSG_FIRMA_FORMATO)
    return valor


Firma = Annotated[str, AfterValidator(_validar_firma)]


# ===== ENTRADA =====

class DetalleIn(BaseModel):
    """Una línea de la factura: un producto del catálogo (`tipo_id`) o un producto libre (`producto_nombre`).
    Los valores calculados (subtotal, IVA, total) los pone el servidor."""
    tipo_id: Optional[Entero] = Field(default=None, description="Id de un tipo existente (`GET /tipos`). **Obligatorio si no se "
                                                                "envía `producto_nombre`**; si llegan los dos, cuenta este.",
                                      examples=[1])
    producto_nombre: NombreProducto = Field(default=None, validate_default=True,
                                            description="Nombre del producto libre (que no está en el catálogo), hasta 100 "
                                                        "caracteres. **Obligatorio si no se envía `tipo_id`.**",
                                            examples=["Arroz 500 g"])
    guardar_en_catalogo: bool = Field(default=False, description="Opcional. `true` crea el producto libre como tipo en la bodega "
                                                                 "de la factura (requiere el permiso `tipos_create`). Si ya "
                                                                 "existe uno con ese nombre, usa ese. Con `tipo_id` se ignora.",
                                      examples=[False])
    descripcion: Descripcion = Field(default=None, description="Opcional, hasta 255 caracteres. Si no se envía, es el nombre del "
                                                               "producto.", examples=["Arroz 500 g"])
    unidad_medida: UnidadMedida = Field(description="**Obligatorio.** Unidad (UND, KG, CAJA...), hasta 20 caracteres. "
                                                    "Se guarda en mayúsculas.",
                                        examples=["UND"])
    cantidad: Cantidad = Field(description="**Obligatorio.** Cantidad, mayor que 0, hasta 2 decimales. Solo número.",
                               examples=[10])
    precio_unitario: Precio = Field(description="**Obligatorio.** Precio de una unidad **sin IVA**, mayor o igual a 0. "
                                                "Solo número.",
                                    examples=[3500])
    descuento_porcentaje: Porcentaje = Field(description="**Obligatorio.** Porcentaje de descuento de 0 a 100 "
                                                         "(envía 0 si no hay). Solo número.",
                                             examples=[0])
    iva_porcentaje: IvaPorcentaje = Field(description="**Obligatorio.** IVA: 0, 5 o 19.", examples=[19])

    @field_validator("producto_nombre", mode="after")
    @classmethod
    def producto_o_tipo(cls, valor, info: ValidationInfo):
        """La línea necesita un producto: del catálogo o libre (si tipo_id llegó mal, ya tiene su propio error)."""
        if valor is None and "tipo_id" in info.data and info.data["tipo_id"] is None:
            raise PydanticCustomError("sin_producto", MSG_SIN_PRODUCTO)
        return valor


class FacturaCreate(BaseModel):
    """Datos para crear una venta o un traslado entre bodegas (quedan en `pendiente`). El servidor calcula número,
    totales y CUFE."""
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "tipo_factura": "venta",
        "bodega_id": 1,
        "cliente_nombre": "Juan Pérez",
        "cliente_documento": "1020304050",
        "cliente_telefono": "3001234567",
        "cliente_correo": "juan@correo.com",
        "forma_pago": "contado",
        "medio_pago": "transferencia",
        "fecha_vencimiento": None,
        "observaciones": "Entregar en portería",
        "detalle": [
            {"tipo_id": 1, "unidad_medida": "UND", "cantidad": 10,
             "precio_unitario": 3500, "descuento_porcentaje": 0, "iva_porcentaje": 5},
            {"producto_nombre": "Canasta de regalo", "guardar_en_catalogo": True, "unidad_medida": "UND", "cantidad": 1,
             "precio_unitario": 80000, "descuento_porcentaje": 0, "iva_porcentaje": 19},
        ],
    }, {
        "tipo_factura": "traslado",
        "bodega_id": 1,
        "bodega_destino_id": 2,
        "observaciones": "Reposición de inventario",
        "detalle": [
            {"tipo_id": 1, "unidad_medida": "UND", "cantidad": 10,
             "precio_unitario": 3500, "descuento_porcentaje": 0, "iva_porcentaje": 0},
        ],
    }]})

    tipo_factura: TipoFactura = Field(default="venta", description="Opcional. `venta` o `traslado` (entre dos bodegas de la misma "
                                                                   "empresa). Si no se envía, es una venta. **No se puede cambiar "
                                                                   "después.**", examples=["venta"])
    bodega_id: Entero = Field(description="**Obligatorio.** Id de una bodega activa (desde donde se despacha).", examples=[1])
    bodega_destino_id: Optional[Entero] = Field(default=None, validate_default=True,
                                                description="**Obligatorio en los traslados:** bodega activa que recibe, de la "
                                                            "misma empresa y distinta a `bodega_id` (`GET "
                                                            "/facturas/bodegas-destino`). En las ventas se ignora.",
                                                examples=[None])
    cliente_nombre: NombreCliente = Field(default=None, validate_default=True,
                                          description="**Obligatorio en las ventas.** Nombre del cliente ocasional, hasta 100 "
                                                      "caracteres. Los datos del cliente se ignoran en los traslados.",
                                          examples=["Juan Pérez"])
    cliente_documento: DocumentoCliente = Field(default=None, validate_default=True,
                                                description="**Obligatorio en las ventas.** Documento o NIT, hasta 30 caracteres.",
                                                examples=["1020304050"])
    cliente_telefono: TelefonoCliente = Field(default=None, description="Opcional, hasta 30 caracteres.", examples=["3001234567"])
    cliente_correo: CorreoCliente = Field(default=None, description="Opcional. Correo válido.", examples=["juan@correo.com"])
    forma_pago: Optional[FormaPago] = Field(default=None, validate_default=True,
                                            description="**Obligatorio en las ventas.** `contado` o `credito` (se acepta "
                                                        "`crédito`). En los traslados se ignora el pago.",
                                            examples=["contado"])
    medio_pago: Optional[MedioPago] = Field(default=None, validate_default=True,
                                            description="**Obligatorio en las ventas.** `efectivo`, `transferencia` o `tarjeta`.",
                                            examples=["transferencia"])
    fecha_vencimiento: Optional[date] = Field(default=None, validate_default=True,
                                              description="Fecha límite de pago (AAAA-MM-DD). **Obligatoria solo si la forma "
                                                          "de pago es crédito**; con contado puede ir `null` u omitirse.",
                                              examples=[None])
    observaciones: Optional[Observaciones] = Field(default=None, description="Opcional. Notas, hasta 1000 caracteres.",
                                                   examples=["Entregar en portería"])
    detalle: List[DetalleIn] = Field(min_length=1, description="**Obligatorio.** Líneas de la factura (al menos 1).")

    @field_validator("cliente_nombre", "cliente_documento", "forma_pago", "medio_pago", mode="after")
    @classmethod
    def obligatorio_en_venta(cls, valor, info: ValidationInfo):
        return _exigir_en("venta", valor, info)

    @field_validator("bodega_destino_id", mode="after")
    @classmethod
    def obligatorio_en_traslado(cls, valor, info: ValidationInfo):
        return _exigir_en("traslado", valor, info)

    @field_validator("fecha_vencimiento", mode="after")
    @classmethod
    def credito_con_vencimiento(cls, valor, info: ValidationInfo):
        """Con crédito la fecha de vencimiento es obligatoria (el error queda asociado al campo)."""
        venta = info.data.get("tipo_factura") == "venta"
        if venta and info.data.get("forma_pago") == "credito" and valor is None:
            raise PydanticCustomError("credito_sin_vencimiento", "es obligatoria cuando la forma de pago es crédito")
        return valor


class FacturaUpdate(BaseModel):
    """Datos para editar una factura en estado `pendiente` (todos opcionales). Los del cliente y el pago solo cuentan en las
    ventas; `bodega_destino_id`, solo en los traslados."""
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "observaciones": "Entregar en recepción",
        "detalle": [
            {"tipo_id": 1, "unidad_medida": "UND", "cantidad": 12,
             "precio_unitario": 3500, "descuento_porcentaje": 0, "iva_porcentaje": 5},
        ],
    }]})

    bodega_id: Optional[Entero] = Field(default=None, description="Opcional. Nueva bodega (activa).", examples=[1])
    bodega_destino_id: Optional[Entero] = Field(default=None, description="Opcional, solo en los traslados. Nueva bodega que "
                                                                          "recibe.", examples=[2])
    cliente_nombre: NombreCliente = Field(default=None, description="Opcional. Nombre del cliente (no se puede borrar).",
                                          examples=["Juan Pérez"])
    cliente_documento: DocumentoCliente = Field(default=None, description="Opcional. Documento del cliente (no se puede borrar).",
                                                examples=["1020304050"])
    cliente_telefono: TelefonoCliente = Field(default=None, description='Opcional. Teléfono. Para **borrarlo** se envía `""` o `null`.',
                                              examples=["3001234567"])
    cliente_correo: CorreoCliente = Field(default=None, description='Opcional. Correo. Para **borrarlo** se envía `""` o `null`.',
                                          examples=["juan@correo.com"])
    forma_pago: Optional[FormaPago] = Field(default=None, description="Opcional. `contado` o `credito`.", examples=["credito"])
    medio_pago: Optional[MedioPago] = Field(default=None, description="Opcional. `efectivo`, `transferencia` o `tarjeta`. "
                                                                      "Es obligatorio en la factura: no se puede borrar.",
                                            examples=["efectivo"])
    fecha_vencimiento: Optional[date] = Field(default=None, description="Opcional. Fecha límite de pago (AAAA-MM-DD).",
                                              examples=["2026-12-18"])
    observaciones: Optional[Observaciones] = Field(default=None,
                                                   description='Opcional. Notas. Para **borrarlas** se envía `""`.',
                                                   examples=["Entregar en recepción"])
    detalle: Optional[List[DetalleIn]] = Field(default=None, min_length=1,
                                               description="Opcional. Si se envía, **reemplaza todas** las líneas (al menos 1).")


class FirmaIn(BaseModel):
    """Firma de quien recibe, al completar la factura."""
    model_config = ConfigDict(json_schema_extra={"examples": [{"firma": "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAA..."}]})

    firma: Optional[Firma] = Field(default=None, description="Obligatoria en las ventas, opcional en los traslados. Imagen PNG de la firma en base64 con el prefijo "
                                                             "`data:image/png;base64,`. Máximo 500 KB.",
                                   examples=["data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAA..."])


class RechazoIn(BaseModel):
    """Motivo por el que se rechaza la factura."""
    model_config = ConfigDict(json_schema_extra={"examples": [{"motivo_rechazo": "Llegaron 2 cajas menos de arroz"}]})

    motivo_rechazo: MotivoRechazo = Field(description="**Obligatorio.** Por qué se rechaza, de 10 a 255 caracteres.",
                                          examples=["Llegaron 2 cajas menos de arroz"])


# ===== SALIDA =====

class EmisorOut(BaseModel):
    nit: str = Field(description="NIT del emisor (sin dígito de verificación).", examples=["900000000"])
    dv: str = Field(description="Dígito de verificación.", examples=["1"])
    razon_social: str = Field(examples=["Empresa Demo S.A.S."])
    nombre_comercial: Optional[str] = Field(default=None, examples=["Entrega Demo"])
    direccion: Optional[str] = Field(default=None, examples=["Calle 100 # 10-20"])
    ciudad: Optional[str] = Field(default=None, examples=["Bogotá"])
    departamento: Optional[str] = Field(default=None, examples=["Cundinamarca"])
    telefono: Optional[str] = Field(default=None, examples=["6015550000"])
    correo: Optional[str] = Field(default=None, examples=["facturacion@empresademo.com"])
    regimen: Optional[str] = Field(default=None, examples=["Responsable de IVA"])
    responsabilidad_fiscal: Optional[str] = Field(default=None, examples=["R-99-PN"])


class AdquirienteOut(BaseModel):
    """El cliente de la venta. Las de antes del cliente ocasional traen además `id`, `tipo_documento`, `direccion` y `ciudad`."""
    id: Optional[int] = Field(default=None, description="Id del usuario cliente (solo facturas antiguas).", examples=[None])
    nombre: str = Field(examples=["Cliente Prueba"])
    tipo_documento: Optional[str] = Field(default=None, examples=["CC"])
    numero_documento: Optional[str] = Field(default=None, examples=["1020304050"])
    direccion: Optional[str] = Field(default=None, examples=["Calle 10 # 20-30"])
    ciudad: Optional[str] = Field(default=None, examples=["Bogotá"])
    telefono: Optional[str] = Field(default=None, examples=["3001234567"])
    correo: Optional[str] = Field(default=None, examples=["cliente@entrega.com"])


class BodegaResumen(BaseModel):
    id: int = Field(examples=[1])
    nombre: str = Field(examples=["Bodega Central"])
    codigo: Optional[str] = Field(default=None, examples=["BOD-01"])
    direccion: Optional[str] = Field(default=None, examples=["Calle 1 # 2-3"])
    ciudad: Optional[str] = Field(default=None, examples=["Bogotá"])
    correo: Optional[str] = Field(default=None, description="Correo de la bodega.", examples=["bodega@empresa.com"])
    recibe_nombre: Optional[str] = Field(default=None, examples=["Ana Ruiz"])
    recibe_documento: Optional[str] = Field(default=None, examples=["52123456"])
    recibe_cargo: Optional[str] = Field(default=None, examples=["Jefe de bodega"])
    recibe_telefono: Optional[str] = Field(default=None, examples=["3001234567"])
    bodeguero_id: Optional[int] = Field(default=None, description="Bodeguero a cargo hoy, o `null`. En `bodega_destino`, quien "
                                                                  "puede completar o rechazar el traslado.", examples=[2])


class BodegaDestinoOut(BaseModel):
    """Una bodega a la que se puede hacer un traslado."""
    id: int = Field(examples=[2])
    nombre: str = Field(examples=["Bodega Norte"])
    codigo: Optional[str] = Field(default=None, examples=["BOD-02"])
    ciudad: Optional[str] = Field(default=None, examples=["Bogotá"])
    empresa_id: Optional[int] = Field(default=None, examples=[1])
    bodeguero_id: Optional[int] = Field(default=None, description="Bodeguero a cargo. `null`: solo la empresa podrá completar o "
                                                                  "rechazar el traslado.", examples=[5])
    bodeguero_nombre: Optional[str] = Field(default=None, examples=["Pedro Gómez"])


class BodegasDestinoOut(BaseModel):
    data: List[BodegaDestinoOut] = Field(description="Ordenadas por nombre. Sin paginar.")


class DetalleOut(BaseModel):
    linea: int = Field(description="Número de línea (1, 2, 3...).", examples=[1])
    tipo_id: Optional[int] = Field(default=None, description="`null` si es un producto libre.", examples=[1])
    producto_nombre: str = Field(description="Nombre del producto al emitir.", examples=["Arroz 500 g"])
    descripcion: str = Field(examples=["Arroz 500 g"])
    unidad_medida: str = Field(examples=["UND"])
    cantidad: Dinero = Field(examples=[10])
    precio_unitario: Dinero = Field(examples=[3500])
    descuento_porcentaje: Dinero = Field(examples=[0])
    iva_porcentaje: Dinero = Field(examples=[5])
    subtotal: Dinero = Field(description="cantidad × precio_unitario (antes de descuento).", examples=[35000])
    valor_descuento: Dinero = Field(description="subtotal × descuento_porcentaje / 100.", examples=[0])
    valor_iva: Dinero = Field(description="(subtotal − valor_descuento) × iva_porcentaje / 100.", examples=[1750])
    total_linea: Dinero = Field(description="subtotal − valor_descuento + valor_iva.", examples=[36750])


class TotalesOut(BaseModel):
    subtotal: Dinero = Field(description="Suma de los subtotales de las líneas.", examples=[35000])
    total_descuento: Dinero = Field(description="Suma de los descuentos.", examples=[0])
    base_gravable: Dinero = Field(description="subtotal − total_descuento.", examples=[35000])
    total_iva: Dinero = Field(description="Suma del IVA.", examples=[1750])
    total: Dinero = Field(description="Valor a pagar.", examples=[36750])


class ValidacionElectronicaOut(BaseModel):
    cufe: Optional[str] = Field(default=None, description="Código único (SHA-384) **simulado**.", examples=["a1b2c3..."])
    qr: Optional[str] = Field(default=None, description="Texto del código QR con los datos principales.", examples=["NumFac:FE-0001 ..."])
    fecha_validacion: Optional[datetime] = Field(default=None, examples=["2026-11-18T10:30:00"])
    simulada: bool = Field(default=True, description="Siempre `true`: no se envía a la DIAN.", examples=[True])


class SoftwareOut(BaseModel):
    nombre: str = Field(examples=["Entrega de Productos"])
    fabricante: str = Field(examples=["Equipo Entrega de Productos"])
    version: str = Field(examples=["1.0.0"])


class TrazabilidadOut(BaseModel):
    creada_por: Optional[str] = Field(default=None, description="Nombre de quien creó la factura.",
                                      examples=["Bodeguero Prueba"])
    bodeguero_id: int = Field(description="Id de quien creó la factura (igual a `creado_por_id`; se mantiene por compatibilidad).",
                              examples=[2])
    fecha_respuesta: Optional[datetime] = Field(default=None, description="Cuándo se completó o se rechazó.")
    motivo_rechazo: Optional[str] = Field(default=None, description="Motivo, si se rechazó.")
    firma: Optional[str] = Field(default=None, description="Firma de quien recibió, si se completó con firma: PNG en base64 "
                                                           "(`data:image/png;base64,...`).")


EMPRESA_ID = "Id de la empresa que factura, o `null` si la factura no tiene empresa."
EMPRESA_NOMBRE = "Razón social actual de la empresa que factura, o `null` si la factura no tiene empresa."


class FacturaOut(BaseModel):
    """Factura completa."""
    id: int = Field(examples=[1])
    numero: str = Field(description="Número de la factura: prefijo + consecutivo **de su empresa**. Se puede repetir entre "
                                    "empresas: la clave es `id`.", examples=["FE-0001"])
    empresa_id: Optional[int] = Field(default=None, description=EMPRESA_ID, examples=[1])
    empresa_nombre: Optional[str] = Field(default=None, description=EMPRESA_NOMBRE, examples=["Distribuidora Andina S.A.S."])
    tipo_factura: str = Field(description="`venta` o `traslado`.", examples=["venta"])
    estado: str = Field(description="Estado de la factura: `pendiente`, `completada` o `rechazada`.", examples=["pendiente"])
    creado_por_id: int = Field(description="Id del usuario que creó la factura (el mismo `trazabilidad.bodeguero_id`).",
                               examples=[2])
    creado_por_nombre: Optional[str] = Field(default=None, description="Nombre de quien creó la factura.",
                                             examples=["Bodeguero Prueba"])
    fecha_emision: datetime = Field(examples=["2026-11-18T10:30:00"])
    fecha_vencimiento: Optional[date] = Field(default=None, examples=[None])
    forma_pago: str = Field(examples=["contado"])
    medio_pago: Optional[str] = Field(default=None, examples=["transferencia"])
    moneda: str = Field(examples=["COP"])
    emisor: EmisorOut
    adquiriente: Optional[AdquirienteOut] = Field(default=None, description="El cliente, o `null` en los traslados.")
    cliente_nombre: Optional[str] = Field(default=None, description="Datos del cliente, como se envían al crearla (`null` en los "
                                                                    "traslados).", examples=["Juan Pérez"])
    cliente_documento: Optional[str] = Field(default=None, examples=["1020304050"])
    cliente_telefono: Optional[str] = Field(default=None, examples=["3001234567"])
    cliente_correo: Optional[str] = Field(default=None, examples=["juan@correo.com"])
    bodega: BodegaResumen = Field(description="Bodega de despacho (el origen, en los traslados).")
    bodega_destino: Optional[BodegaResumen] = Field(default=None, description="Bodega que recibe el traslado, o `null` en las ventas.")
    detalle: List[DetalleOut]
    totales: TotalesOut
    observaciones: Optional[str] = Field(default=None, examples=["Entregar en portería"])
    pie_pagina: str = Field(description="Texto legal del pie de la factura.")
    validacion_electronica: ValidacionElectronicaOut
    software: SoftwareOut
    trazabilidad: TrazabilidadOut


class FacturaResumen(BaseModel):
    """Una fila del listado de facturas."""
    id: int = Field(examples=[1])
    numero: str = Field(description="Número dentro de su empresa. Se puede repetir entre empresas: la clave es `id`.",
                        examples=["FE-0001"])
    empresa_id: Optional[int] = Field(default=None, description=EMPRESA_ID, examples=[1])
    empresa_nombre: Optional[str] = Field(default=None, description=EMPRESA_NOMBRE, examples=["Distribuidora Andina S.A.S."])
    tipo_factura: str = Field(description="`venta` o `traslado`.", examples=["venta"])
    estado: str = Field(description="`pendiente`, `completada` o `rechazada`.", examples=["pendiente"])
    fecha_emision: datetime = Field(examples=["2026-11-18T10:30:00"])
    cliente_nombre: Optional[str] = Field(default=None, description="`null` en los traslados.", examples=["Juan Pérez"])
    cliente_documento: Optional[str] = Field(default=None, description="`null` en los traslados.", examples=["1020304050"])
    bodega_id: int = Field(examples=[1])
    bodega_nombre: str = Field(examples=["Bodega Central"])
    bodega_destino_id: Optional[int] = Field(default=None, description="Solo en los traslados.", examples=[None])
    bodega_destino_nombre: Optional[str] = Field(default=None, description="Solo en los traslados.", examples=[None])
    creado_por_id: int = Field(description="Id del usuario que creó la factura (el mismo `trazabilidad.bodeguero_id`).",
                               examples=[2])
    creado_por_nombre: Optional[str] = Field(default=None, description="Nombre de quien creó la factura.",
                                             examples=["Bodeguero Prueba"])
    total: Dinero = Field(examples=[36750])


class FacturaPaginado(BaseModel):
    """Respuesta del listado: {data, total, page, limit}."""
    data: List[FacturaResumen] = Field(description="Facturas de la página, de la más reciente a la más antigua.")
    total: int = Field(description="Cantidad total de facturas que cumplen los filtros.", examples=[1])
    page: int = Field(description="Página devuelta (empieza en 1).", examples=[1])
    limit: int = Field(description="Cantidad máxima de elementos por página.", examples=[10])
