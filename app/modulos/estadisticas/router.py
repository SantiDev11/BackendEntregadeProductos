# Endpoints de Estadísticas: un solo panel que cambia según quién lo pide.
# Aquí solo están las rutas y su documentación. La lógica está en services.py, las validaciones
# en helpers.py, las consultas en queries.py y los errores (mensajes y ejemplos /docs) en errors.py.
from datetime import date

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
Devuelve el dashboard de estadísticas del usuario de la sesión. `generado_para` dice cuál pintar: `admin`, `empresa`,
`bodeguero` o `cliente` (los roles personalizados reciben `bodeguero`).

**Permiso requerido:** `estadisticas_view`. El rol `admin` siempre tiene acceso. Requiere `Authorization: Bearer <token>`.

**Parámetros (todos opcionales):**
- `fecha_inicio` y `fecha_fin` (`AAAA-MM-DD`): periodo por **fecha de emisión**, ambos días incluidos. Sin ninguna: el **mes actual**.
  Solo `fecha_inicio`: hasta el fin de ese mes. Solo `fecha_fin`: desde el inicio de ese mes. El aplicado viene en `periodo`.
- Filtros que acepta cada perfil (los demás **se ignoran**, porque el alcance sale del token):

| Perfil | Filtros | Valores de `estado` |
|---|---|---|
| `admin` | `empresa_id`, `estado` | de la **empresa**: `todas`, `activa`, `pendiente`, `suspendida`, `rechazada` |
| `empresa` | `bodega_id` (**403** si no es suya), `bodeguero_id`, `tipo_id` | — |
| `bodeguero` (y roles personalizados) | `tipo_id`, `estado` | `todas`, `pendientes`, `completadas`, `rechazadas` |
| `cliente` | `empresa_id`, `estado` | `todas`, `pendientes`, `aceptadas`, `rechazadas` |

**Qué facturas cuenta (la misma regla de `GET /facturas`):**
- `admin`: todas. `empresa`: las de su empresa. Bodeguero: solo las que creó. Rol personalizado: todas las de su alcance.
- `cliente`: las que son para él, nunca las `emitida` (son borradores que no ve).

**Siempre vienen:** `generado_para`, `periodo`, `filtros_disponibles`, `kpis`, `desglose_principal`, `serie_temporal` y `alertas_detalle`.

**Bloques de cada dashboard** (los de los otros perfiles llegan en `null`):

| Perfil | Bloques |
|---|---|
| `admin` | `gobernanza`, `salud_ciclo`, `ranking_empresas` (10 con más facturas) |
| `empresa` | `sucursales` (todas sus bodegas), `motivos_rechazo` (5 más repetidos), `ranking_bodegueros` (10), `por_tipo` (5 y `Otros`) |
| `bodeguero` | `meta_turno`, `cola_operativa`, `incidencias_recientes` (últimas 5 rechazadas) |
| `cliente` | `accion_requerida`, `resumen_personal`, `proveedores`, `ultimos_movimientos` (últimos 5) |

**Reglas de los números:**
- `completadas` (o aceptadas) = `firmada` + `recibida`. En tránsito (o pendientes) = `emitida` + `entregada`.
  En las tablas, `emitidas` es el **total** de facturas.
- Porcentajes y efectividad: sobre el total que corresponda, con 1 decimal. Sin datos dan `0.0` (nunca se divide por cero).
  En los bloques van como número (`95.6`); en las filas de `desglose_principal`, como texto (`"95.6%"`).
- Todo depende del periodo y los filtros, salvo `empresas_activas`, `empresas_pendientes`, `clientes_globales`, la cantidad de
  `bodegas`, el `bodeguero` y la `bodega` a cargo, y `filtros_disponibles`, que son el estado actual.
- `motivos_rechazo`: los iguales se agrupan sin importar mayúsculas; `porcentaje` es sobre todas las rechazadas.
- `por_tipo`: unidades vendidas (sin las facturas rechazadas); `porcentaje` es sobre el total de unidades.
- `ultimos_movimientos`: por la fecha de su último cambio de estado.
- `alerta` de los `kpis`: `empresas_pendientes` y `pendientes_cierre` si son mayores que 0; `tasa_rechazo` si pasa del 10 %.
- `serie_temporal` va día por día si el periodo es de hasta 62 días; si es más largo, mes por mes (con el primer día del mes).
""",
    response_description="Periodo, filtros disponibles, partes comunes y los bloques del dashboard del perfil",
    responses={401: ERROR_401, 403: DOC_403_RESUMEN, 422: DOC_422_RESUMEN},
)
def resumen(
    fecha_inicio: date | None = Query(None, description="Primer día del periodo (AAAA-MM-DD). Por defecto, el inicio del mes."),
    fecha_fin: date | None = Query(None, description="Último día del periodo (AAAA-MM-DD). Por defecto, el fin del mes."),
    empresa_id: int | None = Query(None, description="Admin: una empresa. Cliente: una de las que le han facturado. A los demás se les ignora."),
    bodega_id: int | None = Query(None, description="Solo empresa: una de sus bodegas (403 si no lo es). A los demás se les ignora."),
    bodeguero_id: int | None = Query(None, description="Solo empresa: las facturas que creó ese usuario. A los demás se les ignora."),
    tipo_id: int | None = Query(None, description="Empresa y bodeguero: facturas con ese tipo de producto. A los demás se les ignora."),
    estado: str | None = Query(None, description="Admin: estado de la empresa. Bodeguero y cliente: grupo de estados. A la empresa se le ignora."),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_ver),
):
    """Panel de estadísticas según el rol del usuario."""
    filtros = Filtros(empresa_id=empresa_id, bodega_id=bodega_id, bodeguero_id=bodeguero_id, tipo_id=tipo_id, estado=estado)
    return services.resumen(db, usuario, fecha_inicio, fecha_fin, filtros)
