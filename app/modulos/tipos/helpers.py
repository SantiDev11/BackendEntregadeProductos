# Validaciones y reglas del módulo Tipos. Si algo no se cumple, lanzan el error de errors.py.
# Cada tipo pertenece a una bodega: el admin (y un rol personalizado sin empresa) maneja todos; la empresa y un rol
# personalizado con empresa, los de su empresa; el bodeguero solo los de sus bodegas.
from sqlalchemy.orm import Session

from app.core.alcance import alcance_de, es_global
from app.modulos.tipos import errors, queries
from app.modulos.tipos.models import Tipo
from app.modulos.usuarios.models import Usuario


def bodegas_permitidas(db: Session, usuario: Usuario) -> list[int] | None:
    """None si no se filtra por bodega: el admin (todo) y la empresa (todo lo de su empresa, también los tipos generales,
    sin bodega). Los demás, los ids de sus bodegas."""
    alcance = alcance_de(usuario)
    return None if alcance.ve_toda_la_empresa else queries.ids_bodegas(db, alcance)


def get_tipo_or_404(db: Session, tipo_id: int, usuario: Usuario) -> Tipo:
    """Devuelve el tipo; 404 si no existe y 403 si no es del usuario: la empresa maneja todos los de su empresa (también
    los generales, sin bodega); los demás, solo los de sus bodegas."""
    tipo = queries.obtener(db, tipo_id)
    if tipo is None:
        raise errors.tipo_no_encontrado()
    alcance = alcance_de(usuario)
    if not alcance.incluye(tipo) or (not alcance.ve_toda_la_empresa and tipo.bodega_id not in queries.ids_bodegas(db, alcance)):
        raise errors.tipo_ajeno()
    return tipo


def bodega_para_nuevo_tipo(db: Session, usuario: Usuario, bodega_id: int | None) -> int | None:
    """Decide a qué bodega va un tipo nuevo.
    - Admin (o rol personalizado sin empresa): la que envía (debe existir) o ninguna si no la envía.
    - Otro usuario: su única bodega; si tiene varias, la que envía (debe ser suya); si no tiene, 400."""
    if es_global(usuario):
        if bodega_id is not None and queries.obtener_bodega(db, bodega_id) is None:
            raise errors.bodega_invalida()
        return bodega_id

    propias = queries.ids_bodegas(db, alcance_de(usuario))
    if not propias:
        raise errors.sin_bodega()
    if len(propias) == 1:
        return propias[0]  # una sola bodega: se asigna sola, sin importar lo que venga en el cuerpo
    if bodega_id is None:
        raise errors.varias_bodegas()
    if bodega_id not in propias:
        raise errors.bodega_invalida()
    return bodega_id


def validar(db: Session, *, registro: Tipo | None = None, cambios: dict | None = None, bodega_id: int | None = None,
            usuario: Usuario | None = None, nombre: str | None = None, excluir_id: int | None = None,
            eliminar_id: int | None = None) -> dict:
    """El único validador de Tipos: revisa solo lo que se le envía y, si algo no se cumple, lanza el error.
    Devuelve lo que encontró: {"bodega": ...} cuando se revisa bodega_id.
    - registro + cambios: si llega estado, no deja activar un tipo de una empresa que no está activa (400). Activar o
      desactivar a mano quita la marca de la suspensión: lo que alguien desactivó durante ella sigue inactivo al
      reactivar la empresa.
    - bodega_id: 400 si la bodega no existe. Con usuario, es la bodega a la que se mueve un tipo: el admin, cualquiera;
      la empresa, una de su empresa (400 si no).
    - nombre: 400 si ya existe otro tipo con ese nombre en la bodega en la que va a quedar (sin distinguir mayúsculas).
      Esa bodega es bodega_id si llega; si no, la del registro que se edita (ninguna al crear sin bodega). Los
      generales (sin bodega) se comparan solo con los generales de su misma empresa. excluir_id: el tipo que se edita.
      Al editar, cambiar de bodega también revisa el nombre (el actual, si no llega otro).
    - eliminar_id: 400 si el tipo está usado en alguna línea de factura (evita el error 500 de clave foránea)."""
    encontrado = {}

    if registro is not None and cambios is not None and "estado" in cambios:
        if cambios["estado"] and registro.empresa is not None and registro.empresa.estado != "activa":
            raise errors.empresa_no_activa(registro.empresa.estado)
        cambios["desactivado_por_empresa"] = False

    bodega = None
    if bodega_id is not None:
        bodega = queries.obtener_bodega(db, bodega_id)
        if bodega is None or (usuario is not None and not alcance_de(usuario).incluye(bodega)):
            raise errors.bodega_invalida()
        encontrado["bodega"] = bodega

    if nombre is not None or (registro is not None and bodega is not None):
        if bodega is not None:
            bodega_final, empresa_final = bodega.id, bodega.empresa_id  # el tipo siempre es de la empresa de su bodega
        elif registro is not None:
            bodega_final, empresa_final = registro.bodega_id, registro.empresa_id
        else:
            bodega_final = empresa_final = None
        nombre_final = nombre if nombre is not None else registro.nombre
        if queries.existe_nombre(db, nombre_final, bodega_final, empresa_final, excluir_id):
            raise errors.nombre_duplicado()

    if eliminar_id is not None and queries.usado_en_facturas(db, eliminar_id):
        raise errors.usado_en_facturas()

    return encontrado
