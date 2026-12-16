# Endpoints de Facturas (la orden ES la factura): borrador editable + acciones que la hacen avanzar de estado.
# Las consultas a la BD están en queries.py; cálculos, reglas y validaciones en helpers.py; el PDF en pdf.py.
from fastapi import APIRouter, Body, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.core.alcance import Alcance, filtro_empresa
from app.core.deps import get_current_user, no_admin, require_permiso
from app.core.docs import ERROR_401
from app.modulos.facturas.schemas import BodegasDestinoOut, FacturaCreate, FacturaOut, FacturaPaginado, FacturaUpdate, FirmaIn, RechazoIn
from app.modulos.usuarios.models import Usuario
from app.modulos.facturas import services
from app.modulos.facturas.errors import (DOC_404, DOC_422_ID, DOC_400_ESTADO, DOC_403_CREAR, DOC_403_EDITAR,
                                         DOC_403_LISTAR_DESTINOS, DOC_403_RESPONDER, DOC_422_LISTAR_FACTURAS,
                                         DOC_400_BODEGA, DOC_400_CREAR, DOC_422_CREAR, DOC_400_ACTUALIZAR,
                                         DOC_422_ACTUALIZAR, DOC_422_COMPLETAR, DOC_422_RECHAZAR)

# Permiso que exige cada acción (los permisos se leen de la BD en cada petición; el rol admin siempre pasa)
puede_ver = require_permiso("facturas_view")
puede_crear = require_permiso("facturas_create")
puede_pdf = require_permiso("facturas_pdf")
puede_editar = require_permiso("facturas_edit")
puede_responder = require_permiso("facturas_rechazar")  # completar o rechazar
puede_eliminar = require_permiso("facturas_delete")

# El admin solo consulta facturas y descarga el PDF: lo demás le responde 403 aunque tenga el permiso
solo_operacion = [Depends(no_admin)]

# Todos los endpoints exigen sesión; cada uno exige además su permiso (ver arriba)
router = APIRouter(
    prefix="/facturas",
    tags=["Facturas"],
    dependencies=[Depends(get_current_user)],
)


# ===== CONSULTAS (GET) =====

@router.get(
    "",
    response_model=FacturaPaginado,
    summary="Listar facturas",
    description="""
Devuelve las facturas en páginas, de la más reciente a la más antigua, con búsqueda y filtros por estado y por tipo.

**Permiso requerido:** `facturas_view`. El rol `admin` siempre tiene acceso. Requiere `Authorization: Bearer <token>`.

**Alcance (se deduce del token):** `admin` ve todas (en el listado puede filtrar con `empresa_id`); `empresa`, las de su empresa;
el bodeguero, las que creó, **las que salen de las bodegas que tiene a cargo y los traslados hacia ellas**. Si no la puede ver: **404**.

**Parámetros (todos opcionales):**
- `q`: busca en el **número** de la factura, el **nombre** o el **documento del cliente**, o la **razón social de la empresa** (contiene). No importan
  mayúsculas, tildes ni signos de puntuación: `fe0001` encuentra `FE-0001`, `andina sas` encuentra `Distribuidora Andina S.A.S.`.
- `estado`: `pendiente`, `completada` o `rechazada`.
- `tipo_factura`: `venta` o `traslado`.
- `page`: número de página, empieza en 1.
- `limit`: elementos por página, por defecto 10 y máximo 100.

**Devuelve:** `{"data": [...], "total": n, "page": p, "limit": l}`. Cada fila trae `id`, `numero`, `empresa_id`, `empresa_nombre`, `tipo_factura`,
`estado`, `fecha_emision`, `cliente_nombre`, `cliente_documento`, `bodega_id`, `bodega_nombre`, `bodega_destino_id`, `bodega_destino_nombre`,
`creado_por_id`, `creado_por_nombre` y `total`. En los traslados los datos del cliente son `null`; en las ventas, los de destino.
""",
    response_description="Página de facturas con el total que cumple los filtros",
    responses={
        401: ERROR_401,
        422: DOC_422_LISTAR_FACTURAS,
    },
)
def listar_facturas(
    q: str | None = Query(None, description="Texto a buscar en el número, el cliente o la empresa (sin importar mayúsculas, tildes ni signos)."),
    estado: str | None = Query(None, description="Filtra por estado: pendiente, completada o rechazada."),
    tipo_factura: str | None = Query(None, description="Filtra por tipo: venta o traslado."),
    page: int = Query(1, ge=1, description="Número de página. Empieza en 1."),
    limit: int = Query(10, ge=1, le=100, description="Elementos por página. Por defecto 10, máximo 100."),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_ver),
    alcance: Alcance = Depends(filtro_empresa),
):
    """Lista las facturas que el usuario puede ver."""
    return services.listar_facturas(q, estado, tipo_factura, page, limit, db, alcance)


# Va ANTES de "/{factura_id}": si no, FastAPI intentaría leer "bodegas-destino" como un id y respondería 422
@router.get(
    "/bodegas-destino",
    response_model=BodegasDestinoOut,
    summary="Bodegas de destino para un traslado",
    description="""
Lista las bodegas **activas** de la empresa a las que se puede hacer un traslado. Sirve para el selector de `bodega_destino_id`:
el bodeguero no ve las bodegas de sus compañeros en `GET /bodegas`.

**Permiso requerido:** `facturas_create`. Requiere `Authorization: Bearer <token>`.

**Parámetros (opcional):**
- `bodega_id`: la bodega de origen. Se quita de la lista y solo vienen las de su misma empresa. Debe ser una bodega desde la que
  el usuario puede facturar (400 si no).

**Devuelve:** `{"data": [...]}`, ordenadas por nombre y sin paginar. Si `bodeguero_id` es `null`, la bodega no tiene bodeguero y solo
la empresa podrá completar o rechazar el traslado.
""",
    response_description="Bodegas a las que se puede trasladar",
    responses={400: DOC_400_BODEGA, 401: ERROR_401, 403: DOC_403_LISTAR_DESTINOS},
)
def listar_bodegas_destino(
    bodega_id: int | None = Query(None, description="Bodega de origen del traslado."),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_crear),
):
    """Bodegas activas de la empresa, para elegir el destino de un traslado."""
    return services.listar_bodegas_destino(bodega_id, db, usuario)


@router.get(
    "/{factura_id}",
    response_model=FacturaOut,
    summary="Obtener una factura",
    description="""
Devuelve la factura completa: emisor, cliente, bodega (y la de destino, en los traslados), detalle, totales, pie de página,
validación electrónica (simulada), datos del software y trazabilidad.

**Permiso requerido:** `facturas_view`. El rol `admin` siempre tiene acceso. Requiere `Authorization: Bearer <token>`.

**Alcance (se deduce del token):** `admin` ve todas (en el listado puede filtrar con `empresa_id`); `empresa`, las de su empresa;
el bodeguero, las que creó, **las que salen de las bodegas que tiene a cargo y los traslados hacia ellas**. Si no la puede ver: **404**.

**Devuelve:** la factura, o 404.
""",
    response_description="La factura completa",
    responses={401: ERROR_401, 404: DOC_404, 422: DOC_422_ID},
)
def obtener_factura(
    factura_id: int = Path(description="Id de la factura.", examples=[1]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_ver),
):
    """Devuelve una factura por su id (si el usuario puede verla)."""
    return services.obtener_factura(factura_id, db, usuario)


@router.get(
    "/{factura_id}/pdf",
    summary="Descargar la factura en PDF",
    description="""
Genera el PDF de la factura o del traslado.

**Permiso requerido:** `facturas_pdf`. El rol `admin` siempre tiene acceso. Requiere `Authorization: Bearer <token>`.

**Alcance (se deduce del token):** `admin` ve todas (en el listado puede filtrar con `empresa_id`); `empresa`, las de su empresa;
el bodeguero, las que creó, **las que salen de las bodegas que tiene a cargo y los traslados hacia ellas**. Si no la puede ver: **404**.

**Devuelve:** `Content-Type: application/pdf` y `Content-Disposition: attachment; filename="FE-0001.pdf"`.
Como necesita el header `Authorization`, el frontend debe descargarlo como **blob**.
""",
    response_class=Response,
    responses={
        200: {"content": {"application/pdf": {}}, "description": "Archivo PDF de la factura"},
        401: ERROR_401, 404: DOC_404, 422: DOC_422_ID,
    },
)
def descargar_pdf(
    factura_id: int = Path(description="Id de la factura.", examples=[1]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_pdf),
):
    """Devuelve el PDF de la factura como archivo adjunto."""
    numero, contenido = services.descargar_pdf(factura_id, db, usuario)
    return Response(
        content=contenido,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{numero}.pdf"'},
    )


# ===== CREAR (POST) =====

@router.post(
    "",
    dependencies=solo_operacion,
    response_model=FacturaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una venta o un traslado",
    description="""
Crea una **venta** a un cliente ocasional o un **traslado** entre dos bodegas. No hay que "entregarla" después:
- La **venta** queda de una vez **`completada`**. Ya no se puede editar, eliminar ni rechazar: conviene pedir confirmación antes.
- El **traslado** queda **`pendiente`** hasta que la bodega de destino lo complete o lo rechace.

**Permiso requerido:** `facturas_create`. El `admin` **no puede** crear facturas (403). Requiere `Authorization: Bearer <token>`.

**Cuerpo:**
- `tipo_factura`: `venta` (por defecto) o `traslado`. No se puede cambiar después.
- `bodega_id` (**obligatorio**): bodega activa desde donde se despacha. Si factura un bodeguero, debe ser **una de sus bodegas**.
- `fecha_vencimiento`: **obligatoria solo con `credito`**. Con `contado` puede ir `null` u omitirse.
- `observaciones`: opcional.
- `detalle` (**obligatorio**, al menos 1 línea).

**Solo en las ventas** (en los traslados se ignoran):
- `cliente_nombre` y `cliente_documento` (**obligatorios**), `cliente_telefono` y `cliente_correo` (opcionales): los datos del cliente
  ocasional. No hay que registrarlo: se guardan en la factura.
- `forma_pago` (**obligatorio**): `contado` o `credito` (se acepta `crédito`).
- `medio_pago` (**obligatorio**): `efectivo`, `transferencia` o `tarjeta`.

**Solo en los traslados** (en las ventas se ignora):
- `bodega_destino_id` (**obligatorio**): bodega activa de la **misma empresa** y **distinta** a `bodega_id`. Ver `GET /facturas/bodegas-destino`.

**Cada línea del detalle** lleva un producto: `tipo_id` (del catálogo) **o** `producto_nombre` (producto libre, sin crearlo antes).
- Con `producto_nombre` se puede enviar `guardar_en_catalogo: true`: además crea el tipo en la bodega `bodega_id` (requiere el
  permiso `tipos_create`). Si ya hay uno con ese nombre, usa ese.
- **Obligatorios:** `unidad_medida`, `cantidad` (> 0), `precio_unitario` (≥ 0, sin IVA), `descuento_porcentaje` (0 a 100; envía 0 si no
  hay) e `iva_porcentaje` (0, 5 o 19).
- `descripcion`: opcional; si no se envía, es el nombre del producto.

**Errores 422:** además de `detail` (un solo texto), traen `errores` con un mensaje por campo y la ruta completa,
por ejemplo `{"cliente_nombre": "es obligatorio", "detalle[0].cantidad": "es obligatorio"}`.

**Solo números:** `bodega_id`, `bodega_destino_id`, `tipo_id`, `cantidad`, `precio_unitario`, `descuento_porcentaje` e
`iva_porcentaje` se envían como número (`10`), no como texto (`"10"`): un texto da 422 `"debe ser un número"`.

**Lo calcula el servidor (no se envía):** número (`FE-0001`, `FE-0002`..., consecutivo **por empresa**, el mismo para ventas y
traslados), subtotales, descuentos, IVA y totales de cada línea y de la factura, CUFE simulado, y la copia de los datos del emisor.

**Devuelve:** 201 con la factura completa.
""",
    response_description="La factura creada, con número, totales y CUFE",
    responses={
        400: DOC_400_CREAR,
        401: ERROR_401,
        403: DOC_403_CREAR,
        422: DOC_422_CREAR,
    },
)
def crear_factura(
    datos: FacturaCreate,
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_crear),
):
    """Crea la venta (completada) o el traslado (pendiente), con su número, sus líneas, sus totales y su CUFE."""
    return services.crear_factura(datos, db, usuario)


# ===== EDITAR (PUT) =====

@router.put(
    "/{factura_id}",
    dependencies=solo_operacion,
    response_model=FacturaOut,
    summary="Editar una factura (solo pendiente)",
    description="""
Edita una factura que todavía está en **`pendiente`**. **Solo cambia los campos que se envían.**

**Permiso requerido:** `facturas_edit`. El `admin` **no puede** editar facturas (403). El bodeguero que recibe un traslado tampoco
puede editarlo: solo quien lo creó o la empresa (403). Requiere `Authorization: Bearer <token>`.

**Alcance (se deduce del token):** `admin` ve todas (en el listado puede filtrar con `empresa_id`); `empresa`, las de su empresa;
el bodeguero, las que creó, **las que salen de las bodegas que tiene a cargo y los traslados hacia ellas**. Si no la puede ver: **404**.

**Reglas:**
- En cualquier otro estado responde 400.
- Si se envía `detalle`, **reemplaza todas** las líneas.
- `tipo_factura` no se puede cambiar. En una venta se ignora `bodega_destino_id`; en un traslado, los datos del cliente y del pago.
- `cliente_telefono` y `cliente_correo` se borran enviando `""` o `null`.
- Las líneas funcionan como al crear: `tipo_id` o `producto_nombre`.
- Se recalculan los totales y el CUFE.
- El `numero` no cambia.
- Para borrar `observaciones` se envía `""`. `medio_pago` es obligatorio en la factura: se puede cambiar, no borrar.
- Con `forma_pago: credito` debe haber `fecha_vencimiento` (enviada ahora o ya guardada).

**Devuelve:** la factura actualizada.
""",
    response_description="La factura con los cambios aplicados",
    responses={
        400: DOC_400_ACTUALIZAR,
        401: ERROR_401,
        403: DOC_403_EDITAR,
        404: DOC_404,
        422: DOC_422_ACTUALIZAR,
    },
)
def actualizar_factura(
    datos: FacturaUpdate,
    factura_id: int = Path(description="Id de la factura a editar.", examples=[1]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_editar),
):
    """Edita una factura pendiente y recalcula totales y CUFE."""
    return services.actualizar_factura(datos, factura_id, db, usuario)


# ===== ACCIONES (cambian el estado) =====

@router.post(
    "/{factura_id}/completar",
    dependencies=solo_operacion,
    response_model=FacturaOut,
    summary="Completar la factura",
    description="""
Pasa la factura de **`pendiente`** a **`completada`** (estado final) y guarda `fecha_respuesta` y la firma de quien recibe.

Solo hace falta en los traslados: las ventas nacen completadas.

- **Venta** (solo las que quedaron pendientes de antes): la completa quien la creó (o la empresa).
- **Traslado:** lo completa el **bodeguero de la bodega de destino** (o la empresa) cuando los recibe. El bodeguero que lo envió
  recibe 403.

**Cuerpo (opcional):** `{"firma": "data:image/png;base64,..."}`: imagen PNG de la firma de quien recibe, máximo 500 KB. Se puede
omitir el cuerpo. Queda en `trazabilidad.firma` de `GET /facturas/{id}` para todos los que pueden ver la factura (también quien
creó el traslado).

**Permiso requerido:** `facturas_rechazar` (el mismo de rechazar). El `admin` **no puede** (403). Requiere `Authorization: Bearer <token>`.

**Alcance (se deduce del token):** `admin` ve todas (en el listado puede filtrar con `empresa_id`); `empresa`, las de su empresa;
el bodeguero, las que creó, **las que salen de las bodegas que tiene a cargo y los traslados hacia ellas**. Si no la puede ver: **404**.
""",
    response_description="La factura en estado completada",
    responses={400: DOC_400_ESTADO, 401: ERROR_401, 403: DOC_403_RESPONDER, 404: DOC_404, 422: DOC_422_COMPLETAR},
)
def completar_factura(
    datos: FirmaIn | None = Body(None),
    factura_id: int = Path(description="Id de la factura.", examples=[1]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_responder),
):
    return services.completar_factura(datos, factura_id, db, usuario)


@router.post(
    "/{factura_id}/rechazar",
    dependencies=solo_operacion,
    response_model=FacturaOut,
    summary="Rechazar la factura",
    description="""
Pasa la factura de **`pendiente`** a **`rechazada`** (estado final) y guarda el motivo y `fecha_respuesta`. Para corregirla se
crea una factura nueva.

- **Venta** (solo las que quedaron pendientes de antes): la rechaza quien la creó (o la empresa).
- **Traslado:** lo rechaza el **bodeguero de la bodega de destino** (o la empresa). El bodeguero que lo envió recibe 403; si se
  equivocó, lo puede editar o eliminar.

**Permiso requerido:** `facturas_rechazar`. El `admin` **no puede** (403). Requiere `Authorization: Bearer <token>`.

**Alcance (se deduce del token):** `admin` ve todas (en el listado puede filtrar con `empresa_id`); `empresa`, las de su empresa;
el bodeguero, las que creó, **las que salen de las bodegas que tiene a cargo y los traslados hacia ellas**. Si no la puede ver: **404**.

**Cuerpo:** `{"motivo_rechazo": "texto"}`, **obligatorio**, de 10 a 255 caracteres (sin contar los espacios del inicio y del final).
""",
    response_description="La factura rechazada",
    responses={
        400: DOC_400_ESTADO, 401: ERROR_401, 403: DOC_403_RESPONDER, 404: DOC_404,
        422: DOC_422_RECHAZAR,
    },
)
def rechazar_factura(
    datos: RechazoIn,
    factura_id: int = Path(description="Id de la factura.", examples=[1]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_responder),
):
    return services.rechazar_factura(datos, factura_id, db, usuario)


# ===== ELIMINAR (DELETE) =====

@router.delete(
    "/{factura_id}",
    dependencies=solo_operacion,
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar una factura (solo pendiente)",
    description="""
Elimina una factura que todavía está en **`pendiente`**, junto con sus líneas. En cualquier otro estado responde 400.

**Permiso requerido:** `facturas_delete`. El `admin` **no puede** eliminar facturas (403), ni el bodeguero que recibe un traslado:
solo quien la creó o la empresa. Requiere `Authorization: Bearer <token>`.

**Alcance (se deduce del token):** `admin` ve todas (en el listado puede filtrar con `empresa_id`); `empresa`, las de su empresa;
el bodeguero, las que creó, **las que salen de las bodegas que tiene a cargo y los traslados hacia ellas**. Si no la puede ver: **404**.

**Devuelve:** 204 **sin cuerpo**.
""",
    response_description="Factura eliminada. La respuesta no tiene cuerpo",
    responses={400: DOC_400_ESTADO, 401: ERROR_401, 403: DOC_403_EDITAR, 404: DOC_404, 422: DOC_422_ID},
)
def eliminar_factura(
    factura_id: int = Path(description="Id de la factura a eliminar.", examples=[1]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_eliminar),
):
    services.eliminar_factura(factura_id, db, usuario)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
