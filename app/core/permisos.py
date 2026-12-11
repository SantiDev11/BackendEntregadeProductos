# Catálogo fijo de permisos (módulo_acción) y plantillas por rol.
# El frontend busca los permisos por NOMBRE, así que estos nombres no deben cambiar.

# (nombre, descripción)
CATALOGO = [
    # Facturación (6)
    ("facturas_view", "Ver facturas"),
    ("facturas_create", "Crear facturas"),
    ("facturas_edit", "Editar facturas"),
    ("facturas_delete", "Eliminar facturas"),
    ("facturas_rechazar", "Completar o rechazar facturas pendientes"),
    ("facturas_pdf", "Descargar PDF de la factura"),
    # Bodegas (4)
    ("bodegas_view", "Ver bodegas"),
    ("bodegas_create", "Crear bodegas"),
    ("bodegas_edit", "Editar bodegas"),
    ("bodegas_delete", "Eliminar bodegas"),
    # Usuarios (4)
    ("usuarios_view", "Ver usuarios"),
    ("usuarios_create", "Crear usuarios"),
    ("usuarios_edit", "Editar usuarios y asignarles permisos"),
    ("usuarios_delete", "Eliminar usuarios"),
    # Tipos / productos (4)
    ("tipos_view", "Ver tipos"),
    ("tipos_create", "Crear tipos"),
    ("tipos_edit", "Editar tipos"),
    ("tipos_delete", "Eliminar tipos"),
    # Roles (4)
    ("roles_view", "Ver roles"),
    ("roles_create", "Crear roles"),
    ("roles_edit", "Editar roles y su plantilla de permisos"),
    ("roles_delete", "Eliminar roles"),
    # Permisos (4)
    ("permisos_view", "Ver permisos"),
    ("permisos_create", "Crear permisos"),
    ("permisos_edit", "Editar permisos"),
    ("permisos_delete", "Eliminar permisos"),
    # Estadísticas (1)
    ("estadisticas_view", "Ver estadísticas"),
]

NOMBRES = {nombre for nombre, _ in CATALOGO}

# Plantilla inicial de cada rol: se copia a los usuarios nuevos. Lo que después se agregue o quite al rol
# con PUT /roles/{id}/permisos también les llega a los usuarios que ya lo tienen
_FACTURAS_OPERACION = ["facturas_create", "facturas_edit", "facturas_delete", "facturas_rechazar"]
_FACTURAS_GESTION = ["facturas_view", "facturas_pdf"] + _FACTURAS_OPERACION
PLANTILLAS = {
    # El admin solo consulta las facturas y descarga su PDF (los endpoints de operación le responden 403)
    "admin": [n for n, _ in CATALOGO if n not in _FACTURAS_OPERACION],  # 23
    "bodeguero": ["tipos_view", "tipos_create", "tipos_edit", "tipos_delete",
                  "bodegas_view", "bodegas_create", "bodegas_edit", "bodegas_delete"] + _FACTURAS_GESTION
                 + ["estadisticas_view"],  # 15
    "empresa": ["tipos_view", "tipos_create", "tipos_edit", "tipos_delete",
                "bodegas_view", "bodegas_create", "bodegas_edit", "bodegas_delete",
                "usuarios_view", "usuarios_create", "usuarios_edit", "usuarios_delete"] + _FACTURAS_GESTION
               + ["estadisticas_view"],  # 19
}

# Roles que ya no existen (la migración 016 los borra): la API no los muestra ni deja crear otro con ese nombre, y si alguien
# todavía lo tuviera no cuenta como rol personalizado (vería todas las empresas)
ROLES_RETIRADOS = ("cliente",)

# Nombres viejos que se renombran al sembrar (para no perder asignaciones ya guardadas)
RENOMBRADOS = {"ususarios": "usuarios_view"}
