# Formato de la respuesta de Estadísticas. Las partes comunes vienen siempre; los bloques de cada dashboard solo traen datos
# para el perfil que indica `generado_para` (los de los otros perfiles llegan en null).
from datetime import date
from typing import Dict, List, Optional, Union

from pydantic import BaseModel, Field

Numero = Union[int, float]


class PeriodoOut(BaseModel):
    fecha_inicio: date = Field(description="Primer día del periodo (incluido).", examples=["2026-11-01"])
    fecha_fin: date = Field(description="Último día del periodo (incluido).", examples=["2026-11-30"])


class OpcionOut(BaseModel):
    """Una opción de un filtro."""
    id: int = Field(examples=[2])
    nombre: str = Field(examples=["Bodega Centro"])


class FiltrosDisponiblesOut(BaseModel):
    """Solo lo que el usuario puede elegir. Una lista vacía significa que ese filtro no aplica a su rol."""
    empresas: List[OpcionOut] = Field(default_factory=list)
    bodegas: List[OpcionOut] = Field(default_factory=list)
    bodegueros: List[OpcionOut] = Field(default_factory=list)
    tipos: List[OpcionOut] = Field(default_factory=list)


class KpiOut(BaseModel):
    """Una tarjeta del panel."""
    clave: str = Field(description="Identificador fijo.", examples=["tasa_aceptacion"])
    titulo: str = Field(examples=["Tasa de aceptación"])
    valor: Numero = Field(description="Conteo, o porcentaje con hasta 1 decimal.", examples=[94.5])
    formato: str = Field(description="`numero` o `porcentaje`.", examples=["porcentaje"])
    alerta: bool = Field(description="`true` si hay que resaltarla.", examples=[False])


class DesgloseOut(BaseModel):
    """La tabla principal. Las columnas van en el mismo orden que las claves de cada fila."""
    titulo: str = Field(examples=["Rendimiento por Bodega"])
    columnas: List[str] = Field(examples=[["Bodega", "Emitidas", "Completadas", "Rechazadas", "Efectividad"]])
    filas: List[Dict[str, Union[int, str]]] = Field(
        examples=[[{"nombre": "Bodega Norte", "emitidas": 90, "completadas": 86, "rechazadas": 4, "efectividad": "95.6%"}]])


class PuntoFechaOut(BaseModel):
    fecha: date = Field(description="El día, o el primer día del mes si el periodo es de más de 62 días.", examples=["2026-11-01"])
    completadas: int = Field(examples=[14])
    rechazadas: int = Field(examples=[1])


class AlertaOut(BaseModel):
    """Una factura rechazada."""
    factura_id: int = Field(description="Id de la factura (`numero_factura` se puede repetir entre empresas).", examples=[42])
    numero_factura: str = Field(examples=["FE-0042"])
    motivo_rechazo: Optional[str] = Field(default=None, examples=["Caja golpeada al momento de la entrega"])
    fecha: date = Field(description="Día en que el cliente la rechazó.", examples=["2026-11-23"])


# ===== DASHBOARD DEL ADMIN =====

class GobernanzaOut(BaseModel):
    empresas_activas: int = Field(description="Total actual (no depende del periodo ni de los filtros).", examples=[12])
    empresas_pendientes: int = Field(description="Solicitudes por aprobar. Total actual.", examples=[2])
    clientes_globales: int = Field(description="Clientes registrados. Total actual.", examples=[340])
    volumen_facturas: int = Field(description="Facturas del periodo (con los filtros).", examples=[1250])


class SaludCicloOut(BaseModel):
    """Reparto de las facturas del periodo, en % con 1 decimal (0.0 si no hay facturas)."""
    completadas_pct: float = Field(description="`firmada` + `recibida`.", examples=[82.4])
    en_transito_pct: float = Field(description="`emitida` + `entregada`.", examples=[12.6])
    rechazadas_pct: float = Field(description="`rechazada`.", examples=[5.0])


class EmpresaRankingOut(BaseModel):
    id: int = Field(examples=[1])
    razon_social: str = Field(examples=["Distribuidora Andina S.A.S."])
    bodegas: int = Field(description="Bodegas que tiene hoy.", examples=[4])
    facturas: int = Field(description="Facturas del periodo.", examples=[310])
    efectividad: float = Field(description="% de sus facturas completadas, con 1 decimal.", examples=[91.3])


# ===== DASHBOARD DE LA EMPRESA =====

class SucursalOut(BaseModel):
    id: int = Field(description="Id de la bodega.", examples=[2])
    nombre: str = Field(examples=["Bodega Centro"])
    bodeguero: Optional[str] = Field(default=None, description="Bodeguero a cargo hoy, o null.", examples=["Pedro Gómez"])
    emitidas: int = Field(description="Total de facturas del periodo (no solo las que están en `emitida`).", examples=[90])
    completadas: int = Field(examples=[86])
    rechazadas: int = Field(examples=[4])
    efectividad: float = Field(description="% completadas sobre el total, con 1 decimal.", examples=[95.6])


class MotivoRechazoOut(BaseModel):
    motivo: str = Field(description="El texto del motivo (los iguales sin importar mayúsculas se agrupan).",
                        examples=["Caja golpeada al momento de la entrega"])
    cantidad: int = Field(examples=[3])
    porcentaje: float = Field(description="% sobre todas las rechazadas del periodo, con 1 decimal.", examples=[42.9])


class BodegueroRankingOut(BaseModel):
    id: int = Field(examples=[5])
    nombre: str = Field(examples=["Pedro Gómez"])
    bodega: Optional[str] = Field(default=None, description="Bodegas que tiene a cargo hoy, separadas por coma, o null.",
                                  examples=["Bodega Centro"])
    completadas: int = Field(description="Facturas que creó y quedaron completadas en el periodo.", examples=[40])
    efectividad: float = Field(description="% de sus facturas completadas, con 1 decimal.", examples=[93.0])


class TipoParticipacionOut(BaseModel):
    nombre: str = Field(description="Tipo de producto, o `Otros` para el resto.", examples=["Electrónica"])
    cantidad: Numero = Field(description="Unidades vendidas en el periodo (sin las facturas rechazadas).", examples=[120])
    porcentaje: float = Field(description="% sobre todas las unidades, con 1 decimal.", examples=[35.5])


# ===== DASHBOARD DEL BODEGUERO =====

class MetaTurnoOut(BaseModel):
    completadas: int = Field(examples=[18])
    total_asignadas: int = Field(description="Sus facturas del periodo.", examples=[25])
    porcentaje: float = Field(description="% completadas, con 1 decimal (0.0 sin facturas).", examples=[72.0])


class ColaOperativaOut(BaseModel):
    por_despachar: int = Field(description="En `emitida`.", examples=[4])
    esperando_firma: int = Field(description="En `entregada`.", examples=[2])
    rechazadas: int = Field(examples=[1])


class IncidenciaOut(BaseModel):
    """Una factura rechazada."""
    factura_id: int = Field(description="Id de la factura (`numero_factura` se puede repetir entre empresas).", examples=[42])
    numero_factura: str = Field(examples=["FE-0042"])
    cliente: str = Field(examples=["Juan Pérez"])
    motivo_rechazo: Optional[str] = Field(default=None, examples=["Caja golpeada al momento de la entrega"])
    fecha: date = Field(description="Día en que el cliente la rechazó.", examples=["2026-11-23"])


# ===== DASHBOARD DEL CLIENTE =====

class AccionRequeridaOut(BaseModel):
    pendientes_recibir_o_firmar: int = Field(description="Entregadas que todavía no acepta ni rechaza.", examples=[3])


class ResumenPersonalOut(BaseModel):
    aceptadas: int = Field(description="`firmada` + `recibida`.", examples=[20])
    rechazadas: int = Field(examples=[1])


class ProveedorOut(BaseModel):
    id: Optional[int] = Field(description="Id de la empresa; null en las facturas anteriores a las empresas.", examples=[1])
    razon_social: str = Field(description="`Sin empresa` si no tiene.", examples=["Distribuidora Andina S.A.S."])
    nit: Optional[str] = Field(default=None, description="Con dígito de verificación, o null.", examples=["900123456-1"])
    total_pedidos: int = Field(examples=[12])
    aceptadas: int = Field(examples=[10])
    rechazadas: int = Field(examples=[1])


class MovimientoOut(BaseModel):
    factura_id: int = Field(description="Id de la factura (`numero_factura` se puede repetir entre empresas).", examples=[42])
    numero_factura: str = Field(examples=["FE-0042"])
    empresa: str = Field(description="`Sin empresa` si no tiene.", examples=["Distribuidora Andina S.A.S."])
    estado: str = Field(description="`entregada`, `firmada`, `rechazada` o `recibida`.", examples=["firmada"])
    fecha: date = Field(description="Día de su último cambio de estado.", examples=["2026-11-23"])


class ResumenOut(BaseModel):
    """Panel de estadísticas del usuario de la sesión."""
    generado_para: str = Field(description="Qué dashboard pintar: `admin`, `empresa`, `bodeguero` o `cliente`. "
                                           "Los roles personalizados reciben `bodeguero`.", examples=["empresa"])
    periodo: PeriodoOut
    filtros_disponibles: FiltrosDisponiblesOut
    kpis: List[KpiOut] = Field(description="Las 4 tarjetas del rol.")
    desglose_principal: DesgloseOut
    serie_temporal: List[PuntoFechaOut] = Field(description="Facturas completadas y rechazadas según su fecha de emisión, sin huecos.")
    alertas_detalle: List[AlertaOut] = Field(description="Empresa y bodeguero: las últimas 5 rechazadas. A los demás, vacía.")
    # admin
    gobernanza: Optional[GobernanzaOut] = Field(default=None, description="Solo `admin`.")
    salud_ciclo: Optional[SaludCicloOut] = Field(default=None, description="Solo `admin`.")
    ranking_empresas: Optional[List[EmpresaRankingOut]] = Field(default=None, description="Solo `admin`: las 10 con más facturas.")
    # empresa
    sucursales: Optional[List[SucursalOut]] = Field(default=None, description="Solo `empresa`: todas sus bodegas.")
    motivos_rechazo: Optional[List[MotivoRechazoOut]] = Field(default=None, description="Solo `empresa`: los 5 más repetidos.")
    ranking_bodegueros: Optional[List[BodegueroRankingOut]] = Field(default=None, description="Solo `empresa`: los 10 primeros.")
    por_tipo: Optional[List[TipoParticipacionOut]] = Field(default=None, description="Solo `empresa`: los 5 primeros y `Otros`.")
    # bodeguero
    meta_turno: Optional[MetaTurnoOut] = Field(default=None, description="Solo `bodeguero`.")
    cola_operativa: Optional[ColaOperativaOut] = Field(default=None, description="Solo `bodeguero`.")
    incidencias_recientes: Optional[List[IncidenciaOut]] = Field(default=None, description="Solo `bodeguero`: las últimas 5.")
    # cliente
    accion_requerida: Optional[AccionRequeridaOut] = Field(default=None, description="Solo `cliente`.")
    resumen_personal: Optional[ResumenPersonalOut] = Field(default=None, description="Solo `cliente`.")
    proveedores: Optional[List[ProveedorOut]] = Field(default=None, description="Solo `cliente`.")
    ultimos_movimientos: Optional[List[MovimientoOut]] = Field(default=None, description="Solo `cliente`: los últimos 5.")
