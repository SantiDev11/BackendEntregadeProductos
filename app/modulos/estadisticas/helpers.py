# Validaciones y ayudas del módulo Estadísticas. Si algo no se cumple, lanzan el error de errors.py.
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.core.alcance import Alcance
from app.modulos.estadisticas import errors, queries
from app.modulos.estadisticas.schemas import AlertaOut, EstadosFacturasOut, KpiOut, PuntoFechaOut
from app.modulos.facturas.models import TIPOS_FACTURA

MAX_DIAS_POR_DIA = 62  # sin ?agrupar_por=, hasta ~2 meses la serie va día por día; si el rango es mayor, mes por mes
AGRUPACIONES = ("dia", "mes", "anio")  # valores de ?agrupar_por=


# ===== FILTROS =====

# Qué filtros acepta cada perfil; los demás se ignoran (el alcance siempre sale del token)
FILTROS = {"admin": ("empresa_id", "estado", "tipo_factura"), "empresa": ("bodega_id", "bodeguero_id", "tipo_id", "tipo_factura"),
           "bodeguero": ("tipo_id", "estado", "tipo_factura")}

# Valores de ?estado= en cada perfil. Para el admin es el estado de la EMPRESA; para los demás agrupa los de la factura
TODAS = "todas"
ESTADOS = {"admin": (TODAS, "activa", "pendiente", "suspendida", "rechazada"),
           "bodeguero": (TODAS, "pendientes", "completadas", "rechazadas")}


@dataclass(frozen=True)
class Filtros:
    empresa_id: int | None = None
    bodega_id: int | None = None
    bodeguero_id: int | None = None
    tipo_id: int | None = None
    estado: str | None = None
    tipo_factura: str | None = None  # None: el panel es de las ventas


def perfil_de(alcance: Alcance) -> str:
    """Qué panel recibe: el de su rol. Los roles personalizados reciben el del bodeguero, pero con todas las facturas
    de su alcance (todas las empresas, o la suya si tiene), no solo las que crearon."""
    rol = alcance.usuario.rol.nombre
    return rol if rol in FILTROS else "bodeguero"


def validar(db: Session, alcance: Alcance, perfil: str, f: Filtros, fecha_inicio: str | None,
            fecha_fin: str | None, agrupar_por: str | None) -> tuple[Filtros, date | None, date | None, str | None]:
    """El único validador de Estadísticas. Devuelve (filtros, inicio, fin, agrupación):
    - Las fechas pedidas (AAAA-MM-DD), o None si no llegan o llegan vacías (sin límite: todo el histórico). 422 si alguna
      no es una fecha o si `fecha_fin` es anterior a `fecha_inicio`.
    - Solo los filtros que el perfil puede usar. 422 si el estado o el tipo de factura no es válido y 403 si una empresa pide una bodega
      que no es suya.
    - Cómo se agrupa `serie_temporal` (dia, mes o anio), o None si no llega (lo decide el largo del periodo). 422 si es otra."""
    fechas = {}
    for campo, valor in (("fecha_inicio", fecha_inicio), ("fecha_fin", fecha_fin)):
        valor = (valor or "").strip()
        try:
            fechas[campo] = date.fromisoformat(valor) if valor else None
        except ValueError:
            raise errors.fecha_invalida(campo) from None
    inicio, fin = fechas["fecha_inicio"], fechas["fecha_fin"]
    if inicio is not None and fin is not None and fin < inicio:
        raise errors.rango_invalido()

    f = replace(f, **{campo: None for campo in Filtros.__dataclass_fields__ if campo not in FILTROS[perfil]})
    if f.estado is not None:
        estado = f.estado.strip().lower()
        if estado and estado not in ESTADOS[perfil]:
            raise errors.estado_invalido(ESTADOS[perfil])
        f = replace(f, estado=None if estado in ("", TODAS) else estado)
    if f.tipo_factura is not None:
        tipo = f.tipo_factura.strip().lower() or None
        if tipo is not None and tipo not in TIPOS_FACTURA:
            raise errors.tipo_factura_invalido()
        f = replace(f, tipo_factura=tipo)
    if f.bodega_id is not None:
        bodega = queries.obtener_bodega(db, f.bodega_id)
        if bodega is None or not alcance.incluye(bodega):
            raise errors.bodega_de_otra_empresa()

    agrupacion = (agrupar_por or "").strip().lower() or None
    if agrupacion is not None and agrupacion not in AGRUPACIONES:
        raise errors.agrupacion_invalida(AGRUPACIONES)
    return f, inicio, fin, agrupacion


# ===== PERIODO =====

def periodo(desde: date | None, hasta: date | None, primera: date | None, ultima: date | None,
            hoy: date | None = None) -> tuple[date, date]:
    """Las fechas que se informan en `periodo` y que recorre `serie_temporal`. Lo que no se pidió sale de las facturas:
    sin `desde`, el día de la primera (`primera`); sin `hasta`, hoy (o el día de la última, si fuera posterior).
    Sin facturas ni fechas, hoy."""
    hoy = hoy or date.today()
    fin = hasta or max(hoy, ultima or hoy)
    inicio = desde or min(primera or fin, fin)
    return inicio, max(fin, inicio)


def numero(valor) -> int | float:
    """Número con máximo 2 decimales; si no tiene decimales sale entero (24 y no 24.0)."""
    valor = round(Decimal(valor or 0), 2)
    return int(valor) if valor == valor.to_integral_value() else float(valor)


def porcentaje(parte: int, total: int) -> Decimal:
    """% de `parte` sobre `total` con 1 decimal (0 si no hay total)."""
    return (Decimal(parte) * 100 / total).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP) if total else Decimal("0.0")


def kpi(clave: str, titulo: str, valor, alerta: bool = False, formato: str = "numero") -> KpiOut:
    return KpiOut(clave=clave, titulo=titulo, valor=numero(valor), formato=formato, alerta=alerta)


def pct(parte, total) -> float:
    """% de `parte` sobre `total` como número con 1 decimal (0.0 si no hay total)."""
    return float(porcentaje(parte, total))


def efectividad(completadas: int, total: int) -> str:
    """"95.6%": facturas completadas sobre el total (para las filas de `desglose_principal`)."""
    return f"{porcentaje(completadas, total)}%"


def agrupacion_de(desde: date, hasta: date) -> str:
    """Cómo se agrupa la serie si no se pide: por día o, si el periodo es largo, por mes."""
    return "dia" if (hasta - desde).days < MAX_DIAS_POR_DIA else "mes"


def inicio_del_grupo(dia: date, agrupacion: str) -> date:
    """El día con el que se identifica su grupo: él mismo, el primero del mes o el primero del año."""
    return {"dia": dia, "mes": dia.replace(day=1), "anio": dia.replace(month=1, day=1)}[agrupacion]


def grupos(desde: date, hasta: date, agrupacion: str) -> list[date]:
    """Todos los días, meses o años del periodo (el primer día de cada uno)."""
    if agrupacion == "dia":
        return [desde + timedelta(days=i) for i in range((hasta - desde).days + 1)]
    if agrupacion == "anio":
        return [date(a, 1, 1) for a in range(desde.year, hasta.year + 1)]
    meses = range(desde.year * 12 + desde.month - 1, hasta.year * 12 + hasta.month)
    return [date(m // 12, m % 12 + 1, 1) for m in meses]


def serie_temporal(por_dia: dict[date, tuple], desde: date, hasta: date, agrupacion: str) -> list[PuntoFechaOut]:
    """Facturas (todas y por estado) y lo facturado de cada día, mes o año del periodo, con 0 donde no hay."""
    puntos = {d: [0, 0, 0, 0, Decimal(0)] for d in grupos(desde, hasta, agrupacion)}
    for dia, valores in por_dia.items():
        punto = puntos[inicio_del_grupo(dia, agrupacion)]
        for i, valor in enumerate(valores):
            punto[i] += valor
    return [PuntoFechaOut(fecha=d, facturas=n, pendiente=p, completadas=c, rechazadas=r, total_facturado=numero(f))
            for d, (n, p, c, r, f) in puntos.items()]


def estados_facturas(por_dia: dict[date, tuple]) -> EstadosFacturasOut:
    """Cuántas facturas del panel hay en cada estado: la suma de los días, así siempre cuadra con la serie."""
    pendiente, completada, rechazada = (sum(dia[i] for dia in por_dia.values()) for i in (1, 2, 3))
    return EstadosFacturasOut(pendiente=pendiente, completada=completada, rechazada=rechazada)


def alertas(filas) -> list[AlertaOut]:
    """Las filas de queries.ultimas_rechazadas, sin el cliente."""
    return [AlertaOut(factura_id=i, numero_factura=numero_, motivo_rechazo=motivo, fecha=fecha.date())
            for i, numero_, _, motivo, fecha in filas]

