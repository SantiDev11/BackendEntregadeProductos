# Validaciones y ayudas del módulo Auth. Si algo no se cumple, lanzan el error de errors.py.
from sqlalchemy.orm import Session

from app.core.security import verify_password
from app.modulos.auth import errors, queries
from app.modulos.auth.schemas import CAMPOS_EMPRESA, PerfilUpdate, UserOut
from app.modulos.empresas import helpers as empresas
from app.modulos.empresas.models import Empresa
from app.modulos.empresas.schemas import EmpresaResumen
from app.modulos.roles.schemas import PermisoResumen
from app.modulos.usuarios.models import Usuario
from app.modulos.usuarios.schemas import BodegaAsignada


def validar(db: Session | None = None, *, identificador: str | None = None, contrasena: str | None = None,
            usuario: Usuario | None = None, contrasena_actual: str | None = None, perfil: PerfilUpdate | None = None) -> dict:
    """El único validador de Auth: revisa solo lo que se le envía y, si algo no se cumple, lanza el error.
    Devuelve lo que encontró: {"usuario": ...} cuando se revisa un login.
    - identificador + contrasena (login): el correo o el número de documento debe existir, la contraseña ser correcta
      y el usuario estar activo. Si falla cualquiera de los tres lanza el mismo 401, para no revelar cuál falló.
      Solo con las credenciales correctas responde 403 si su empresa no está activa.
    - usuario + contrasena_actual (cambio de contraseña propia): 400 si no coincide con la guardada.
    - usuario + perfil (PATCH /me): si no es la cuenta de una empresa, 422 si envía razon_social, representante o correo.
      Si lo es, 422 si deja vacío el teléfono o la dirección, y 400 si el correo ya lo tiene otra empresa o un usuario de otra."""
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

    if usuario is not None and perfil is not None:
        empresa = empresa_propia(usuario)
        if empresa is None:
            for campo in CAMPOS_EMPRESA:
                if campo in perfil.model_fields_set:  # aunque llegue en null, como los demás no editables
                    raise errors.no_editable(campo)
        else:
            for campo in ("telefono", "direccion"):
                if getattr(perfil, campo) == "":
                    raise errors.campo_vacio(campo)
            if perfil.correo is not None:
                empresas.validar(db, correo=perfil.correo, excluir_id=empresa.id)

    return encontrado


def empresa_propia(usuario: Usuario) -> Empresa | None:
    """La empresa de la que el usuario es la cuenta (rol empresa), o None si es de otro rol o no tiene empresa.
    Su "Mi perfil" son los datos de esa empresa."""
    return usuario.empresa if usuario.rol.nombre == "empresa" else None


def usuario_salida(db: Session, usuario: Usuario) -> UserOut:
    """Datos del usuario que se devuelven al frontend, con sus permisos (el rol va como texto).
    La cuenta con rol empresa recibe su empresa completa, con sus totales; los demás, solo el resumen."""
    propia = empresa_propia(usuario)
    if propia is not None:
        empresa = empresas.empresa_perfil(db, propia)
    else:
        empresa = EmpresaResumen.model_validate(usuario.empresa) if usuario.empresa else None
    return UserOut(
        id=usuario.id,
        nombre=usuario.nombre,
        correo=usuario.correo,
        rol=usuario.rol.nombre,
        tipo_documento=usuario.tipo_documento,
        numero_documento=usuario.numero_documento,
        telefono=usuario.telefono,
        direccion=usuario.direccion,
        empresa=empresa,
        bodega=BodegaAsignada.model_validate(usuario.bodega) if usuario.bodega else None,
        permisos=[PermisoResumen.model_validate(p) for p in usuario.permisos],
    )
