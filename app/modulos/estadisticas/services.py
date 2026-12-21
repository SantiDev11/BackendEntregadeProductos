# Lógica del endpoint de Estadísticas. El router solo recibe la petición y llama a resumen().
# Un dashboard por perfil (admin, empresa y bodeguero). Los cálculos se hacen en MySQL (ver queries.py).
from datetime import date

from sqlalchemy.orm import Session

from app.core.alcance import Alcance, alcance_de
from app.modulos.estadisticas import queries
from app.modulos.estadisticas.helpers import (Filtros, agrupacion_de, alertas, efectividad, estados_facturas, kpi, numero, pct, perfil_de,
                                              periodo, porcentaje, serie_temporal, validar)
from app.modulos.estadisticas.schemas import (BodegueroRankingOut, ColaOperativaOut, DesgloseOut, EmpresaRankingOut,
                                              EstadisticasTrasladosOut, FiltrosDisponiblesOut, GobernanzaOut, IncidenciaOut,
                                              IncidenciaTrasladoOut, KpiOut, MetaTurnoOut, MotivoRechazoOut, OpcionOut, PeriodoOut,
                                              ResumenOut, ResumenTrasladosOut, RutaTrasladoOut, SaludCicloOut,
                                              SucursalOut, TipoParticipacionOut)
from app.modulos.usuarios.models import Usuario

ALERTA_RECHAZO = 10  # % de rechazo a partir del cual (sin incluirlo) se alerta a la empresa
TOP_EMPRESAS = 10
TOP_BODEGUEROS = 10
TOP_TIPOS = 5  # en por_tipo, el resto se suma en "Otros"
OTROS = "Otros"


def resumen(db: Session, usuario: Usuario, fecha_inicio: str | None, fecha_fin: str | None, pedidos: Filtros,
            agrupar_por: str | None = None) -> ResumenOut:
    """Panel según el rol, con la misma regla de dueño de GET /facturas (así los números cuadran con su listado):
    admin todas (o las de una empresa), empresa las suyas, bodeguero las que creó, las de sus bodegas y los traslados que recibe, y los roles
    personalizados todas las de su alcance. Sin fechas, todo el histórico; con fechas, el rango aplica a todos los bloques.
    El panel es de las ventas o, con tipo_factura=traslado, de los traslados. estadisticas_traslados viene siempre."""
    alcance = alcance_de(usuario, pedidos.empresa_id)  # empresa_id solo cuenta aquí si ve todas las empresas
    perfil = perfil_de(alcance)
    filtros, desde, hasta, agrupacion = validar(db, alcance, perfil, pedidos, fecha_inicio, fecha_fin, agrupar_por)
    condiciones = queries.condiciones_panel(alcance, perfil, filtros, desde, hasta)
    del_panel = queries.solo_tipo(condiciones, filtros.tipo_factura or "venta")
    traslados = queries.solo_tipo(condiciones, "traslado")
    # Avisos, no métricas: si no se pidió un tipo, salen los rechazos de ventas y de traslados
    ultimas = queries.ultimas_rechazadas(db, del_panel if filtros.tipo_factura else condiciones) if perfil in ("empresa", "bodeguero") else []
    kpis, desglose, opciones, dashboard = PANELES[perfil](db, alcance, del_panel, filtros, hasta, ultimas)
    # Lo que no se pidió sale de las facturas (de los dos tipos, porque sus series comparten fechas): desde la primera, hasta hoy
    primera, ultima = queries.rango_emision(db, condiciones) if desde is None or hasta is None else (None, None)
    inicio, fin = periodo(desde, hasta, primera, ultima)
    agrupacion = agrupacion or agrupacion_de(inicio, fin)
    por_dia = queries.por_dia(db, del_panel)
    de_traslados = _estadisticas_traslados(db, traslados, inicio, fin, agrupacion)

    return ResumenOut(
        generado_para=perfil,
        periodo=PeriodoOut(fecha_inicio=inicio, fecha_fin=fin, todo_el_historico=desde is None and hasta is None),
        filtros_disponibles=opciones,
        kpis=kpis,
        desglose_principal=desglose,
        estados_facturas=estados_facturas(por_dia),
        agrupado_por=agrupacion,
        serie_temporal=serie_temporal(por_dia, inicio, fin, agrupacion),
        alertas_detalle=alertas(ultimas),
        resumen_traslados=ResumenTrasladosOut(**de_traslados.model_dump(include=set(ResumenTrasladosOut.model_fields))),
        estadisticas_traslados=de_traslados,
        **dashboard,
    )


# ===== UN PANEL POR PERFIL: (kpis, desglose_principal, filtros_disponibles, bloques de su dashboard) =====
# `condiciones`: solo las facturas del tipo del panel. `ultimas`: las últimas rechazadas.

Panel = tuple[list[KpiOut], DesgloseOut, FiltrosDisponiblesOut, dict]


def _opciones(filas) -> list[OpcionOut]:
    return [OpcionOut(id=i, nombre=nombre) for i, nombre in filas]


def _conteo(db: Session, condiciones: list) -> tuple[int, int, int, int]:
    """(total, pendientes, completadas, rechazadas) de las facturas del panel."""
    estados = queries.conteo_por_estado(db, condiciones)
    return sum(estados.values()), *(estados.get(e, 0) for e in (queries.PENDIENTE, queries.COMPLETADA, queries.RECHAZADA))


def _estadisticas_traslados(db: Session, condiciones: list, inicio: date, fin: date, agrupacion: str) -> EstadisticasTrasladosOut:
    """Todo lo de los traslados. `condiciones`: solo los traslados."""
    total, pendientes, completados, rechazados = _conteo(db, condiciones)
    return EstadisticasTrasladosOut(
        total=total, pendientes=pendientes, completados=completados, rechazados=rechazados,
        serie_temporal=serie_temporal(queries.por_dia(db, condiciones), inicio, fin, agrupacion),
        rutas=[RutaTrasladoOut(bodega_origen_id=oi, bodega_origen=o, bodega_destino_id=di, bodega_destino=d, total=n,
                               pendientes=int(p), completados=int(c), rechazados=int(r))
               for oi, o, di, d, n, p, c, r in queries.rutas_traslados(db, condiciones)],
        incidencias=[IncidenciaTrasladoOut(factura_id=i, numero_factura=n, bodega_origen=o, bodega_destino=d, motivo_rechazo=motivo,
                                           fecha=fecha.date())
                     for i, n, o, d, motivo, fecha in queries.traslados_rechazados(db, condiciones)])


def _panel_admin(db: Session, alcance: Alcance, condiciones: list, f: Filtros, hasta: date | None, ultimas: list) -> Panel:
    total, en_transito, completadas, rechazadas = _conteo(db, condiciones)
    # Los totales de la plataforma no dependen de los filtros: son los registrados hasta el fin del periodo
    empresas = queries.empresas_por_estado(db, hasta)
    activas, pendientes = empresas.get("activa", 0), empresas.get("pendiente", 0)
    clientes = queries.clientes_atendidos(db, hasta)
    filas = queries.por_empresa(db, alcance, condiciones, f.estado)  # de más facturas a menos
    volumen = filas[:TOP_EMPRESAS]
    # El ranking, por lo facturado (ventas completadas); a igual monto, el orden por volumen
    ranking = sorted(filas, key=lambda e: -e[6])[:TOP_EMPRESAS]

    kpis = [
        kpi("empresas_activas", "Empresas activas", activas),
        kpi("empresas_pendientes", "Solicitudes pendientes", pendientes, alerta=pendientes > 0),
        kpi("clientes_globales", "Clientes atendidos", clientes),
        kpi("tasa_entrega_global", "Tasa de entrega", porcentaje(completadas, total), formato="porcentaje"),
    ]
    desglose = DesgloseOut(
        titulo="Top Empresas por Volumen", columnas=["Empresa", "Bodegas", "Facturas", "Rechazadas", "Efectividad"],
        filas=[{"nombre": nombre, "bodegas": bodegas, "facturas": n, "rechazadas": int(r), "efectividad": efectividad(int(c), n)}
               for _, nombre, bodegas, n, c, r, _ in volumen])
    dashboard = {
        "gobernanza": GobernanzaOut(empresas_activas=activas, empresas_pendientes=pendientes, clientes_globales=clientes,
                                    volumen_facturas=total),
        "salud_ciclo": SaludCicloOut(completadas_pct=pct(completadas, total), en_transito_pct=pct(en_transito, total),
                                     rechazadas_pct=pct(rechazadas, total)),
        "ranking_empresas": [EmpresaRankingOut(id=i, razon_social=nombre, bodegas=bodegas, facturas=n, completadas=int(c),
                                               total_facturado=numero(facturado), efectividad=pct(int(c), n))
                             for i, nombre, bodegas, n, c, _, facturado in ranking],
    }
    return kpis, desglose, FiltrosDisponiblesOut(empresas=_opciones(queries.opciones_empresas(db))), dashboard


def _ranking_bodegueros(db: Session, alcance: Alcance, condiciones: list, f: Filtros) -> list[BodegueroRankingOut]:
    """Los bodegueros de la empresa, del que más facturó (ventas completadas) al que menos; a igual monto, el que más completó y
    después el más efectivo."""
    filas = queries.por_bodeguero(db, alcance, condiciones, f.bodeguero_id)
    a_cargo = queries.bodegas_a_cargo(db, [i for i, *_ in filas])
    ranking = [BodegueroRankingOut(id=i, nombre=nombre, bodega=", ".join(a_cargo[i]) if i in a_cargo else None,
                                   completadas=int(c), total_facturado=numero(facturado), efectividad=pct(int(c), int(n)))
               for i, nombre, n, c, facturado in filas]
    ranking.sort(key=lambda b: (-b.total_facturado, -b.completadas, -b.efectividad, b.nombre, b.id))
    return ranking[:TOP_BODEGUEROS]


def _por_tipo(db: Session, condiciones: list) -> list[TipoParticipacionOut]:
    """Productos más facturados (ventas completadas) por monto: los primeros TOP_TIPOS y el resto sumado en "Otros"."""
    filas = queries.productos_facturados(db, condiciones)
    total = sum(m for _, _, m in filas)
    principales, resto = filas[:TOP_TIPOS], filas[TOP_TIPOS:]
    if resto:
        principales = [*principales, (OTROS, sum(c for _, c, _ in resto), sum(m for _, _, m in resto))]
    return [TipoParticipacionOut(nombre=nombre, cantidad=numero(c), monto=numero(m), porcentaje=pct(m, total))
            for nombre, c, m in principales]


def _panel_empresa(db: Session, alcance: Alcance, condiciones: list, f: Filtros, hasta: date | None, ultimas: list) -> Panel:
    total, pendientes, completadas, rechazadas = _conteo(db, condiciones)
    tasa_rechazo = porcentaje(rechazadas, total)
    bodegas = queries.por_bodega(db, alcance, condiciones, f.bodega_id)
    motivos, total_rechazadas = queries.motivos_rechazo(db, condiciones)

    kpis = [
        kpi("total_facturas", "Facturas del periodo", total),
        kpi("pendientes_cierre", "Pendientes", pendientes, alerta=pendientes > 0),
        kpi("tasa_aceptacion", "Tasa de aceptación", porcentaje(completadas, total), formato="porcentaje"),
        kpi("tasa_rechazo", "Tasa de rechazo", tasa_rechazo, alerta=tasa_rechazo > ALERTA_RECHAZO, formato="porcentaje"),
    ]
    desglose = DesgloseOut(
        titulo="Rendimiento por Bodega", columnas=["Bodega", "Emitidas", "Completadas", "Rechazadas", "Efectividad"],
        filas=[{"nombre": nombre, "emitidas": n, "completadas": int(c), "rechazadas": int(r), "efectividad": efectividad(int(c), n)}
               for _, nombre, _, n, c, r, _ in bodegas])
    opciones = FiltrosDisponiblesOut(
        bodegas=_opciones(queries.opciones_bodegas(db, alcance)),
        bodegueros=_opciones(queries.opciones_bodegueros(db, alcance)),
        tipos=_opciones(queries.opciones_tipos(db, queries.bodegas_del_usuario(db, alcance))))
    dashboard = {
        "sucursales": [SucursalOut(id=i, nombre=nombre, bodeguero=bodeguero, emitidas=n, completadas=int(c), rechazadas=int(r),
                                   pendientes=int(p), efectividad=pct(int(c), n))
                       for i, nombre, bodeguero, n, c, r, p in bodegas],
        "motivos_rechazo": [MotivoRechazoOut(motivo=m, cantidad=c, porcentaje=pct(c, total_rechazadas)) for m, c in motivos],
        "ranking_bodegueros": _ranking_bodegueros(db, alcance, condiciones, f),
        "por_tipo": _por_tipo(db, condiciones),
    }
    return kpis, desglose, opciones, dashboard


def _panel_bodeguero(db: Session, alcance: Alcance, condiciones: list, f: Filtros, hasta: date | None, ultimas: list) -> Panel:
    total, pendientes, completadas, rechazadas = _conteo(db, condiciones)
    kpis = [
        kpi("total_facturas", "Facturas del periodo", total),
        kpi("pendientes", "Pendientes", pendientes),
        kpi("completadas", "Completadas", completadas),
        kpi("rechazadas", "Rechazadas", rechazadas),
    ]
    desglose = DesgloseOut(
        titulo="Actividad por Tipo de Producto", columnas=["Tipo Producto", "Emitidas", "Completadas", "Rechazadas"],
        filas=[{"nombre": nombre, "emitidas": n, "completadas": c, "rechazadas": r}
               for nombre, n, c, r in queries.por_tipo(db, condiciones, f.tipo_id)])
    opciones = FiltrosDisponiblesOut(tipos=_opciones(queries.opciones_tipos(db, queries.bodegas_del_usuario(db, alcance))))
    dashboard = {
        "meta_turno": MetaTurnoOut(completadas=completadas, total_asignadas=total, porcentaje=pct(completadas, total)),
        "cola_operativa": ColaOperativaOut(pendientes=pendientes, rechazadas=rechazadas),
        "incidencias_recientes": [IncidenciaOut(factura_id=i, numero_factura=n, cliente=cliente, motivo_rechazo=motivo,
                                                fecha=fecha.date())
                                  for i, n, cliente, motivo, fecha in ultimas],
        "por_tipo": _por_tipo(db, condiciones),
    }
    return kpis, desglose, opciones, dashboard


PANELES = {"admin": _panel_admin, "empresa": _panel_empresa, "bodeguero": _panel_bodeguero}
