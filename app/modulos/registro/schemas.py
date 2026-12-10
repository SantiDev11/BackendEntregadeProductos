# Esquemas del registro público: solo se registran empresas (los clientes no tienen cuenta: sus datos van en la factura).
# El rol, el estado y los permisos los pone el servidor: si llegan en el cuerpo, se ignoran.
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, WithJsonSchema
from pydantic_core import PydanticCustomError

from app.modulos.empresas.schemas import EmpresaCreate

MSG_TIPO = "debe ser empresa"


def _validar_tipo(valor: str) -> str:
    if valor != "empresa":
        raise PydanticCustomError("tipo", MSG_TIPO)
    return valor


class RegistroEmpresa(EmpresaCreate):
    """Registro de una empresa: los mismos datos que pide el admin al crearla, pero queda pendiente hasta que la aprueben.
    También crea su usuario."""
    model_config = ConfigDict(json_schema_extra={"examples": [{
        "tipo": "empresa", "razon_social": "Distribuidora Andina S.A.S.", "nit": "900123456-1", "telefono": "3001234567",
        "direccion": "Calle 10 # 20-30", "representante": "Ana Torres", "correo": "empresa@entrega.com",
        "contrasena": "Empresa123*"}]})

    tipo: Annotated[str, AfterValidator(_validar_tipo), WithJsonSchema({"type": "string", "enum": ["empresa"]})] = Field(
        default="empresa", description="Opcional. Solo `empresa`: los clientes ya no se registran.", examples=["empresa"])


# ===== SALIDA =====

class EmpresaRegistrada(BaseModel):
    id: int = Field(examples=[1])
    razon_social: str = Field(examples=["Distribuidora Andina S.A.S."])
    nit: str = Field(examples=["900123456-1"])
    estado: str = Field(examples=["pendiente"])


class RegistroEmpresaOut(BaseModel):
    message: str = Field(examples=["Registro recibido. Un administrador debe aprobar la empresa"])
    estado: str = Field(examples=["pendiente"])
    empresa: EmpresaRegistrada
