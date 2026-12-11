# Esquemas de autenticación (entrada y salida de /login) y de "Mi perfil" (PATCH /me y PATCH /me/password)
from typing import Annotated, Any, List, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from pydantic.json_schema import SkipJsonSchema
from pydantic_core import PydanticCustomError

from app.modulos.empresas.schemas import Correo, EmpresaPerfil, EmpresaResumen
from app.modulos.roles.schemas import PermisoResumen  # {id, nombre} de cada permiso
from app.modulos.usuarios.schemas import BODEGA_ASIGNADA, BodegaAsignada, Contrasena, Telefono, Texto200

MSG_NO_EDITABLE = "no se puede cambiar desde Mi perfil"


# Correo o número de documento: se quitan los espacios de los lados y no puede quedar vacío
Identificador = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class LoginRequest(BaseModel):
    """Datos que envía el frontend para iniciar sesión: correo o número de documento, y contraseña."""
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"correo": "usuario@entrega.com", "contrasena": "Clave123*"},
                                        {"identificador": "1020304050", "contrasena": "Clave123*"}]}
    )

    correo: Optional[Identificador] = Field(
        default=None,
        description="**Obligatorio (o `identificador`).** Correo **o número de documento** del usuario. Si tiene `@` se busca por "
                    "correo; si no, por número de documento (sin distinguir mayúsculas). Quien no tiene documento entra con su correo.",
        examples=["usuario@entrega.com"],
    )
    identificador: Optional[Identificador] = Field(
        default=None,
        description="Alternativa a `correo`, con el mismo uso: correo o número de documento. Si llegan los dos, se usa este.",
        examples=["1020304050"],
    )
    contrasena: str = Field(
        description="**Obligatorio.** Contraseña del usuario. El servidor la compara con el hash guardado y nunca la devuelve.",
        examples=["Clave123*"],
    )

    @property
    def usuario(self) -> str | None:
        """Con lo que se identifica: `identificador` si llegó; si no, `correo`."""
        return self.identificador or self.correo


class UserOut(BaseModel):
    """Datos públicos del usuario (nunca incluye la contraseña)."""
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"id": 1, "nombre": "Administrador", "correo": "admin@entrega.com", "rol": "admin",
                          "tipo_documento": "CC", "numero_documento": "1020304050", "telefono": "3001234567",
                          "direccion": "Calle 10 # 5-20", "empresa": None, "bodega": None,
                          "permisos": [{"id": 1, "nombre": "ver_facturas"}]}]
        }
    )

    id: int = Field(description="Id del usuario.", examples=[1])
    nombre: str = Field(description="Nombre del usuario.", examples=["Administrador"])
    correo: str = Field(description="Correo del usuario.", examples=["admin@entrega.com"])
    rol: str = Field(  # nombre del rol como texto, no el id
        description="Nombre del rol como texto: `admin`, `empresa`, `bodeguero` o el de un rol personalizado.",
        examples=["admin"],
    )
    tipo_documento: Optional[str] = Field(default=None, description="`CC`, `NIT`, `CE` o `PA`, o `null` si no tiene.",
                                          examples=["CC"])
    numero_documento: Optional[str] = Field(default=None, description="Número de documento, o `null` si no tiene.",
                                            examples=["1020304050"])
    telefono: Optional[str] = Field(default=None, description="Teléfono del usuario, o `null` si no tiene.",
                                    examples=["3001234567"])
    direccion: Optional[str] = Field(default=None, description="Dirección del usuario, o `null` si no tiene.",
                                     examples=["Calle 10 # 5-20"])
    # El rol empresa recibe su empresa completa (EmpresaPerfil); el bodeguero, solo el resumen
    empresa: Optional[Union[EmpresaPerfil, EmpresaResumen]] = Field(
        default=None,
        description="Empresa del usuario, o `null` si no tiene (admin...). Para el rol `empresa`, completa: `id`, "
                    "`razon_social`, `nit`, `representante`, `correo`, `telefono`, `direccion`, `estado`, `fecha_registro`, "
                    "`motivo_rechazo`, `total_bodegas` y `total_bodegueros`. Para los demás, `{id, razon_social, nit, estado}`.")
    bodega: Optional[BodegaAsignada] = Field(default=None, description=BODEGA_ASIGNADA)
    permisos: List[PermisoResumen] = Field(default_factory=list,
                                           description="Permisos efectivos del usuario `{id, nombre}` (lista vacía si no tiene).")


# Datos de la empresa que edita el rol empresa: se quitan los espacios de los lados y no pueden quedar vacíos
TextoEmpresa100 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]

CAMPOS_EMPRESA = ("razon_social", "representante", "correo")  # solo los puede enviar el rol empresa


class PerfilUpdate(BaseModel):
    """Lo que cada usuario puede cambiar de su propio perfil. Todo es opcional: `null` o sin enviar, no se cambia.
    - Rol empresa: los datos de su empresa (razón social, representante, correo de contacto, teléfono y dirección).
    - Los demás roles: su teléfono y su dirección. Si envían razon_social, representante o correo, 422.
    NIT, estado, rol, empresa y documento no se cambian aquí: si llegan (aunque sea en null), 422."""
    model_config = ConfigDict(json_schema_extra={"examples": [
        {"telefono": "3001234567", "direccion": "Calle 10 # 5-20"},
        {"razon_social": "Distribuidora Andina S.A.S.", "representante": "Ana Torres", "correo": "contacto@andina.com",
         "telefono": "3109876543", "direccion": "Carrera 7 # 10-20"}]})

    razon_social: Optional[TextoEmpresa100] = Field(
        default=None, description="**Solo rol `empresa`.** Razón social de su empresa, de 1 a 100 caracteres.",
        examples=["Distribuidora Andina S.A.S."])
    representante: Optional[TextoEmpresa100] = Field(
        default=None, description="**Solo rol `empresa`.** Representante legal, de 1 a 100 caracteres. No cambia el nombre del usuario.",
        examples=["Ana Torres"])
    correo: Optional[Correo] = Field(
        default=None, description="**Solo rol `empresa`.** Correo de contacto de la empresa, hasta 100. No puede tenerlo otra empresa "
                                  "ni un usuario de otra empresa. **No** cambia el correo con el que entra.",
        examples=["contacto@andina.com"])
    telefono: Optional[Telefono] = Field(
        default=None, description="Solo números, de 7 a 15 dígitos. `\"\"` lo borra (el rol `empresa` no puede dejarlo vacío).",
        examples=["3001234567"])
    direccion: Optional[Texto200] = Field(
        default=None, description="Hasta 200 caracteres. `\"\"` la borra (el rol `empresa` no puede dejarla vacía).",
        examples=["Calle 10 # 5-20"])

    # No se editan aquí: si llegan, 422
    nit: SkipJsonSchema[Optional[Any]] = Field(default=None, exclude=True)
    estado: SkipJsonSchema[Optional[Any]] = Field(default=None, exclude=True)
    motivo_rechazo: SkipJsonSchema[Optional[Any]] = Field(default=None, exclude=True)
    rol: SkipJsonSchema[Optional[Any]] = Field(default=None, exclude=True)
    rol_id: SkipJsonSchema[Optional[Any]] = Field(default=None, exclude=True)
    empresa: SkipJsonSchema[Optional[Any]] = Field(default=None, exclude=True)
    empresa_id: SkipJsonSchema[Optional[Any]] = Field(default=None, exclude=True)
    tipo_documento: SkipJsonSchema[Optional[Any]] = Field(default=None, exclude=True)
    numero_documento: SkipJsonSchema[Optional[Any]] = Field(default=None, exclude=True)

    @field_validator("nit", "estado", "motivo_rechazo", "rol", "rol_id", "empresa", "empresa_id", "tipo_documento",
                     "numero_documento", mode="before")
    @classmethod
    def _no_editable(cls, valor):
        raise PydanticCustomError("no_editable", MSG_NO_EDITABLE)


class PerfilContrasenaUpdate(BaseModel):
    """Cambio de la contraseña propia: la actual (para confirmar que es la persona) y la nueva."""
    model_config = ConfigDict(json_schema_extra={"examples": [
        {"contrasena_actual": "ClaveActual123*", "contrasena_nueva": "NuevaClave123*"}]})

    contrasena_actual: Annotated[str, StringConstraints(min_length=1)] = Field(
        description="**Obligatoria.** La contraseña con la que entra hoy.", examples=["ClaveActual123*"])
    contrasena_nueva: Contrasena = Field(description="**Obligatoria.** De 8 a 72 caracteres.", examples=["NuevaClave123*"])


class MensajeOut(BaseModel):
    detail: str = Field(examples=["Contraseña actualizada correctamente"])


class LoginResponse(BaseModel):
    """Respuesta de un login correcto."""
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "user": {"id": 1, "nombre": "Administrador", "correo": "admin@entrega.com", "rol": "admin"},
            }]
        }
    )

    access_token: str = Field(
        description="Token JWT. Se envía en el header `Authorization: Bearer <token>`. Vence a los 60 minutos.",
        examples=["eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."],
    )
    refresh_token: str = Field(
        description="Token de refresco. Se envía a `POST /refresh` para obtener un nuevo access_token sin pedir contraseña. "
                    "Vence a los 7 días por defecto (configurable con `REFRESH_TOKEN_EXPIRE_DAYS`).",
        examples=["eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."],
    )
    token_type: str = Field(default="bearer", description="Tipo de token. Siempre `bearer`.", examples=["bearer"])
    user: UserOut = Field(description="Datos del usuario que inició sesión.")


class RefreshRequest(BaseModel):
    """Cuerpo de la petición POST /refresh."""
    model_config = ConfigDict(
        json_schema_extra={"examples": [{"refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."}]}
    )

    refresh_token: str = Field(
        description="**Obligatorio.** El refresh_token que se recibió en el login.",
        examples=["eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."],
    )


class RefreshResponse(BaseModel):
    """Respuesta de un refresh correcto: nuevo access_token y nuevo refresh_token (rotación)."""
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "refresh_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
            }]
        }
    )

    access_token: str = Field(
        description="Nuevo token JWT de acceso. Vence a los 60 minutos.",
        examples=["eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."],
    )
    refresh_token: str = Field(
        description="Nuevo refresh token (rotación). El anterior ya no se debe usar.",
        examples=["eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."],
    )
    token_type: str = Field(default="bearer", description="Tipo de token. Siempre `bearer`.", examples=["bearer"])
