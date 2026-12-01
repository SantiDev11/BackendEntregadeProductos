# Migración 013: permisos nuevos `mi_empresa_view` y `mi_empresa_edit` (módulo "Mi empresa").
# Se corre UNA sola vez:
#   python migraciones/013_permisos_mi_empresa.py
#
# 1) Crea los dos permisos en la tabla permisos (si no existen).
# 2) Los agrega a la plantilla del rol empresa.
# 3) Se los da a los usuarios que ya existen con rol empresa. Solo agrega ESTOS permisos:
#    no les devuelve otros que el admin les haya quitado a propósito.
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # carpeta del proyecto

import app.modulos  # noqa: E402,F401  (registra todos los modelos)
from app.config.database import SessionLocal  # noqa: E402
from app.config.seed import aplicar_plantillas, crear_catalogo  # noqa: E402
from app.modulos.roles.models import Rol  # noqa: E402
from app.modulos.usuarios.models import Usuario  # noqa: E402

PERMISOS = ("mi_empresa_view", "mi_empresa_edit")


def main():
    db = SessionLocal()
    try:
        roles = {r.nombre: r for r in db.query(Rol).all()}
        permisos = crear_catalogo(db)
        aplicar_plantillas(db, roles, permisos)

        for nombre in PERMISOS:
            nuevo = permisos[nombre]
            for usuario in db.query(Usuario).join(Rol, Usuario.rol_id == Rol.id).filter(Rol.nombre == "empresa").all():
                if nuevo not in usuario.permisos:
                    usuario.permisos.append(nuevo)
                    print(f"[usuario]    {usuario.correo}: + {nombre}")

        db.commit()
        print("Migración 013 terminada.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    main()
