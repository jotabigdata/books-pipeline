"""
utils_quality.py

Funciones para calcular métricas de calidad de datos:
- % nulos por campo
- % fechas válidas
- % idiomas y monedas válidas
- número de duplicados, etc.
"""

from typing import Dict, List

import numpy as np
import pandas as pd


def null_ratios(df: pd.DataFrame, fields: List[str]) -> Dict[str, float]:
    """
    Devuelve un dict con el % de nulos para cada campo de 'fields'.
    """
    ratios = {}
    total = len(df)
    if total == 0:
        return {f: 0.0 for f in fields}

    for col in fields:
        if col not in df.columns:
            ratios[col] = 1.0
        else:
            ratios[col] = float(df[col].isna().mean())
    return ratios


def valid_date_ratio(df: pd.DataFrame, field: str) -> float:
    """
    Calcula el % de fechas parseables en formato ISO (o similares) para un campo.
    """
    if field not in df.columns or len(df) == 0:
        return 0.0

    parsed = pd.to_datetime(df[field], errors="coerce", utc=True)
    return float(parsed.notna().mean())


def valid_in_set_ratio(df: pd.DataFrame, field: str, allowed: List[str]) -> float:
    """
    % de valores (no nulos) que pertenecen a un conjunto permitido.
    """
    if field not in df.columns or len(df) == 0:
        return 0.0

    mask_notna = df[field].notna()
    if mask_notna.sum() == 0:
        return 0.0

    normalized = df.loc[mask_notna, field].astype(str).str.upper()
    allowed_set = {a.upper() for a in allowed}
    valid = normalized.isin(allowed_set)
    return float(valid.mean())


def duplicate_count(df: pd.DataFrame, key_fields: List[str]) -> int:
    """
    Cuenta cuántas filas tienen claves duplicadas según key_fields.
    """
    if not key_fields:
        return 0
    if any(k not in df.columns for k in key_fields):
        return 0

    duplicated_mask = df.duplicated(subset=key_fields, keep=False)
    return int(duplicated_mask.sum())
