# Endpoints de Empresas: solo el rol admin (cualquier otro recibe 403, aunque tenga permisos asignados). La excepción es
# ver y editar una empresa por id: el rol empresa también puede, pero solo la suya (otra responde 404).
# Aquí solo están las rutas y su documentación. La lógica está en services.py, las validaciones
# en helpers.py, las consultas en queries.py y los errores (mensajes y ejemplos /docs) en errors.py.
from fastapi import APIRouter, Depends, Path, Query, Response, status
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.core.deps import require_permiso, require_roles
from app.core.docs import ERROR_401
from app.modulos.empresas import services
from app.modulos.empresas.errors import (DOC_400_ACTUALIZAR, DOC_400_CONTRASENA, DOC_422_CONTRASENA, DOC_400_CREAR, DOC_400_ELIMINAR, DOC_400_ESTADO, DOC_403, DOC_403_PROPIA,
                                         DOC_404, DOC_404_PROPIA,
                                         DOC_422_ACTUALIZAR, DOC_422_CREAR, DOC_422_ESTADO, DOC_422_ID, DOC_422_LISTAR)
from app.modulos.empresas.schemas import (EmpresaContrasenaUpdate, EmpresaCreate, EmpresaEstadoUpdate, EmpresaOut, EmpresaPaginado,
                                          EmpresaUpdate, MensajeOut)
from app.modulos.usuarios.models import Usuario

solo_admin = require_roles("admin")
admin_o_empresa = require_roles("admin", "empresa")  # el rol empresa, solo sobre la suya (lo revisa el servicio)
# Lo que exige "Mi empresa" a la cuenta con rol empresa (el admin siempre pasa)
puede_ver_mi_empresa = require_permiso("mi_empresa_view")
puede_editar_mi_empresa = require_permiso("mi_empresa_edit")

router = APIRouter(
    prefix="/empresas",
    tags=["Empresas"],
    dependencies=[Depends(admin_o_empresa)],  # cada endpoint exige además solo_admin, salvo ver y editar por id
)


# ===== CONSULTAS (GET) =====

@router.get(
    "",
    dependencies=[Depends(solo_admin)],
    response_model=EmpresaPaginado,
    summary="Listar empresas",
    description="""
Devuelve las empresas en páginas, de la más reciente a la más antigua, con búsqueda y filtro por estado.

**Quién puede usarlo:** solo el rol `admin`. Requiere `Authorization: Bearer <token>`.

**Parámetros (todos opcionales):**
- `q`: busca en la razón social, el NIT o el correo (contiene, sin distinguir mayúsculas).
- `estado`: `pendiente`, `activa`, `rechazada` o `suspendida`. Si no se envía, devuelve todas.
- `page`: número de página, empieza en 1.
- `limit`: elementos por página, por defecto 10 y máximo 100.

**Devuelve:** `{"data": [...], "total": n, "page": p, "limit": l}`. Cada empresa trae sus totales de bodegueros, bodegas y facturas.
""",
    response_description="Página de empresas con el total que cumple los filtros",
    responses={401: ERROR_401, 403: DOC_403, 422: DOC_422_LISTAR},
)
def listar_empresas(
    q: str | None = Query(None, description="Texto a buscar en la razón social, el NIT o el correo."),
    estado: str | None = Query(None, description="Filtra por estado: pendiente, activa, rechazada o suspendida."),
    page: int = Query(1, ge=1, description="Número de página. Empieza en 1."),
    limit: int = Query(10, ge=1, le=100, description="Elementos por página. Por defecto 10, máximo 100."),
    db: Session = Depends(get_db),
):
    """Lista las empresas con búsqueda, filtro por estado y paginación."""
    return services.listar(db, q=q, estado=estado, page=page, limit=limit)


@router.get(
    "/{empresa_id}",
    response_model=EmpresaOut,
    summary="Obtener una empresa",
    description="""
Devuelve una empresa por su id, con sus totales de bodegueros, bodegas y facturas (los mismos campos del listado).

**Quién puede usarlo:** el rol `admin`, cualquier empresa; el rol `empresa`, **solo la suya** (la de su token) y con el
permiso `mi_empresa_view`. Los demás roles reciben 403. Requiere `Authorization: Bearer <token>`.

**Devuelve:** la empresa. 404 si no existe o si el rol `empresa` pide una que no es la suya (no se revela que existe).
""",
    response_description="La empresa encontrada",
    responses={401: ERROR_401, 403: DOC_403_PROPIA, 404: DOC_404_PROPIA, 422: DOC_422_ID},
)
def obtener_empresa(
    empresa_id: int = Path(description="Id de la empresa.", examples=[1]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_ver_mi_empresa),
):
    """Devuelve una empresa por su id (el rol empresa, solo la suya)."""
    return services.obtener(db, empresa_id, usuario)


# ===== CREAR (POST) =====

@router.post(
    "",
    response_model=EmpresaOut,
    status_code=status.HTTP_201_CREATED,
    summary="Crear una empresa con su usuario",
    description="""
Crea una empresa **ya activa** y su usuario con rol `empresa`, que puede iniciar sesión de inmediato.

**Quién puede usarlo:** solo el rol `admin`. Requiere `Authorization: Bearer <token>`.

**Cuerpo:** los mismos datos y reglas de `POST /register` con `tipo: "empresa"`, **todos obligatorios**: `razon_social`, `nit`,
`telefono`, `direccion`, `representante`, `correo` y `contrasena`.

**Reglas:**
- Todo va en una transacción: o se crean la empresa y su usuario, o no queda nada.
- El usuario entra con el `correo` y la `contrasena` enviados, y su nombre es el del `representante`.
- El `correo` es único entre todos los usuarios y el `nit` entre las empresas, sin contar el dígito de verificación (400).
- El estado, el rol y los permisos los pone el servidor: si llegan en el cuerpo, se ignoran.

**Devuelve:** 201 con la empresa. La contraseña nunca se devuelve.
""",
    response_description="La empresa creada",
    responses={400: DOC_400_CREAR, 401: ERROR_401, 403: DOC_403, 422: DOC_422_CREAR},
)
def crear_empresa(
    datos: EmpresaCreate,
    db: Session = Depends(get_db),
    admin: Usuario = Depends(solo_admin),
):
    """Crea una empresa activa con su usuario."""
    return services.crear(db, datos, admin)


# ===== EDITAR (PUT) =====

@router.put(
    "/{empresa_id}",
    response_model=EmpresaOut,
    summary="Editar una empresa",
    description="""
Edita los datos de una empresa.

**Quién puede usarlo:** el rol `admin`, cualquier empresa; el rol `empresa`, **solo la suya** (vista "Mi empresa") y con el
permiso `mi_empresa_edit`. Los demás roles reciben 403. Requiere `Authorization: Bearer <token>`.

**Cuerpo (los 5 obligatorios):** `razon_social` (1 a 100), `representante` (1 a 100), `correo` (formato válido, hasta 100),
`telefono` (solo números, 7 a 15) y `direccion` (1 a 200). Un campo que falta o llega vacío da 422 con el error de ese campo.

**Reglas:**
- `nit`, `estado` y `motivo_rechazo` los controla el servidor: si llegan en el cuerpo (aunque sea en `null`), **422**
  `nit: no se puede cambiar desde este formulario`. El estado se cambia con `PATCH /empresas/{id}/estado`.
- El `correo` no puede tenerlo otra empresa (400 `Ya existe una empresa con ese correo`) ni un usuario de otra empresa
  (400 `Ya existe un usuario con ese correo`).
- El `correo` es el de contacto: **no** cambia el correo con el que entra su usuario. Tampoco cambia su nombre.
- El rol `empresa` con otra empresa recibe 404. Si su empresa no está activa, su token ya da 403 antes de llegar aquí.
- **No cambia la contraseña:** eso se hace con `PATCH /empresas/{id}/contrasena`.

**Devuelve:** 200 con la empresa completa (los mismos campos del listado y de `GET /empresas/{id}`).
""",
    response_description="La empresa con los cambios aplicados",
    responses={400: DOC_400_ACTUALIZAR, 401: ERROR_401, 403: DOC_403_PROPIA, 404: DOC_404_PROPIA, 422: DOC_422_ACTUALIZAR},
)
def actualizar_empresa(
    datos: EmpresaUpdate,
    empresa_id: int = Path(description="Id de la empresa a editar.", examples=[1]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_editar_mi_empresa),
):
    """Edita razón social, representante, correo, teléfono y dirección (el rol empresa, solo en la suya)."""
    return services.actualizar(db, empresa_id, datos, usuario)


# ===== CAMBIAR CONTRASEÑA (PATCH) =====

@router.patch(
    "/{empresa_id}/contrasena",
    response_model=MensajeOut,
    summary="Cambiar la contraseña de la cuenta de una empresa",
    description="""
Cambia la contraseña con la que entra la cuenta de una empresa (el usuario con rol `empresa`).

**Quién puede usarlo:**
- El rol `empresa`, **solo la suya** (vista "Mi empresa") y con el permiso `mi_empresa_edit`. Otra empresa responde 404.
  Debe enviar su contraseña actual.
- El `admin`, la de **cualquier** empresa (404 si no existe), sin enviar la actual.
- Los demás roles reciben 403. Requiere `Authorization: Bearer <token>`.

**Cuerpo:**
- `contrasena_nueva` (**obligatoria**): de 8 a 72 caracteres.
- `contrasena_actual`: **obligatoria para el rol `empresa`** (422 si falta; 400 `La contraseña actual no es correcta` si no coincide).
  Al admin no se le pide: si la envía, se ignora.

**Reglas:**
- Si cambia el rol `empresa`, se actualiza su propia cuenta. Si cambia el admin, la cuenta con rol `empresa` que se creó con la
  empresa (400 si no tiene ninguna).
- Se guarda cifrada, nunca se devuelve y queda registrado quién la cambió (`actualizado_por`).
- Los tokens ya emitidos siguen sirviendo hasta que vencen. La nueva contraseña aplica en el siguiente inicio de sesión.
- No cambia los datos de la empresa: para eso está `PUT /empresas/{id}`.

**Devuelve:** 200 `{"detail": "Contraseña actualizada correctamente"}`.
""",
    response_description="Mensaje de confirmación",
    responses={400: DOC_400_CONTRASENA, 401: ERROR_401, 403: DOC_403_PROPIA, 404: DOC_404_PROPIA, 422: DOC_422_CONTRASENA},
)
def cambiar_contrasena_empresa(
    datos: EmpresaContrasenaUpdate,
    empresa_id: int = Path(description="Id de la empresa.", examples=[1]),
    db: Session = Depends(get_db),
    usuario: Usuario = Depends(puede_editar_mi_empresa),
):
    """Cambia la contraseña de la cuenta de la empresa (el rol empresa, la suya y con la actual)."""
    return services.cambiar_contrasena(db, empresa_id, datos, usuario)


# ===== CAMBIAR ESTADO (PATCH) =====

@router.patch(
    "/{empresa_id}/estado",
    response_model=EmpresaOut,
    summary="Aprobar, rechazar, suspender o reactivar una empresa",
    description="""
Cambia el estado de una empresa.

**Quién puede usarlo:** solo el rol `admin`. Requiere `Authorization: Bearer <token>`.

**Cuerpo:**
- `estado` (**obligatorio**): `activa`, `rechazada` o `suspendida`.
- `motivo_rechazo`: **obligatorio solo al rechazar**, de 10 a 255 caracteres. Con otro estado se ignora.

**Cambios permitidos** (cualquier otro da 400):
- `pendiente` → `activa` o `rechazada`
- `activa` → `suspendida`
- `suspendida` → `activa`
- `rechazada` → `activa`

**Reglas:**
- Al pasar a `activa` se borra el motivo de rechazo.
- Mientras no esté `activa`, **ninguno de sus usuarios** puede entrar (403), aunque tenga un token vigente.
- Sus bodegas y facturas no se borran.

**Devuelve:** la empresa con su nuevo estado.
""",
    response_description="La empresa con su nuevo estado",
    responses={400: DOC_400_ESTADO, 401: ERROR_401, 403: DOC_403, 404: DOC_404, 422: DOC_422_ESTADO},
)
def cambiar_estado_empresa(
    datos: EmpresaEstadoUpdate,
    empresa_id: int = Path(description="Id de la empresa.", examples=[1]),
    db: Session = Depends(get_db),
    admin: Usuario = Depends(solo_admin),
):
    """Aprueba, rechaza, suspende o reactiva una empresa."""
    return services.cambiar_estado(db, empresa_id, datos, admin)


# ===== ELIMINAR (DELETE) =====

@router.delete(
    "/{empresa_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar una empresa sin facturas",
    description="""
Elimina una empresa de forma **definitiva**, junto con **todos sus usuarios** (el de la empresa, sus bodegueros y los de
otros roles), **sus bodegas** y **sus tipos**. No se puede deshacer.

**Quién puede usarlo:** solo el rol `admin`. Requiere `Authorization: Bearer <token>`.

**Reglas:**
- **Si tiene facturas, no se borra nada** y responde 400: las facturas son también de los clientes y quedan como respaldo.
  Cuentan las de la empresa, las de sus bodegas, las que crearon sus usuarios y las que tienen sus tipos en el detalle.
- También responde 400 si uno de sus usuarios está a cargo de una bodega de **otra** empresa: las ajenas no se borran.
- Los usuarios borrados ya no pueden iniciar sesión y sus tokens dejan de funcionar. Sus correos, documentos y el NIT quedan libres.
- Es todo o nada: si algo falla, no se borra nada.
- Para quitarle el acceso sin borrarla, usa `PATCH /empresas/{id}/estado` con `{"estado": "suspendida"}`.

**Devuelve:** 204 **sin cuerpo**.
""",
    response_description="Empresa eliminada. La respuesta no tiene cuerpo",
    responses={400: DOC_400_ELIMINAR, 401: ERROR_401, 403: DOC_403, 404: DOC_404, 422: DOC_422_ID},
)
def eliminar_empresa(
    empresa_id: int = Path(description="Id de la empresa a eliminar.", examples=[1]),
    db: Session = Depends(get_db),
    admin: Usuario = Depends(solo_admin),
):
    """Elimina una empresa sin facturas, con sus usuarios, bodegas y tipos. Responde 204 sin cuerpo."""
    services.eliminar(db, empresa_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
