# Endpoints de Estadísticas: un solo panel que cambia según quién lo pide.
# Aquí solo están las rutas y su documentación. La lógica está en services.py, las validaciones
# en helpers.py, las consultas en queries.py y los errores (mensajes y ejemplos /docs) en errors.py.
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.core.deps import get_current_user, require_permiso
from app.core.docs import ERROR_401
from app.modulos.estadisticas import services
from app.modulos.estadisticas.errors import DOC_403_RESUMEN, DOC_422_RESUMEN
from app.modulos.estadisticas.helpers import Filtros
from app.modulos.estadisticas.schemas import ResumenOut
from app.modulos.usuarios.models import Usuario

# Permiso que exige el panel (se lee de la BD en cada petición; el rol admin siempre pasa)
puede_ver = require_permiso("estadisticas_view")

router = APIRouter(
    prefix="/estadisticas",
    tags=["Estadísticas"],
    dependencies=[Depends(get_current_user)],
)


@router.get(
    "/resumen",
    response_model=ResumenOut,
    summary="Panel de estadísticas",
    description="""
Devuelve el dashboard de estadísticas del usuario de la sesión. `generado_para` dice cuál pintar: `admin`, `empresa` o
`bodeguero` (los roles personalizados reciben `bodeguero`).

**Permiso requerido:** `estadisticas_view`. El rol `admin` siempre tiene acceso. Requiere `Authorization: Bearer <token>`.

**Parámetros (todos opcionales):**
- `fecha_inicio` y `fecha_fin` (`AAAA-MM-DD`): periodo por **fecha de emisión**, ambos días incluidos, y aplica a **todos** los bloques.
  Sin ninguna (o vacías): **todo el histórico** (`periodo.todo_el_historico: true`). Solo `fecha_inicio`: desde ese día en adelante.
  Solo `fecha_fin`: hasta ese día. En `periodo` vienen las fechas que se cubren (la primera factura y hoy, si no se pidieron).
- `agrupar_por`: cómo se agrupa `serie_temporal`: `dia`, `mes` o `anio`. Sin él, día por día si el periodo es de hasta 62 días y
  mes por mes si es más largo. La respuesta dice en `agrupado_por` cuál se usó. Para una respuesta liviana del histórico:
  `?agrupar_por=mes`. Para los números de un solo mes: `?fecha_inicio=2026-11-01&fecha_fin=2026-11-30`.
- `tipo_factura`: `venta` (por defecto) o `traslado`. Decide de qué facturas son **todos los números del panel**.
- Filtros que acepta cada perfil (los demás **se ignoran**, porque el alcance sale del token):

| Perfil | Filtros | Valores de `estado` |
|---|---|---|
| `admin` | `empresa_id`, `estado` | de la **empresa**: `todas`, `activa`, `pendiente`, `suspendida`, `rechazada` |
| `empresa` | `bodega_id` (**403** si no es suya), `bodeguero_id`, `tipo_id` | — |
| `bodeguero` (y roles personalizados) | `tipo_id`, `estado` | `todas`, `pendientes`, `completadas`, `rechazadas` |

**Qué facturas cuenta (la misma regla de `GET /facturas`):**
- `admin`: todas. `empresa`: las de su empresa. Bodeguero: las que creó, las que salen de sus bodegas y los traslados hacia ellas. Rol
  personalizado: todas las de su alcance.
- Los números del panel son solo de las **ventas** o, con `tipo_factura=traslado`, solo de los **traslados** (nunca se mezclan). El dinero (`total_facturado`, `por_tipo`), solo suma **ventas completadas**: con `traslado` es 0 y `por_tipo` viene vacío.
- `estadisticas_traslados` viene **siempre**: `{total, pendientes, completados, rechazados, serie_temporal, rutas, incidencias}`, con el
  mismo periodo y los mismos filtros. `rutas`: las 10 con más traslados. `incidencias`: los últimos 5 rechazados.
  `resumen_traslados` son solo sus cuatro conteos.
- Con `bodega_id` cuentan los traslados que salen de esa bodega y los que llegan a ella.
- `alertas_detalle` e `incidencias_recientes` son del `tipo_factura` pedido; si no se envía, mezclan ventas y traslados rechazados.
- En `sucursales` y `desglose_principal`, un traslado cuenta en su bodega de **origen**.

**Siempre vienen:** `generado_para`, `periodo`, `filtros_disponibles`, `kpis`, `desglose_principal`, `estados_facturas`, `agrupado_por`,
`serie_temporal`, `alertas_detalle`, `resumen_traslados` y `estadisticas_traslados`.

**Bloques de cada dashboard** (los de los otros perfiles llegan en `null`):

| Perfil | Bloques |
|---|---|
| `admin` | `gobernanza`, `salud_ciclo`, `ranking_empresas` (10 que más facturaron) |
| `empresa` | `sucursales` (todas sus bodegas), `motivos_rechazo` (5 más repetidos), `ranking_bodegueros` (10 que más facturaron), `por_tipo` (5 y `Otros`) |
| `bodeguero` | `meta_turno`, `cola_operativa`, `incidencias_recientes` (últimas 5 rechazadas), `por_tipo` (5 y `Otros`) |

**Reglas de los números:**
- En tránsito = `pendiente`. En las tablas, `emitidas` es el **total** de facturas, en cualquier estado.
- Porcentajes y efectividad: sobre el total que corresponda, con 1 decimal. Sin datos dan `0.0` (nunca se divide por cero).
  En los bloques van como número (`95.6`); en las filas de `desglose_principal`, como texto (`"95.6%"`).
- `total_facturado` (`ranking_empresas`, `ranking_bodegueros`): suma en $ (total con IVA) de las ventas completadas. Los dos
  rankings van de mayor a menor por ese valor.
- `clientes_globales`: clientes distintos (por su documento) de las ventas hasta `fecha_fin`. No depende de los filtros.
- Todo depende del periodo y los filtros, salvo `filtros_disponibles`, la cantidad de `bodegas`, y el `bodeguero` y la `bodega`
  a cargo, que son el estado actual. `empresas_activas` y `empresas_pendientes` cuentan las registradas
  hasta `fecha_fin` (con su estado de hoy) y no dependen de los filtros.
- `motivos_rechazo`: los iguales se agrupan sin importar mayúsculas; `porcentaje` es sobre todas las rechazadas.
- `por_tipo` (productos más facturados): solo ventas completadas, por producto (del catálogo o libre); `cantidad` son unidades, `monto` la suma en $ de esas líneas, de mayor a menor `monto`; `porcentaje` es sobre el monto.
- `alerta` de los `kpis`: `empresas_pendientes` y `pendientes_cierre` si son mayores que 0; `tasa_rechazo` si pasa del 10 %.
- `serie_temporal`: un punto por día, mes o año del periodo (el primer día de cada uno), sin huecos, con `facturas` (todas),
  `pendiente`, `completadas`, `rechazadas` y `total_facturado`.
- `estados_facturas`: `{pendiente, completada, rechazada}`, los totales de esas mismas facturas.
""",
    response_description="Periodo, filtros disponibles, partes comunes y los bloques del dashboard del perfil",
    responses={401: ERROR_401, 403: DOC_403_RESUMEN, 422: DOC_422_RESUMEN},
)
def resumen(
    fecha_inicio: str | None = Query(None, description="Primer día del periodo (AAAA-MM-DD). Sin ella (o vacía), sin límite."),
    fecha_fin: str | None = Query(None, description="Último día del periodo (AAAA-MM-DD). Sin ella (o vacía), sin límite."),
    empresa_id: int | None = Query(None, description="Solo admin: una empresa. A los demás se les ignora."),
    bodega_id: int | None = Query(None, description="Solo empresa: una de sus bodegas (403 si no lo es). A los demás se les ignora."),
    bodeguero_id: int | None = Query(None, description="Solo empresa: las facturas que creó ese usuario. A los demás se les ignora."),
    tipo_id: int | None = Query(None, description="Empresa y bodeguero: facturas con ese tipo de producto. A los demás se les ignora."),
    estado: str | None = Query(None, description="Admin: estado de la empresa. Bodeguero: estado de las facturas. A la empresa se le ignora."),
    tipo_factura: str | None = Query(None, description="De qué facturas es el panel: `venta` (por defecto) o `traslado`."),
    agrupar_por: str | None = Query(None, description="Agrupa `serie_temporal` por `dia`, `mes` o `anio`. Sin él, según el largo del periodo."),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_ver),
):
    """Panel de estadísticas según el rol del usuario."""
    filtros = Filtros(empresa_id=empresa_id, bodega_id=bodega_id, bodeguero_id=bodeguero_id, tipo_id=tipo_id, estado=estado,
                      tipo_factura=tipo_factura)
    return services.resumen(db, usuario, fecha_inicio, fecha_fin, filtros, agrupar_por)
