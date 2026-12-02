# Lógica de cada endpoint de Auth. El router solo recibe la petición y llama a estas funciones.
from sqlalchemy.orm import Session, joinedload

from app.core.security import hash_password
from app.core.jwt import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
)
from app.modulos.auth.helpers import empresa_propia, usuario_salida, validar
from app.modulos.auth.schemas import (
    LoginRequest,
    LoginResponse,
    MensajeOut,
    PerfilContrasenaUpdate,
    PerfilUpdate,
    RefreshRequest,
    RefreshResponse,
    UserOut,
)
from app.modulos.auth import errors
from app.modulos.empresas import helpers as empresas
from app.modulos.usuarios.models import Usuario


def login(datos: LoginRequest, db: Session) -> LoginResponse:
    """Valida el correo o el número de documento y la contraseña, y devuelve tokens JWT con los datos del usuario."""
    if not datos.usuario:
        raise errors.identificador_obligatorio()
    usuario = validar(db, identificador=datos.usuario, contrasena=datos.contrasena)["usuario"]
    access = create_access_token(usuario.id, usuario.rol.nombre)
    refresh = create_refresh_token(usuario.id)
    return LoginResponse(access_token=access, refresh_token=refresh, user=usuario_salida(db, usuario))


def login_docs(correo: str, contrasena: str, db: Session) -> dict:
    """Login del botón Authorize de /docs. Mismas reglas que POST /login, pero responde
    en el formato OAuth2 que espera Swagger: {"access_token", "token_type"}."""
    usuario = validar(db, identificador=correo, contrasena=contrasena)["usuario"]
    return {"access_token": create_access_token(usuario.id, usuario.rol.nombre), "token_type": "bearer"}


def refresh(datos: RefreshRequest, db: Session) -> RefreshResponse:
    """Valida el refresh_token y devuelve un access_token nuevo + un refresh_token nuevo (rotación)."""
    claims = decode_refresh_token(datos.refresh_token)
    if claims is None:
        raise errors.refresh_invalido()

    # Buscar el usuario en la BD (puede haberse desactivado desde que se emitió el refresh)
    try:
        user_id = int(claims.get("sub"))
    except (TypeError, ValueError):
        raise errors.refresh_invalido()

    usuario = (
        db.query(Usuario)
        .options(joinedload(Usuario.rol))
        .filter(Usuario.id == user_id)
        .first()
    )
    if usuario is None or not (usuario.estado or usuario.desactivado_por_empresa):
        raise errors.refresh_invalido()
    empresas.validar(usuario=usuario)  # 403 si su empresa dejó de estar activa (también si la suspensión lo desactivó)
    if not usuario.estado:
        raise errors.refresh_invalido()

    # Emitir tokens nuevos (rotación: el refresh anterior queda obsoleto)
    new_access = create_access_token(usuario.id, usuario.rol.nombre)
    new_refresh = create_refresh_token(usuario.id)
    return RefreshResponse(access_token=new_access, refresh_token=new_refresh)


def me(db: Session, usuario: Usuario) -> UserOut:
    """Devuelve los datos del usuario dueño del token (sirve para recuperar la sesión)."""
    return usuario_salida(db, usuario)


def actualizar_perfil(datos: PerfilUpdate, db: Session, usuario: Usuario) -> UserOut:
    """Mi perfil. El rol empresa cambia los datos de su empresa (razón social, representante, correo de contacto, teléfono y
    dirección); los demás, su teléfono y su dirección. null o sin enviar: no se cambia; "": se borra (NULL), salvo en la
    empresa, donde validar() ya lo rechazó. NIT, estado, rol, empresa y documento ya los rechazó el schema."""
    validar(db, usuario=usuario, perfil=datos)
    destino = empresa_propia(usuario) or usuario
    for campo, valor in datos.model_dump(exclude_none=True).items():
        setattr(destino, campo, valor or None)
    destino.actualizado_por = usuario.id
    db.commit()
    db.refresh(usuario)
    return usuario_salida(db, usuario)


def cambiar_contrasena(datos: PerfilContrasenaUpdate, db: Session, usuario: Usuario) -> MensajeOut:
    """Cambia la contraseña propia, después de confirmar la actual (400 si no coincide)."""
    validar(usuario=usuario, contrasena_actual=datos.contrasena_actual)
    usuario.contrasena = hash_password(datos.contrasena_nueva)  # nunca en texto plano
    usuario.actualizado_por = usuario.id
    db.commit()
    return MensajeOut(detail=errors.MSG_CLAVE_ACTUALIZADA)


def solo_admin(usuario: Usuario) -> dict:
    """Endpoint de prueba: solo accesible para el rol admin."""
    return {"mensaje": "Acceso de administrador"}
