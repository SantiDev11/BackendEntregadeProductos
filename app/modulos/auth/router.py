# Endpoints de autenticación (login, refresh y usuario de la sesión).
# Aquí solo están las rutas y su documentación. La lógica está en services.py, las validaciones
# en helpers.py, las consultas en queries.py y los errores (mensajes y ejemplos /docs) en errors.py.
from fastapi import APIRouter, Depends
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.config.database import get_db
from app.modulos.usuarios.models import Usuario
from app.modulos.auth.schemas import (LoginRequest, LoginResponse, MensajeOut, PerfilContrasenaUpdate, PerfilUpdate,
                                      RefreshRequest, RefreshResponse, UserOut)
from app.core.deps import get_current_user, require_roles
from app.core.docs import ERROR_401
from app.modulos.auth import services
from app.modulos.auth.errors import (DOC_400_CONTRASENA, DOC_400_PERFIL, DOC_401_LOGIN, DOC_401_REFRESH, DOC_403_EMPRESA,
                                     DOC_422_CONTRASENA, DOC_422_LOGIN, DOC_422_PERFIL, DOC_422_REFRESH)

router = APIRouter(tags=["Auth"])


@router.post(
    "/login",
    response_model=LoginResponse,
    summary="Iniciar sesión",
    description="""
Valida el correo **o el número de documento** y la contraseña, y devuelve un token JWT junto con los datos del usuario.

**Quién puede usarlo:** cualquiera. Es público y no requiere token.

**Cuerpo:**
- `correo` (**obligatorio**, o `identificador`): correo **o número de documento** del usuario. Si tiene `@` se busca por
  correo; si no, por número de documento, sin distinguir mayúsculas. Quien no tiene documento registrado entra con su correo.
- `identificador` (opcional): lo mismo que `correo`, con un nombre más claro. Si llegan los dos, se usa este.
- `contrasena` (**obligatorio**): contraseña del usuario.

**Reglas:**
- Si el correo o el documento no existe **o** la contraseña es incorrecta, responde el **mismo** 401
  (`Correo o contraseña incorrectos`), para no revelar cuál falló.
- Si no llega ni `correo` ni `identificador`: 422 `correo: es obligatorio`.
- Si las credenciales son correctas pero su empresa está pendiente, rechazada o suspendida, responde **403** con el motivo.
- El `access_token` vence a los **60 minutos**. Se puede renovar con `POST /refresh` sin pedir contraseña.
- El `refresh_token` vence a los **7 días** (configurable). Al usarlo se rota: se recibe uno nuevo.
- La respuesta nunca incluye la contraseña ni su hash.

**Cómo usar el token:** se envía en el header `Authorization: Bearer <access_token>`.
En esta página no hace falta copiarlo: pulsa **Authorize**, escribe tu correo o tu documento en **username** y tu contraseña
en **password**, y pulsa **Authorize** otra vez.

**Devuelve:** `access_token`, `refresh_token`, `token_type` (`bearer`) y `user`, con la misma estructura de `GET /me`
(para el rol `empresa`, `empresa` trae todos los datos de su empresa).
""",
    response_description="Token JWT y datos del usuario",
    responses={
        401: DOC_401_LOGIN,
        403: DOC_403_EMPRESA,
        422: DOC_422_LOGIN,
    },
)
def login(datos: LoginRequest, db: Session = Depends(get_db)):
    """Valida correo y contraseña y devuelve un token JWT con los datos del usuario."""
    return services.login(datos, db)


# Login que usa el botón Authorize de /docs (no aparece en la lista de endpoints).
# Swagger envía un formulario OAuth2 con "username" y "password": en username va el correo.
# El frontend sigue usando POST /login con JSON.
@router.post("/login/docs", include_in_schema=False)
def login_docs(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    """Inicia sesión desde /docs con correo y contraseña."""
    return services.login_docs(form.username, form.password, db)


@router.post(
    "/refresh",
    response_model=RefreshResponse,
    summary="Renovar access token",
    description="""
Recibe un `refresh_token` válido y devuelve un **nuevo** `access_token` y un **nuevo** `refresh_token` (rotación)
sin pedir correo ni contraseña.
 
**Quién puede usarlo:** cualquiera que tenga un refresh_token válido. Es público (no requiere `Authorization`).

**Cuerpo:**
- `refresh_token` (**obligatorio**): el refresh_token que se recibió en `POST /login` o en un `/refresh` anterior.

**Reglas:**
- Si el refresh_token está vencido, alterado o no es de tipo refresh, responde **401**.
- Si el usuario fue desactivado después del login, responde **401**.
- El refresh_token anterior queda obsoleto (rotación): usar siempre el nuevo.
- El access_token nuevo vence a los **60 minutos**; el refresh_token nuevo a los **7 días** (configurable).

**Devuelve:** `access_token`, `refresh_token` y `token_type` (`bearer`).
""",
    response_description="Nuevos tokens de acceso y refresco",
    responses={
        401: DOC_401_REFRESH,
        403: DOC_403_EMPRESA,
        422: DOC_422_REFRESH,
    },
)
def refresh(datos: RefreshRequest, db: Session = Depends(get_db)):
    """Renueva el access_token usando un refresh_token válido (con rotación)."""
    return services.refresh(datos, db)


@router.get(
    "/me",
    response_model=UserOut,
    summary="Usuario de la sesión actual",
    description="""
Devuelve los datos del usuario dueño del token.
Sirve para que el frontend recupere la sesión, por ejemplo al recargar la página.

**Quién puede usarlo:** cualquier usuario con sesión (`admin`, `empresa`, `bodeguero` o un rol personalizado).
Requiere `Authorization: Bearer <token>`.

**Parámetros:** ninguno. El usuario se toma del token.

**Devuelve:** `id`, `nombre`, `correo`, `rol` (como texto), `tipo_documento`, `numero_documento`, `telefono` y
`direccion` (o `null`), `empresa` y `permisos` (`[{id, nombre}]`, sus permisos efectivos). Nunca incluye la contraseña.

`empresa` (el `nit` va con su dígito de verificación):
- Rol `empresa`: su empresa completa: `id`, `razon_social`, `nit`, `representante`, `correo`, `telefono`, `direccion`,
  `estado`, `fecha_registro`, `motivo_rechazo` (`null` si no fue rechazada), `total_bodegas` y `total_bodegueros`.
- Bodeguero de una empresa: `{id, razon_social, nit, estado}`.
- Admin y usuarios sin empresa: `null`.
""",
    response_description="Datos del usuario autenticado, con sus permisos",
    responses={401: ERROR_401},
)
def me(usuario: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    """Devuelve los datos del usuario dueño del token (sirve para recuperar la sesión)."""
    return services.me(db, usuario)


@router.patch(
    "/me",
    response_model=UserOut,
    summary="Actualizar mi perfil",
    description="""
Cambia los datos del usuario dueño del token (vista "Mi perfil").

**Quién puede usarlo:** cualquier usuario con sesión. Requiere `Authorization: Bearer <token>`. Solo cambia sus propios datos.

**Rol `empresa`:** cambia los datos de **su empresa**. Todos opcionales (`null` o sin enviar = no se cambia), pero ninguno
puede quedar vacío (422 `<campo>: no puede estar vacío`):
- `razon_social`: de 1 a 100 caracteres.
- `representante`: de 1 a 100 caracteres. No cambia el `nombre` del usuario.
- `correo`: correo de contacto, hasta 100. No puede tenerlo otra empresa (400 `Ya existe una empresa con ese correo`) ni un
  usuario de otra empresa (400 `Ya existe un usuario con ese correo`). **No** cambia el correo con el que inicia sesión.
- `telefono`: solo números, de 7 a 15 dígitos.
- `direccion`: de 1 a 200 caracteres.

**Los demás roles:** solo su `telefono` (solo números, 7 a 15) y su `direccion` (hasta 200). `""` los borra.
Si envían `razon_social`, `representante` o `correo`: 422 `<campo>: no se puede cambiar desde Mi perfil`.

**Reglas:**
- `nit`, `estado`, `motivo_rechazo`, `rol`, `rol_id`, `empresa`, `empresa_id`, `tipo_documento` y `numero_documento` **no** se
  cambian aquí: si llegan (aunque sea en `null`), responde 422 `<campo>: no se puede cambiar desde Mi perfil`.
- La contraseña se cambia con `PATCH /me/password`.

**Devuelve:** 200 con el usuario actualizado, con la misma estructura de `GET /me` (al rol `empresa`, con su empresa ya
actualizada).
""",
    response_description="Usuario actualizado (igual que GET /me)",
    responses={400: DOC_400_PERFIL, 401: ERROR_401, 422: DOC_422_PERFIL},
)
def actualizar_perfil(datos: PerfilUpdate, usuario: Usuario = Depends(get_current_user), db: Session = Depends(get_db)):
    """Cambia los datos de Mi perfil: el rol empresa, los de su empresa; los demás, su teléfono y su dirección."""
    return services.actualizar_perfil(datos, db, usuario)


@router.patch(
    "/me/password",
    response_model=MensajeOut,
    summary="Cambiar mi contraseña",
    description="""
Cambia la contraseña del usuario dueño del token.

**Quién puede usarlo:** cualquier usuario con sesión (`admin`, `empresa`, `bodeguero` o un rol personalizado). Requiere
`Authorization: Bearer <token>`. El rol `empresa` cambia aquí la contraseña con la que entra su cuenta.

**Cuerpo:**
- `contrasena_actual` (**obligatorio**): la contraseña con la que entra hoy.
- `contrasena_nueva` (**obligatorio**): de 8 a 72 caracteres.

**Reglas:**
- Si `contrasena_actual` no coincide con la guardada: 400 `La contraseña actual no es correcta`.
- La sesión sigue abierta: los tokens actuales siguen sirviendo.

**Devuelve:** 200 `{"detail": "Contraseña actualizada correctamente"}`.
""",
    response_description="Mensaje de confirmación",
    responses={400: DOC_400_CONTRASENA, 401: ERROR_401, 422: DOC_422_CONTRASENA},
)
def cambiar_contrasena(datos: PerfilContrasenaUpdate, usuario: Usuario = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """Cambia la contraseña propia, confirmando la actual."""
    return services.cambiar_contrasena(datos, db, usuario)


# TEMPORAL: borrar cuando haya CRUDs reales
@router.get("/solo-admin")
def solo_admin(usuario: Usuario = Depends(require_roles("admin"))):
    """Endpoint de prueba: solo accesible para el rol admin."""
    return services.solo_admin(usuario)
