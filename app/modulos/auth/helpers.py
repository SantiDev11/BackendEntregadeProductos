# Validaciones y ayudas del módulo Auth. Si algo no se cumple, lanzan el error de errors.py.
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.modulos.auth import errors, queries
from app.modulos.auth.schemas import UserOut
from app.modulos.empresas import helpers as empresas
from app.modulos.empresas.schemas import EmpresaResumen
from app.modulos.roles.schemas import PermisoResumen
from app.modulos.usuarios.models import Usuario


def validar(db: Session | None = None, *, identificador: str | None = None, contrasena: str | None = None,
            usuario: Usuario | None = None, contrasena_actual: str | None = None) -> dict:
    """El único validador de Auth: revisa solo lo que se le envía y, si algo no se cumple, lanza el error.
    Devuelve lo que encontró: {"usuario": ...} cuando se revisa un login.
    - identificador + contrasena (login): el correo o el número de documento debe existir, la contraseña ser correcta
      y el usuario estar activo. Si falla cualquiera de los tres lanza el mismo 401, para no revelar cuál falló.
      Solo con las credenciales correctas responde 403 si su empresa no está activa.
    - usuario + contrasena_actual (cambio de contraseña propia): 400 si no coincide con la guardada."""
    encontrado = {}

    if identificador is not None:
        encontrado_usuario = queries.buscar_usuario_para_login(db, identificador)
        # Quien está inactivo solo por la suspensión de su empresa pasa a la revisión de la empresa: recibe su 403
        if (not encontrado_usuario or not verify_password(contrasena, encontrado_usuario.contrasena)
                or not (encontrado_usuario.estado or encontrado_usuario.desactivado_por_empresa)):
            raise errors.credenciales_invalidas()
        empresas.validar(usuario=encontrado_usuario)
        if not encontrado_usuario.estado:
            raise errors.credenciales_invalidas()
        encontrado["usuario"] = encontrado_usuario

    if usuario is not None and contrasena_actual is not None and not verify_password(contrasena_actual, usuario.contrasena):
        raise errors.contrasena_incorrecta()

    return encontrado


def usuario_salida(usuario: Usuario) -> UserOut:
    """Datos del usuario que se devuelven al frontend, con sus permisos (el rol va como texto)."""
    return UserOut(
        id=usuario.id,
        nombre=usuario.nombre,
        correo=usuario.correo,
        rol=usuario.rol.nombre,
        tipo_documento=usuario.tipo_documento,
        numero_documento=usuario.numero_documento,
        telefono=usuario.telefono,
        direccion=usuario.direccion,
        empresa=EmpresaResumen.model_validate(usuario.empresa) if usuario.empresa else None,
        permisos=[PermisoResumen.model_validate(p) for p in usuario.permisos],
    )
