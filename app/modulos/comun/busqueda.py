# Búsqueda de texto (?q=) de los listados: "contiene", sin importar mayúsculas, tildes ni signos de puntuación.
# Mayúsculas y tildes ya las ignora la intercalación de MySQL (utf8mb4_unicode_ci): "carlos ramirez" encuentra a "Carlos Ramírez".
# Los signos se quitan de los dos lados antes de comparar: "SAS" encuentra "S.A.S." y "fe0001" encuentra "FE-0001".
import unicodedata

from sqlalchemy import String, func, or_, true

SIGNOS = (".", "-", ",", "_", "/", " ")  # lo que no cuenta al comparar (los espacios tampoco: "S. A. S." = "SAS")


def normalizar(q: str | None) -> str:
    """El texto buscado sin tildes, sin signos y en minúsculas ("" si no queda nada)."""
    texto = unicodedata.normalize("NFKD", q or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))  # "Ramírez" -> "Ramirez"
    for signo in SIGNOS:
        texto = texto.replace(signo, "")
    return texto.lower()


def sin_signos(columna):
    """La columna (o expresión) sin los SIGNOS, para compararla con el texto normalizado."""
    for signo in SIGNOS:
        columna = func.replace(columna, signo, "", type_=String)
    return columna


def coincide(q: str | None, *columnas):
    """Condición "alguna de las columnas contiene q", sin importar mayúsculas, tildes ni signos.
    Si q no trae nada que buscar (vacío o solo signos), no filtra. "%" y "_" se buscan tal cual."""
    texto = normalizar(q)
    if not texto:
        return true()
    return or_(*(sin_signos(columna).icontains(texto, autoescape=True) for columna in columnas))
