"""
utils_isbn.py

Funciones auxiliares para limpiar, validar y normalizar ISBN-10 / ISBN-13.
"""

from typing import Optional


def _clean_isbn(raw: str) -> str:
    """
    Elimina guiones y espacios, y pone en mayúsculas la 'X'.
    """
    if raw is None:
        return ""
    return raw.replace("-", "").replace(" ", "").upper()


def is_valid_isbn10(raw: str) -> bool:
    """
    Valida un ISBN-10 usando el algoritmo estándar de módulo 11.
    """
    s = _clean_isbn(raw)
    if len(s) != 10:
        return False

    total = 0
    for i, char in enumerate(s[:9]):
        if not char.isdigit():
            return False
        total += (i + 1) * int(char)

    # Último dígito puede ser 'X' (10)
    last = s[9]
    if last == "X":
        total += 10 * 10
    elif last.isdigit():
        total += 10 * int(last)
    else:
        return False

    return total % 11 == 0


def is_valid_isbn13(raw: str) -> bool:
    """
    Valida un ISBN-13 usando el algoritmo estándar de módulo 10.
    """
    s = _clean_isbn(raw)
    if len(s) != 13 or not s.isdigit():
        return False

    total = 0
    for i, char in enumerate(s[:12]):
        n = int(char)
        if i % 2 == 0:
            total += n
        else:
            total += 3 * n

    check_digit = (10 - (total % 10)) % 10
    return check_digit == int(s[12])


def to_isbn13(raw: str) -> Optional[str]:
    """
    Convierte un ISBN-10 a ISBN-13 (prefijo 978) si es válido.
    Si ya es ISBN-13 válido, lo devuelve tal cual.
    Si no es válido, devuelve None.
    """
    s = _clean_isbn(raw)
    if not s:
        return None

    if len(s) == 13 and is_valid_isbn13(s):
        return s

    if len(s) != 10 or not is_valid_isbn10(s):
        return None

    core = "978" + s[:9]
    total = 0
    for i, char in enumerate(core):
        n = int(char)
        if i % 2 == 0:
            total += n
        else:
            total += 3 * n

    check_digit = (10 - (total % 10)) % 10
    return core + str(check_digit)


def choose_preferred_isbn13(isbn13: Optional[str], isbn10: Optional[str]) -> Optional[str]:
    """
    Devuelve el mejor ISBN-13 posible usando:
    - isbn13 directo si es válido
    - conversión desde isbn10 si es válido
    - None si no hay ninguno válido
    """
    if isbn13 and is_valid_isbn13(isbn13):
        return _clean_isbn(isbn13)

    if isbn10:
        converted = to_isbn13(isbn10)
        if converted:
            return converted

    return None
