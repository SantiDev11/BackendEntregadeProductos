# Formato de la respuesta de Estadísticas. Las partes comunes vienen siempre; los bloques de cada dashboard solo traen datos
# para el perfil que indica `generado_para` (los de los otros perfiles llegan en null).
from datetime import date
from typing import Dict, List, Optional, Union

from pydantic import BaseModel, Field

Numero = Union[int, float]


class PeriodoOut(BaseModel):
    fecha_inicio: date = Field(description="Primer día del periodo (incluido). Si no se pidió, el día de la primera factura (venta o traslado).",
                               examples=["2026-11-01"])
    fecha_fin: date = Field(description="Último día del periodo (incluido). Si no se pidió, hoy.", examples=["2026-11-30"])
    todo_el_historico: bool = Field(description="`true` si no llegó ninguna fecha: los números son de todo el histórico.",
                                    examples=[False])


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


class EstadosFacturasOut(BaseModel):
    """Las facturas del panel (ventas o, con `tipo_factura=traslado`, traslados), por estado."""
    pendiente: int = Field(examples=[12])
    completada: int = Field(examples=[230])
    rechazada: int = Field(examples=[8])


class ResumenTrasladosOut(BaseModel):
    """Los traslados entre bodegas del panel (con el periodo y los filtros), aparte de las ventas."""
    total: int = Field(examples=[20])
    pendientes: int = Field(examples=[5])
    completados: int = Field(examples=[13])
    rechazados: int = Field(examples=[2])


class PuntoFechaOut(BaseModel):
    fecha: date = Field(description="El día, o el primer día del mes o del año (según `agrupado_por`).", examples=["2026-11-01"])
    facturas: int = Field(description="Todas las emitidas en ese día, mes o año (ventas o traslados, según `tipo_factura`).", examples=[18])
    pendiente: int = Field(examples=[3])
    completadas: int = Field(examples=[14])
    rechazadas: int = Field(examples=[1])
    total_facturado: Numero = Field(description="Suma en $ (total con IVA) de sus ventas completadas.", examples=[5250000])


class RutaTrasladoOut(BaseModel):
    """Los traslados de una bodega a otra."""
    bodega_origen_id: int = Field(examples=[2])
    bodega_origen: str = Field(examples=["Bodega Centro"])
    bodega_destino_id: int = Field(examples=[3])
    bodega_destino: str = Field(examples=["Bodega Norte"])
    total: int = Field(examples=[8])
    pendientes: int = Field(examples=[2])
    completados: int = Field(examples=[5])
    rechazados: int = Field(examples=[1])


class IncidenciaTrasladoOut(BaseModel):
    """Un traslado rechazado."""
    factura_id: int = Field(examples=[42])
    numero_factura: str = Field(examples=["FE-0042"])
    bodega_origen: Optional[str] = Field(default=None, examples=["Bodega Centro"])
    bodega_destino: Optional[str] = Field(default=None, examples=["Bodega Norte"])
    motivo_rechazo: Optional[str] = Field(default=None, examples=["Caja golpeada al momento de la entrega"])
    fecha: date = Field(description="Día en que se rechazó.", examples=["2026-11-23"])


class EstadisticasTrasladosOut(ResumenTrasladosOut):
    """Todo lo de los traslados. Viene siempre, sea cual sea `tipo_factura`."""
    serie_temporal: List[PuntoFechaOut] = Field(description="Igual que la del panel (mismas fechas y campos), pero de los traslados; "
                                                            "`total_facturado` siempre es 0.")
    rutas: List[RutaTrasladoOut] = Field(description="Las 10 rutas (origen y destino) con más traslados.")
    incidencias: List[IncidenciaTrasladoOut] = Field(description="Los últimos 5 traslados rechazados.")


class AlertaOut(BaseModel):
    """Una factura rechazada."""
    factura_id: int = Field(description="Id de la factura (`numero_factura` se puede repetir entre empresas).", examples=[42])
    numero_factura: str = Field(examples=["FE-0042"])
    motivo_rechazo: Optional[str] = Field(default=None, examples=["Caja golpeada al momento de la entrega"])
    fecha: date = Field(description="Día en que se rechazó.", examples=["2026-11-23"])


# ===== DASHBOARD DEL ADMIN =====

class GobernanzaOut(BaseModel): 
    empresas_activas: int = Field(description="Empresas activas hoy registradas hasta `fecha_fin` (sin fecha_fin: todas). "
                                              "No depende de los filtros.", examples=[12])
    empresas_pendientes: int = Field(description="Solicitudes por aprobar registradas hasta `fecha_fin`.", examples=[2])
    clientes_globales: int = Field(description="Clientes distintos (por documento) de las ventas hasta `fecha_fin`.", examples=[340])
    volumen_facturas: int = Field(description="Facturas del periodo (con los filtros).", examples=[1250])


class SaludCicloOut(BaseModel):
    """Reparto de las facturas del periodo, en % con 1 decimal (0.0 si no hay facturas)."""
    completadas_pct: float = Field(description="`completada`.", examples=[82.4])
    en_transito_pct: float = Field(description="`pendiente`.", examples=[12.6])
    rechazadas_pct: float = Field(description="`rechazada`.", examples=[5.0])


class EmpresaRankingOut(BaseModel):
    id: int = Field(examples=[1])
    razon_social: str = Field(examples=["Distribuidora Andina S.A.S."])
    bodegas: int = Field(description="Bodegas que tiene hoy.", examples=[4])
    facturas: int = Field(description="Facturas del periodo.", examples=[310])
    completadas: int = Field(description="Facturas `completada` del periodo.", examples=[250])
    total_facturado: Numero = Field(description="Suma en $ (total con IVA) de sus ventas completadas del periodo.",
                                    examples=[48250000.5])
    efectividad: float = Field(description="% de sus facturas completadas, con 1 decimal.", examples=[91.3])


# ===== DASHBOARD DE LA EMPRESA =====

class SucursalOut(BaseModel):
    id: int = Field(description="Id de la bodega.", examples=[2])
    nombre: str = Field(examples=["Bodega Centro"])
    bodeguero: Optional[str] = Field(default=None, description="Bodeguero a cargo hoy, o null.", examples=["Pedro Gómez"])
    emitidas: int = Field(description="Total de facturas del periodo, en cualquier estado.", examples=[90])
    completadas: int = Field(examples=[86])
    rechazadas: int = Field(examples=[4])
    pendientes: int = Field(description="Facturas `pendiente`.", examples=[6])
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
    completadas: int = Field(description="Facturas que creó en el periodo y están completadas.", examples=[40])
    total_facturado: Numero = Field(description="Suma en $ (total con IVA) de las ventas que creó y están completadas.",
                                    examples=[12500000])
    efectividad: float = Field(description="% de sus facturas completadas, con 1 decimal.", examples=[93.0])


class TipoParticipacionOut(BaseModel):
    """Un producto de las ventas completadas del periodo."""
    nombre: str = Field(description="El producto (del catálogo o libre), o `Otros`.",
                        examples=["Panela"])
    cantidad: Numero = Field(description="Unidades vendidas.", examples=[120])
    monto: Numero = Field(description="Suma en $ de esas líneas (total con IVA).", examples=[744000])
    porcentaje: float = Field(description="% del `monto` sobre el de todos los productos, con 1 decimal.", examples=[35.5])


# ===== DASHBOARD DEL BODEGUERO =====

class MetaTurnoOut(BaseModel):
    completadas: int = Field(examples=[18])
    total_asignadas: int = Field(description="Sus facturas del periodo.", examples=[25])
    porcentaje: float = Field(description="% completadas, con 1 decimal (0.0 sin facturas).", examples=[72.0])


class ColaOperativaOut(BaseModel):
    pendientes: int = Field(description="En `pendiente`: ventas o traslados, según `tipo_factura`.", examples=[4])
    rechazadas: int = Field(examples=[1])


class IncidenciaOut(BaseModel):
    """Una factura rechazada."""
    factura_id: int = Field(description="Id de la factura (`numero_factura` se puede repetir entre empresas).", examples=[42])
    numero_factura: str = Field(examples=["FE-0042"])
    cliente: Optional[str] = Field(default=None, description="`null` en los traslados.", examples=["Juan Pérez"])
    motivo_rechazo: Optional[str] = Field(default=None, examples=["Caja golpeada al momento de la entrega"])
    fecha: date = Field(description="Día en que se rechazó.", examples=["2026-11-23"])


class ResumenOut(BaseModel):
    """Panel de estadísticas del usuario de la sesión."""
    generado_para: str = Field(description="Qué dashboard pintar: `admin`, `empresa` o `bodeguero`. "
                                           "Los roles personalizados reciben `bodeguero`.", examples=["empresa"])
    periodo: PeriodoOut
    filtros_disponibles: FiltrosDisponiblesOut
    kpis: List[KpiOut] = Field(description="Las 4 tarjetas del rol.")
    desglose_principal: DesgloseOut
    estados_facturas: EstadosFacturasOut
    agrupado_por: str = Field(description="Cómo viene `serie_temporal`: `dia`, `mes` o `anio`.", examples=["mes"])
    serie_temporal: List[PuntoFechaOut] = Field(description="Las facturas del panel según su fecha de emisión, sin huecos.")
    alertas_detalle: List[AlertaOut] = Field(description="Empresa y bodeguero: las últimas 5 rechazadas: del `tipo_factura` pedido o, sin él, "
                                                         "ventas y traslados. A los demás, vacía.")
    resumen_traslados: ResumenTrasladosOut = Field(description="Los conteos de `estadisticas_traslados`.")
    estadisticas_traslados: EstadisticasTrasladosOut
    # admin
    gobernanza: Optional[GobernanzaOut] = Field(default=None, description="Solo `admin`.")
    salud_ciclo: Optional[SaludCicloOut] = Field(default=None, description="Solo `admin`.")
    ranking_empresas: Optional[List[EmpresaRankingOut]] = Field(default=None, description="Solo `admin`: las 10 que más "
                                                                "facturaron (`total_facturado`).")
    # empresa
    sucursales: Optional[List[SucursalOut]] = Field(default=None, description="Solo `empresa`: todas sus bodegas.")
    motivos_rechazo: Optional[List[MotivoRechazoOut]] = Field(default=None, description="Solo `empresa`: los 5 más repetidos.")
    ranking_bodegueros: Optional[List[BodegueroRankingOut]] = Field(default=None, description="Solo `empresa`: los 10 que más "
                                                                    "facturaron (`total_facturado`).")
    por_tipo: Optional[List[TipoParticipacionOut]] = Field(default=None, description="`empresa` y `bodeguero`: productos más "
                                                           "facturados por `monto`, los 5 primeros y `Otros`.")
    # bodeguero
    meta_turno: Optional[MetaTurnoOut] = Field(default=None, description="Solo `bodeguero`.")
    cola_operativa: Optional[ColaOperativaOut] = Field(default=None, description="Solo `bodeguero`.")
    incidencias_recientes: Optional[List[IncidenciaOut]] = Field(default=None, description="Solo `bodeguero`: las últimas 5.")
