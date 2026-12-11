# Migración 016: borra el rol cliente con sus usuarios, y el permiso facturas_entregar.
# Sacar antes un respaldo de la base: lo borrado no se puede recuperar de otra forma.
#   python migraciones/016_quitar_cliente_y_entregar.py              solo muestra qué haría (no guarda nada)
#   python migraciones/016_quitar_cliente_y_entregar.py --aplicar    lo hace
#
# 1) Las facturas de esos clientes NO se borran: conservan sus datos en adquiriente_datos y solo pierden el enlace al usuario
#    (ordenes.cliente_id queda en NULL).
# 2) Borra los usuarios con rol cliente (con sus permisos) y después el rol. Si alguno emitió una factura o tiene una bodega a
#    cargo, se detiene sin guardar nada.
# 3) Borra el permiso facturas_entregar de los usuarios, de las plantillas de los roles y del catálogo.
# Se puede correr más de una vez: lo que ya no existe se salta.
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # carpeta del proyecto

from sqlalchemy import delete, func, select, update  # noqa: E402

import app.modulos  # noqa: E402,F401  (registra todos los modelos)
from app.config.database import SessionLocal, engine  # noqa: E402
from app.modulos.bodegas.models import Bodega  # noqa: E402
from app.modulos.facturas.models import Orden  # noqa: E402
from app.modulos.permisos.models import Permiso  # noqa: E402
from app.modulos.roles.models import Rol, rol_permiso  # noqa: E402
from app.modulos.usuarios.models import Usuario, usuario_permisos  # noqa: E402


def clientes(db):
    rol_id = db.scalar(select(Rol.id).where(Rol.nombre == "cliente"))
    if rol_id is None:
        print("[cliente]  el rol ya no existe")
        return
    usuarios = db.execute(select(Usuario.id, Usuario.nombre, Usuario.correo).where(Usuario.rol_id == rol_id).order_by(Usuario.id)).all()
    ids = [u.id for u in usuarios]
    for u in usuarios:
        print(f"[cliente]  se borra {u.correo} ({u.nombre}, id {u.id})")

    emitidas = db.scalar(select(func.count(Orden.id)).where(Orden.bodeguero_id.in_(ids)))
    bodegas = db.scalar(select(func.count(Bodega.id)).where(Bodega.bodeguero_id.in_(ids)))
    if emitidas or bodegas:
        sys.exit(f"Se detuvo sin guardar nada: esos usuarios emitieron {emitidas} facturas y tienen {bodegas} bodegas a cargo.")

    # Con el Core y no con el ORM: así no cambia actualizado_en de las facturas
    facturas = db.execute(update(Orden.__table__).where(Orden.__table__.c.cliente_id.in_(ids)).values(
        cliente_id=None, actualizado_en=Orden.__table__.c.actualizado_en)).rowcount
    db.execute(delete(usuario_permisos).where(usuario_permisos.c.usuario_id.in_(ids)))
    db.execute(delete(Usuario.__table__).where(Usuario.__table__.c.id.in_(ids)))
    db.execute(delete(rol_permiso).where(rol_permiso.c.rol_id == rol_id))
    db.execute(delete(Rol.__table__).where(Rol.__table__.c.id == rol_id))
    print(f"[cliente]  {len(ids)} usuarios y el rol, borrados; {facturas} facturas conservadas, sin el enlace al usuario")


def entregar(db):
    permiso_id = db.scalar(select(Permiso.id).where(Permiso.nombre == "facturas_entregar"))
    if permiso_id is None:
        print("[permiso]  facturas_entregar ya no existe")
        return
    usuarios = db.execute(delete(usuario_permisos).where(usuario_permisos.c.permiso_id == permiso_id)).rowcount
    roles = db.execute(delete(rol_permiso).where(rol_permiso.c.permiso_id == permiso_id)).rowcount
    db.execute(delete(Permiso.__table__).where(Permiso.__table__.c.id == permiso_id))
    db.execute(update(Permiso.__table__).where(Permiso.__table__.c.nombre == "facturas_rechazar").values(
        descripcion="Completar o rechazar facturas pendientes"))
    print(f"[permiso]  facturas_entregar borrado: lo tenían {usuarios} usuarios y {roles} roles")


def main():
    opciones = argparse.ArgumentParser()
    opciones.add_argument("--aplicar", action="store_true", help="guarda los cambios (sin esto solo los muestra)")
    aplicar = opciones.parse_args().aplicar
    print(f"Base: {engine.url.host}/{engine.url.database}")
    db = SessionLocal()
    try:
        clientes(db)
        entregar(db)
        if aplicar:
            db.commit()
            print("Migración 016 terminada.")
        else:
            db.rollback()
            print("Simulación: no se guardó nada (use --aplicar).")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
