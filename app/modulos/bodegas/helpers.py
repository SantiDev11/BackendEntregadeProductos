# Validaciones y reglas del módulo Bodegas. Si algo no se cumple, lanzan el error de errors.py.
from sqlalchemy.orm import Session

from app.core.alcance import Alcance, alcance_de
from app.modulos.bodegas import errors, queries
from app.modulos.bodegas.models import Bodega
from app.modulos.usuarios.models import Usuario


def puede_usar_bodega(bodega: Bodega, usuario: Usuario) -> bool:
    """Admin: todas. Empresa: las de su empresa. Los demás: las suyas, y que además sean de su empresa."""
    alcance = alcance_de(usuario)
    return alcance.incluye(bodega) and (alcance.ve_toda_la_empresa or bodega.bodeguero_id == usuario.id)


def get_bodega_or_404(db: Session, bodega_id: int, usuario: Usuario) -> Bodega:
    """Devuelve la bodega o lanza 404 si no existe o si está fuera del alcance del usuario."""
    bodega = queries.obtener(db, bodega_id)
    if bodega is None or not puede_usar_bodega(bodega, usuario):
        raise errors.bodega_no_encontrada()
    return bodega


def validar(db: Session, *, registro: Bodega | None = None, cambios: dict | None = None, nombre: str | None = None,
            codigo: str | None = None, bodeguero_id: int | None = None, alcance: Alcance | None = None,
            empresa_id: int | None = None, excluir_id: int | None = None, eliminar_id: int | None = None) -> None:
    """El único validador de Bodegas: revisa solo lo que se le envía y, si algo no se cumple, lanza el error.
    - registro + cambios: si llega estado, no deja activar una bodega de una empresa que no está activa (400). Activar o
      desactivar a mano quita la marca de la suspensión: lo que alguien desactivó durante ella sigue inactivo al
      reactivar la empresa.
    - nombre / codigo: 400 si ya los tiene otra bodega (sin distinguir mayúsculas). excluir_id: la bodega que se edita.
    - bodeguero_id (con alcance y empresa_id): 400 si no es un bodeguero que el usuario pueda asignar o si es de otra
      empresa.
    - eliminar_id: 400 si la bodega tiene facturas, porque las facturas la necesitan (evita el error 500 de clave
      foránea). Sus tipos no impiden borrarla: pasan a generales de la empresa."""
    if registro is not None and cambios is not None and "estado" in cambios:
        if cambios["estado"] and registro.empresa is not None and registro.empresa.estado != "activa":
            raise errors.empresa_no_activa(registro.empresa.estado)
        cambios["desactivado_por_empresa"] = False

    if nombre is not None and queries.existe_nombre(db, nombre, excluir_id):
        raise errors.nombre_duplicado()

    if codigo is not None and queries.existe_codigo(db, codigo, excluir_id):
        raise errors.codigo_duplicado()

    if bodeguero_id is not None:
        bodeguero = queries.obtener_bodeguero(db, bodeguero_id)
        if bodeguero is None or not alcance.incluye(bodeguero):
            raise errors.bodeguero_invalido()
        if bodeguero.empresa_id != empresa_id:
            raise errors.bodeguero_de_otra_empresa()

    if eliminar_id is not None and queries.tiene_facturas(db, eliminar_id):
        raise errors.tiene_facturas()
