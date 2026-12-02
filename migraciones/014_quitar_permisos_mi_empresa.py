# Migración 014: se retiran los permisos `mi_empresa_view` y `mi_empresa_edit` (los creó la 013).
# El módulo "Mi empresa" ya no existe: el rol empresa ve y edita los datos de su empresa con GET /me y PATCH /me,
# y cambia su contraseña con PATCH /me/password. /empresas vuelve a ser solo del admin.
# Se corre UNA sola vez:
#   python migraciones/014_quitar_permisos_mi_empresa.py
#
# 1) Se los quita a todos los usuarios que los tengan (usuario_permisos).
# 2) Los quita de la plantilla de cualquier rol (rol_permiso).
# 3) Borra los dos permisos de la tabla permisos.
# Si ya no existen, no hace nada.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # carpeta del proyecto

from sqlalchemy import delete  # noqa: E402

import app.modulos  # noqa: E402,F401  (registra todos los modelos)
from app.config.database import SessionLocal  # noqa: E402
from app.modulos.permisos.models import Permiso  # noqa: E402
from app.modulos.roles.models import rol_permiso  # noqa: E402
from app.modulos.usuarios.models import usuario_permisos  # noqa: E402

PERMISOS = ("mi_empresa_view", "mi_empresa_edit")


def main():
    db = SessionLocal()
    try:
        ids = [p.id for p in db.query(Permiso).filter(Permiso.nombre.in_(PERMISOS)).all()]
        if not ids:
            print("No hay permisos de Mi empresa: nada que hacer.")
            return

        usuarios = db.execute(delete(usuario_permisos).where(usuario_permisos.c.permiso_id.in_(ids))).rowcount
        roles = db.execute(delete(rol_permiso).where(rol_permiso.c.permiso_id.in_(ids))).rowcount
        permisos = db.query(Permiso).filter(Permiso.id.in_(ids)).delete(synchronize_session=False)
        db.commit()
        print(f"[usuarios]   {usuarios} asignaciones quitadas")
        print(f"[roles]      {roles} quitados de las plantillas")
        print(f"[permisos]   {permisos} borrados")
        print("Migración 014 terminada.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
