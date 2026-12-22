from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DiaFestivoOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    fecha: datetime | None
    motivo: str | None