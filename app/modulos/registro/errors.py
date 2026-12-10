# Errores del registro público: los mensajes y los ejemplos que muestra /docs.
# Los de repetidos se reutilizan de Usuarios y Empresas.
from app.core.docs import respuesta_error
from app.core.errors import error_400
from app.modulos.empresas.errors import MSG_NIT_DUPLICADO
from app.modulos.empresas.schemas import MSG_NIT, MSG_SOLO_NUMEROS, MSG_TELEFONO_LARGO
from app.modulos.registro.schemas import MSG_TIPO
from app.modulos.usuarios.errors import MSG_CORREO_DUPLICADO

# ===== MENSAJES =====

MSG_ROL_INACTIVO = "No se pueden crear usuarios con el rol {}: está inactivo"


def rol_inactivo(rol: str):
    """400: el admin desactivó ese rol (por ejemplo, para cerrar el registro de empresas)."""
    return error_400(MSG_ROL_INACTIVO.format(rol))


# ===== EJEMPLOS DE ERROR PARA /docs =====

DOC_400 = respuesta_error("El correo o el NIT ya están registrados", correo=MSG_CORREO_DUPLICADO, nit=MSG_NIT_DUPLICADO)
DOC_422 = respuesta_error(
    "El cuerpo no cumple las validaciones",
    tipo_invalido=f"tipo: {MSG_TIPO}",
    nit_invalido=f"nit: {MSG_NIT}",
    telefono_con_letras=f"telefono: {MSG_SOLO_NUMEROS}",
    telefono_largo=f"telefono: {MSG_TELEFONO_LARGO}",
    correo_invalido="correo: formato de correo inválido",
    contrasena_corta="contrasena: es demasiado corto",
)
