# Lógica del endpoint de Estadísticas. El router solo recibe la petición y llama a resumen().
# Un dashboard por perfil (admin, empresa, bodeguero y cliente). Los cálculos se hacen en MySQL (ver queries.py).
from datetime import date

from sqlalchemy.orm import Session

from app.core.alcance import Alcance, alcance_de
from app.modulos.estadisticas import queries
from app.modulos.estadisticas.helpers import (Filtros, alertas, efectividad, kpi, numero, pct, perfil_de, periodo, porcentaje,
                                              serie_temporal, validar)
from app.modulos.estadisticas.schemas import (AccionRequeridaOut, BodegueroRankingOut, ColaOperativaOut, DesgloseOut,
                                              EmpresaRankingOut, FiltrosDisponiblesOut, GobernanzaOut, IncidenciaOut, KpiOut,
                                              MetaTurnoOut, MotivoRechazoOut, MovimientoOut, OpcionOut, PeriodoOut, ProveedorOut,
                                              ResumenOut, ResumenPersonalOut, SaludCicloOut, SucursalOut, TipoParticipacionOut)
from app.modulos.usuarios.models import Usuario

ALERTA_RECHAZO = 10  # % de rechazo a partir del cual (sin incluirlo) se alerta a la empresa
TOP_EMPRESAS = 10
TOP_BODEGUEROS = 10
TOP_TIPOS = 5  # en por_tipo, el resto se suma en "Otros"
OTROS = "Otros"


def resumen(db: Session, usuario: Usuario, fecha_inicio: str | None, fecha_fin: str | None, pedidos: Filtros) -> ResumenOut:
    """Panel según el rol, con la misma regla de dueño de GET /facturas (así los números cuadran con su listado):
    admin todas (o las de una empresa), empresa las suyas, cliente las suyas, bodeguero solo las que creó y los roles
    personalizados todas las de su alcance. Sin fechas, todo el histórico; con fechas, el rango aplica a todos los bloques."""
    alcance = alcance_de(usuario, pedidos.empresa_id)  # empresa_id solo cuenta aquí si ve todas las empresas
    perfil = perfil_de(alcance)
    filtros, desde, hasta = validar(db, alcance, perfil, pedidos, fecha_inicio, fecha_fin)
    condiciones = queries.condiciones_panel(alcance, perfil, filtros, desde, hasta)
    kpis, desglose, opciones, dashboard = PANELES[perfil](db, alcance, condiciones, filtros, hasta)
    # Lo que no se pidió sale de las facturas: desde la primera, hasta hoy
    primera, ultima = queries.rango_emision(db, condiciones) if desde is None or hasta is None else (None, None)
    inicio, fin = periodo(desde, hasta, primera, ultima)

    return ResumenOut(
        generado_para=perfil,
        periodo=PeriodoOut(fecha_inicio=inicio, fecha_fin=fin, todo_el_historico=desde is None and hasta is None),
        filtros_disponibles=opciones,
        kpis=kpis,
        desglose_principal=desglose,
        serie_temporal=serie_temporal(queries.por_dia(db, condiciones), inicio, fin),
        alertas_detalle=alertas(queries.ultimas_rechazadas(db, condiciones)) if perfil in ("empresa", "bodeguero") else [],
        **dashboard,
    )


# ===== UN PANEL POR PERFIL: (kpis, desglose_principal, filtros_disponibles, bloques de su dashboard) =====

Panel = tuple[list[KpiOut], DesgloseOut, FiltrosDisponiblesOut, dict]


def _opciones(filas) -> list[OpcionOut]:
    return [OpcionOut(id=i, nombre=nombre) for i, nombre in filas]


def _conteo(db: Session, condiciones: list) -> tuple[dict[str, int], int, int, int]:
    """(por estado, total, completadas, rechazadas) de las facturas del panel."""
    estados = queries.conteo_por_estado(db, condiciones)
    completadas = sum(estados.get(e, 0) for e in queries.COMPLETADAS)
    return estados, sum(estados.values()), completadas, estados.get("rechazada", 0)


def _panel_admin(db: Session, alcance: Alcance, condiciones: list, f: Filtros, hasta: date | None) -> Panel:
    estados, total, completadas, rechazadas = _conteo(db, condiciones)
    en_transito = sum(estados.get(e, 0) for e in queries.PENDIENTES)
    # Los totales de la plataforma no dependen de los filtros: son los registrados hasta el fin del periodo
    empresas = queries.empresas_por_estado(db, hasta)
    activas, pendientes = empresas.get("activa", 0), empresas.get("pendiente", 0)
    clientes = queries.clientes_registrados(db, hasta)
    filas = queries.por_empresa(db, alcance, condiciones, f.estado)  # de más facturas a menos
    volumen = filas[:TOP_EMPRESAS]
    # El ranking, por lo facturado (recibidas); a igual monto, el orden por volumen
    ranking = sorted(filas, key=lambda e: -e[7])[:TOP_EMPRESAS]

    kpis = [
        kpi("empresas_activas", "Empresas activas", activas),
        kpi("empresas_pendientes", "Solicitudes pendientes", pendientes, alerta=pendientes > 0),
        kpi("clientes_globales", "Clientes registrados", clientes),
        kpi("tasa_entrega_global", "Tasa de entrega", porcentaje(completadas, total), formato="porcentaje"),
    ]
    desglose = DesgloseOut(
        titulo="Top Empresas por Volumen", columnas=["Empresa", "Bodegas", "Facturas", "Rechazadas", "Efectividad"],
        filas=[{"nombre": nombre, "bodegas": bodegas, "facturas": n, "rechazadas": int(r), "efectividad": efectividad(int(c), n)}
               for _, nombre, bodegas, n, c, r, _, _ in volumen])
    dashboard = {
        "gobernanza": GobernanzaOut(empresas_activas=activas, empresas_pendientes=pendientes, clientes_globales=clientes,
                                    volumen_facturas=total),
        "salud_ciclo": SaludCicloOut(completadas_pct=pct(completadas, total), en_transito_pct=pct(en_transito, total),
                                     rechazadas_pct=pct(rechazadas, total)),
        "ranking_empresas": [EmpresaRankingOut(id=i, razon_social=nombre, bodegas=bodegas, facturas=n, completadas=int(recibidas),
                                               total_facturado=numero(facturado), efectividad=pct(int(c), n))
                             for i, nombre, bodegas, n, c, _, recibidas, facturado in ranking],
    }
    return kpis, desglose, FiltrosDisponiblesOut(empresas=_opciones(queries.opciones_empresas(db))), dashboard


def _ranking_bodegueros(db: Session, alcance: Alcance, condiciones: list, f: Filtros) -> list[BodegueroRankingOut]:
    """Los bodegueros de la empresa, del que más facturó (recibidas) al que menos; a igual monto, el que más completó y
    después el más efectivo."""
    filas = queries.por_bodeguero(db, alcance, condiciones, f.bodeguero_id)
    a_cargo = queries.bodegas_a_cargo(db, [i for i, *_ in filas])
    ranking = [BodegueroRankingOut(id=i, nombre=nombre, bodega=", ".join(a_cargo[i]) if i in a_cargo else None,
                                   completadas=int(c), total_facturado=numero(facturado), efectividad=pct(int(c), int(n)))
               for i, nombre, n, c, facturado in filas]
    ranking.sort(key=lambda b: (-b.total_facturado, -b.completadas, -b.efectividad, b.nombre, b.id))
    return ranking[:TOP_BODEGUEROS]


def _por_tipo(db: Session, condiciones: list) -> list[TipoParticipacionOut]:
    """Productos más facturados (facturas recibidas) por monto: los primeros TOP_TIPOS y el resto sumado en "Otros"."""
    filas = queries.productos_facturados(db, condiciones)
    total = sum(m for _, _, m in filas)
    principales, resto = filas[:TOP_TIPOS], filas[TOP_TIPOS:]
    if resto:
        principales = [*principales, (OTROS, sum(c for _, c, _ in resto), sum(m for _, _, m in resto))]
    return [TipoParticipacionOut(nombre=nombre, cantidad=numero(c), monto=numero(m), porcentaje=pct(m, total))
            for nombre, c, m in principales]


def _panel_empresa(db: Session, alcance: Alcance, condiciones: list, f: Filtros, hasta: date | None) -> Panel:
    estados, total, completadas, rechazadas = _conteo(db, condiciones)
    pendientes = sum(estados.get(e, 0) for e in queries.PENDIENTES)
    tasa_rechazo = porcentaje(rechazadas, total)
    bodegas = queries.por_bodega(db, alcance, condiciones, f.bodega_id)
    motivos, total_rechazadas = queries.motivos_rechazo(db, condiciones)

    kpis = [
        kpi("total_facturas", "Facturas del periodo", total),
        kpi("pendientes_cierre", "Pendientes de firma", pendientes, alerta=pendientes > 0),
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
                                   pendientes=int(abiertas), efectividad=pct(int(c), n))
                       for i, nombre, bodeguero, n, c, r, abiertas in bodegas],
        "motivos_rechazo": [MotivoRechazoOut(motivo=m, cantidad=c, porcentaje=pct(c, total_rechazadas)) for m, c in motivos],
        "ranking_bodegueros": _ranking_bodegueros(db, alcance, condiciones, f),
        "por_tipo": _por_tipo(db, condiciones),
    }
    return kpis, desglose, opciones, dashboard


def _panel_bodeguero(db: Session, alcance: Alcance, condiciones: list, f: Filtros, hasta: date | None) -> Panel:
    estados, total, completadas, rechazadas = _conteo(db, condiciones)
    por_despachar, esperando_firma = estados.get("emitida", 0), estados.get("entregada", 0)
    kpis = [
        kpi("por_despachar", "Por despachar", por_despachar),
        kpi("sin_firma", "Esperando firma", esperando_firma),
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
        "cola_operativa": ColaOperativaOut(por_despachar=por_despachar, esperando_firma=esperando_firma, rechazadas=rechazadas),
        "incidencias_recientes": [IncidenciaOut(factura_id=i, numero_factura=n, cliente=cliente, motivo_rechazo=motivo,
                                                fecha=fecha.date())
                                  for i, n, cliente, motivo, fecha in queries.ultimas_rechazadas(db, condiciones)],
        "por_tipo": _por_tipo(db, condiciones),
    }
    return kpis, desglose, opciones, dashboard


def _panel_cliente(db: Session, alcance: Alcance, condiciones: list, f: Filtros, hasta: date | None) -> Panel:
    estados, _, completadas, rechazadas = _conteo(db, condiciones)
    # El cliente no ve los borradores (emitida), así que son las entregadas
    pendientes = sum(estados.get(e, 0) for e in queries.PENDIENTES)
    proveedoras = queries.por_proveedora(db, condiciones)
    kpis = [
        kpi("pendientes_accion", "Por firmar", pendientes),
        kpi("recibidas_total", "Aceptadas", completadas),
        kpi("rechazadas_total", "Rechazadas", rechazadas),
        kpi("empresas_proveedoras", "Empresas proveedoras", queries.empresas_proveedoras(db, condiciones)),
    ]
    desglose = DesgloseOut(
        titulo="Resumen por Empresa Proveedora", columnas=["Empresa", "Total Facturas", "Aceptadas", "Rechazadas"],
        filas=[{"nombre": nombre, "total_facturas": n, "aceptadas": int(a), "rechazadas": int(r)}
               for _, nombre, _, _, n, a, r in proveedoras])
    dashboard = {
        "accion_requerida": AccionRequeridaOut(pendientes_recibir_o_firmar=pendientes),
        "resumen_personal": ResumenPersonalOut(aceptadas=completadas, rechazadas=rechazadas),
        "proveedores": [ProveedorOut(id=i, razon_social=nombre, nit=f"{nit}-{dv}" if nit and dv else nit, total_pedidos=n,
                                     aceptadas=int(a), completadas=int(a), rechazadas=int(r),
                                     conformidad=pct(int(a), int(a) + int(r)))  # completadas / (completadas + rechazadas)
                        for i, nombre, nit, dv, n, a, r in proveedoras],
        "ultimos_movimientos": [MovimientoOut(factura_id=i, numero_factura=n, empresa=empresa, estado=estado, fecha=fecha.date())
                                for i, n, empresa, estado, fecha in queries.ultimos_movimientos(db, condiciones)],
    }
    return kpis, desglose, FiltrosDisponiblesOut(empresas=_opciones(queries.opciones_proveedoras(db, alcance))), dashboard


PANELES = {"admin": _panel_admin, "empresa": _panel_empresa, "bodeguero": _panel_bodeguero, "cliente": _panel_cliente}
