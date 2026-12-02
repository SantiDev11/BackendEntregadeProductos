# Migración 013: creaba los permisos `mi_empresa_view` y `mi_empresa_edit` (módulo "Mi empresa").
# Ya no hace nada: el módulo se retiró y la migración 014 borra esos permisos de las bases donde se crearon.
# El rol empresa ve y edita su empresa con GET /me y PATCH /me.
#   python migraciones/014_quitar_permisos_mi_empresa.py


def main():
    print("Migración 013 retirada: no hace nada. Corre la 014 si la 013 ya se había aplicado.")


if __name__ == "__main__":
    main()
