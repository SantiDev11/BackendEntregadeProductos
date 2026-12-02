# Validaciones del módulo Empresas. Si algo no se cumple, lanzan el error de errors.py.
from pydantic import TypeAdapter, ValidationError
from sqlalchemy.orm import Session

from app.modulos.empresas import errors, queries
from app.modulos.empresas.models import Empresa
from app.modulos.empresas.schemas import EmpresaOut, EmpresaPerfil, Entero
from app.modulos.usuarios.models import Usuario

_validar_entero = TypeAdapter(Entero)

# A qué estados puede pasar cada empresa
CAMBIOS_PERMITIDOS = {
    "pendiente": ("activa", "rechazada"),
    "activa": ("suspendida",),
    "suspendida": ("activa",),
    "rechazada": ("activa",),
}


def get_empresa_or_404(db: Session, empresa_id: int) -> Empresa:
    """Devuelve la empresa o lanza 404 si no existe."""
    empresa = queries.obtener(db, empresa_id)
    if empresa is None:
        raise errors.empresa_no_encontrada()
    return empresa


def cuenta_de_la_empresa(db: Session, empresa_id: int) -> Usuario:
    """La cuenta a la que el admin le cambia la contraseña: la cuenta con rol empresa que se creó con ella.
    400 si la empresa no tiene ninguna."""
    cuenta = queries.cuenta_principal(db, empresa_id)
    if cuenta is None:
        raise errors.sin_cuenta()
    return cuenta


def empresa_salida(empresa: Empresa, totales: dict[str, int]) -> EmpresaOut:
    return EmpresaOut(
        id=empresa.id, razon_social=empresa.razon_social, nit=empresa.nit_completo, correo=empresa.correo,
        telefono=empresa.telefono, direccion=empresa.direccion, representante=empresa.representante, estado=empresa.estado,
        motivo_rechazo=empresa.motivo_rechazo, fecha_registro=empresa.creado_en, **totales)


def empresa_perfil(db: Session, empresa: Empresa) -> EmpresaPerfil:
    """La empresa completa de la cuenta con rol empresa, para /login y /me, con sus totales de bodegas y bodegueros."""
    totales = queries.totales(db, [empresa.id])[empresa.id]
    return EmpresaPerfil(
        id=empresa.id, razon_social=empresa.razon_social, nit_completo=empresa.nit_completo, estado=empresa.estado,
        representante=empresa.representante, correo=empresa.correo, telefono=empresa.telefono, direccion=empresa.direccion,
        motivo_rechazo=empresa.motivo_rechazo, fecha_registro=empresa.creado_en,
        total_bodegas=totales["total_bodegas"], total_bodegueros=totales["total_bodegueros"])


# Para saber si se envió empresa_id_body: ahí None no significa "no revisar", sino "falta" (422)
_NO_ENVIADO = object()


def validar(db: Session | None = None, *, usuario: Usuario | None = None, empresa_id_body=_NO_ENVIADO,
            correo: str | None = None, nit: str | None = None, excluir_id: int | None = None,
            estado_actual: str | None = None, estado_nuevo: str | None = None, eliminar_id: int | None = None) -> dict:
    """El único validador de Empresas: revisa solo lo que se le envía y, si algo no se cumple, lanza el error.
    Devuelve lo que encontró: {"empresa_id": ...} cuando se revisa empresa_id_body.
    - usuario: 403 si pertenece a una empresa que no está activa (pendiente, rechazada o suspendida). Los usuarios sin
      empresa (admin, clientes...) pasan. No necesita db.
    - empresa_id_body: el empresa_id que envía el admin al crear. 422 si falta, si no es un número entero o si no
      existe, y 400 si la empresa no está activa.
    - correo: 400 si ya lo tiene otra empresa o un usuario que no es de esta empresa (excluir_id: la empresa que se edita).
    - nit: 400 si ya hay otra empresa con ese NIT, sin el dígito de verificación (excluir_id: la que se edita).
    - estado_actual + estado_nuevo: 400 si una empresa no puede pasar de un estado al otro.
    - eliminar_id: 400, diciendo qué tiene, si algo impide eliminar la empresa (sus facturas, sobre todo)."""
    encontrado = {}

    if usuario is not None and usuario.empresa is not None and usuario.empresa.estado != "activa":
        raise errors.empresa_no_activa(usuario.empresa.estado, usuario.empresa.motivo_rechazo)

    if empresa_id_body is not _NO_ENVIADO:
        if empresa_id_body is None:
            raise errors.empresa_id_obligatorio()
        try:
            empresa_id = _validar_entero.validate_python(empresa_id_body)
        except ValidationError as error:
            raise errors.empresa_id_invalido(error)
        empresa = queries.obtener(db, empresa_id)
        if empresa is None:
            raise errors.empresa_id_no_existe()
        if empresa.estado != "activa":
            raise errors.empresa_id_no_activa()
        encontrado["empresa_id"] = empresa_id

    if correo is not None:
        if queries.existe_correo(db, correo, excluir_id):
            raise errors.correo_duplicado()
        if queries.correo_de_usuario_ajeno(db, correo, excluir_id):
            raise errors.correo_de_usuario()

    if nit is not None and queries.existe_nit(db, nit, excluir_id):
        raise errors.nit_duplicado()

    if estado_nuevo is not None and estado_nuevo not in CAMBIOS_PERMITIDOS[estado_actual]:
        raise errors.cambio_no_permitido(estado_actual, estado_nuevo)

    if eliminar_id is not None:
        datos = queries.lo_que_impide_eliminar(db, eliminar_id)
        if datos:
            raise errors.tiene_datos(datos)

    return encontrado
