# Migración 015: ajustes de facturas (traslados, producto libre, cliente ocasional, 3 estados) y permisos.
# Sacar antes un respaldo de la base. Se puede correr más de una vez: lo que ya está hecho se salta.
#   python migraciones/015_ajustes_facturas.py
#
# 1) ordenes: agrega tipo_factura y bodega_destino_id, y cliente_id pasa a ser opcional.
# 2) orden_detalle: agrega producto_nombre (en las líneas que ya existen, el nombre de su tipo).
# 3) Estados: emitida y entregada -> pendiente; firmada y recibida -> completada. No se borra nada: fecha_entrega,
#    fecha_recepcion y firma quedan en la base, aunque la app ya no las usa.
# 4) Permisos: bodeguero y empresa reciben facturas_rechazar; el admin deja de tener los de operar facturas;
#    facturas_aceptar y facturas_recibir quedan inactivos (ya no los exige nada).
# 5) El rol cliente y sus usuarios quedan inactivos (para deshacerlo: PATCH /roles/{id}/estado con {"estado": true}).
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # carpeta del proyecto

from sqlalchemy import delete, insert, inspect, select, text  # noqa: E402

import app.modulos  # noqa: E402,F401  (registra todos los modelos)
from app.config.database import SessionLocal, engine  # noqa: E402
from app.core.permisos import CATALOGO, PLANTILLAS  # noqa: E402
from app.modulos.permisos.models import Permiso  # noqa: E402
from app.modulos.roles import queries as roles  # noqa: E402
from app.modulos.roles.models import Rol, rol_permiso  # noqa: E402
from app.modulos.usuarios.models import Usuario, usuario_permisos  # noqa: E402

OPERAR = ("facturas_create", "facturas_edit", "facturas_delete", "facturas_entregar", "facturas_rechazar",
          "facturas_aceptar", "facturas_recibir")  # lo que el admin ya no puede hacer
RETIRADOS = ("facturas_aceptar", "facturas_recibir")


def estructura():
    """Columnas nuevas (MySQL las guarda de inmediato: no hay vuelta atrás con rollback)."""
    columnas = {t: {c["name"]: c for c in inspect(engine).get_columns(t)} for t in ("ordenes", "orden_detalle")}
    with engine.begin() as con:
        if "tipo_factura" not in columnas["ordenes"]:
            con.execute(text("ALTER TABLE ordenes ADD COLUMN tipo_factura VARCHAR(10) NOT NULL DEFAULT 'venta' AFTER medio_pago"))
        if "bodega_destino_id" not in columnas["ordenes"]:
            con.execute(text("ALTER TABLE ordenes ADD COLUMN bodega_destino_id INT NULL AFTER bodega_id, "
                             "ADD CONSTRAINT fk_ordenes_bodega_destino FOREIGN KEY (bodega_destino_id) REFERENCES bodegas (id)"))
        if not columnas["ordenes"]["cliente_id"]["nullable"]:
            con.execute(text("ALTER TABLE ordenes MODIFY cliente_id INT NULL"))
        con.execute(text("ALTER TABLE ordenes ALTER estado_orden SET DEFAULT 'pendiente'"))
        if "producto_nombre" not in columnas["orden_detalle"]:
            con.execute(text("ALTER TABLE orden_detalle ADD COLUMN producto_nombre VARCHAR(100) NULL AFTER tipo_id"))
    print("[estructura] ordenes y orden_detalle al día")


def facturas(db):
    lineas = db.execute(text("UPDATE orden_detalle d JOIN tipos t ON t.id = d.tipo_id SET d.producto_nombre = t.nombre "
                             "WHERE d.producto_nombre IS NULL")).rowcount
    # La fecha de respuesta de las completadas es la de la firma, que ya tienen
    pendientes = db.execute(text("UPDATE ordenes SET estado_orden = 'pendiente' WHERE estado_orden IN ('emitida', 'entregada')")).rowcount
    completadas = db.execute(text("UPDATE ordenes SET estado_orden = 'completada' WHERE estado_orden IN ('firmada', 'recibida')")).rowcount
    print(f"[facturas]   {pendientes} pasaron a pendiente y {completadas} a completada; {lineas} líneas con el nombre del producto")


def permisos(db):
    ids = {p.nombre: p.id for p in db.query(Permiso)}
    rechazar = ids["facturas_rechazar"]

    # Bodeguero y empresa: la plantilla, y los usuarios que pueden completar (a quien se lo quitaron, no se le da)
    dados = 0
    for rol in db.query(Rol).filter(Rol.nombre.in_(("bodeguero", "empresa"))):
        assert "facturas_rechazar" in PLANTILLAS[rol.nombre]
        if rechazar not in {p.id for p in rol.permisos}:
            db.execute(insert(rol_permiso).values(rol_id=rol.id, permiso_id=rechazar))
        pueden = select(usuario_permisos.c.usuario_id).where(usuario_permisos.c.permiso_id == ids.get("facturas_entregar"))
        tienen = select(usuario_permisos.c.usuario_id).where(usuario_permisos.c.permiso_id == rechazar)
        faltan = db.scalars(select(Usuario.id).where(Usuario.rol_id == rol.id, Usuario.id.in_(pueden), Usuario.id.not_in(tienen))).all()
        if faltan:
            db.execute(insert(usuario_permisos), [{"usuario_id": i, "permiso_id": rechazar} for i in faltan])
        dados += len(faltan)

    # Admin: fuera los de operar facturas (los endpoints le responden 403 de todas formas)
    admin, operar = db.query(Rol).filter(Rol.nombre == "admin").one(), [ids[n] for n in OPERAR if n in ids]
    db.execute(delete(rol_permiso).where(rol_permiso.c.rol_id == admin.id, rol_permiso.c.permiso_id.in_(operar)))
    db.execute(delete(usuario_permisos).where(usuario_permisos.c.permiso_id.in_(operar),
                                              usuario_permisos.c.usuario_id.in_(select(Usuario.id).where(Usuario.rol_id == admin.id))))

    db.query(Permiso).filter(Permiso.nombre.in_(RETIRADOS)).update({Permiso.estado: False}, synchronize_session=False)
    for nombre, descripcion in CATALOGO:
        if nombre in ("facturas_entregar", "facturas_rechazar"):
            db.query(Permiso).filter(Permiso.nombre == nombre).update({Permiso.descripcion: descripcion}, synchronize_session=False)
    print(f"[permisos]   facturas_rechazar a {dados} usuarios; {' y '.join(RETIRADOS)} inactivos")


def clientes(db):
    rol = db.query(Rol).filter(Rol.nombre == "cliente").first()
    if rol is None or not rol.estado:
        print("[clientes]   el rol cliente ya estaba inactivo")
        return
    por = db.query(Usuario.id).join(Rol, Usuario.rol_id == Rol.id).filter(Rol.nombre == "admin").order_by(Usuario.id).first()[0]
    activos = db.query(Usuario).filter(Usuario.rol_id == rol.id, Usuario.estado.is_(True)).count()
    roles.desactivar_usuarios(db, rol.id, por)
    rol.estado, rol.actualizado_por = False, por
    print(f"[clientes]   rol cliente inactivo, con sus {activos} usuarios")


def main():
    estructura()
    db = SessionLocal()
    try:
        facturas(db)
        permisos(db)
        clientes(db)
        db.commit()
        print("Migración 015 terminada.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
