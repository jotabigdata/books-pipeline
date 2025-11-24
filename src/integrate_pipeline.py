"""
integrate_pipeline.py

Bloque / Ejercicio 3:
Lee los datos de landing/ (Goodreads JSON + Google Books CSV),
los integra en un modelo canónico y genera:

- standard/dim_book.parquet
- standard/book_source_detail.parquet
- docs/quality_metrics.json
- docs/schema.md

Sin modificar en ningún momento los ficheros de landing/.
"""

import json
import os
from datetime import datetime
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from utils_isbn import choose_preferred_isbn13
from utils_quality import (
    null_ratios,
    valid_date_ratio,
    valid_in_set_ratio,
    duplicate_count,
)

BASE_DIR = os.path.dirname(__file__)
LANDING_DIR = os.path.join(BASE_DIR, "..", "landing")
STANDARD_DIR = os.path.join(BASE_DIR, "..", "standard")
DOCS_DIR = os.path.join(BASE_DIR, "..", "docs")

GOODREADS_JSON = os.path.join(LANDING_DIR, "goodreads_books.json")
GOOGLEBOOKS_CSV = os.path.join(LANDING_DIR, "googlebooks_books.csv")

DIM_BOOK_PARQUET = os.path.join(STANDARD_DIR, "dim_book.parquet")
BOOK_SOURCE_DETAIL_PARQUET = os.path.join(STANDARD_DIR, "book_source_detail.parquet")

QUALITY_METRICS_JSON = os.path.join(DOCS_DIR, "quality_metrics.json")
SCHEMA_MD = os.path.join(DOCS_DIR, "schema.md")


def _load_landing_data() -> Dict[str, pd.DataFrame]:
    """
    Carga los datos desde landing/ y devuelve un diccionario
    con DataFrames de Goodreads y Google Books.
    """
    with open(GOODREADS_JSON, "r", encoding="utf-8") as f:
        gr_books = pd.DataFrame(json.load(f))

    gb_books = pd.read_csv(GOOGLEBOOKS_CSV, sep=";", encoding="utf-8")

    return {"goodreads": gr_books, "googlebooks": gb_books}


def _normalize_goodreads(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normaliza un DataFrame de Goodreads a un esquema intermedio.

    Se intenta preparar columnas comunes a las de Google Books
    para poder integrarlas después en book_source_detail.
    """
    df = df.copy()

    df["source_name"] = "goodreads"

    # Intentamos un ISBN-13 "mejor esfuerzo"
    df["isbn13_preferred"] = df.apply(
        lambda row: choose_preferred_isbn13(row.get("isbn13"), row.get("isbn10")),
        axis=1,
    )

    # Campos homogéneos con prefijo gr_
    df.rename(
        columns={
            "title": "gr_title",
            "author": "gr_author",
            "rating": "gr_rating",
            "ratings_count": "gr_ratings_count",
            "book_url": "gr_book_url",
            "isbn10": "gr_isbn10",
            "isbn13": "gr_isbn13",
        },
        inplace=True,
    )

    # Estas columnas se alinean con el esquema de Google Books
    df["gb_title"] = None
    df["gb_subtitle"] = None
    df["gb_authors"] = None
    df["gb_publisher"] = None
    df["gb_pub_date"] = None
    df["gb_language"] = None
    df["gb_categories"] = None
    df["gb_isbn10"] = None
    df["gb_isbn13"] = None
    df["gb_price_amount"] = None
    df["gb_price_currency"] = None
    df["gb_id"] = None

    return df


def _normalize_googlebooks(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normaliza el CSV de Google Books a un esquema intermedio compatible
    con el de Goodreads para poder apilar ambos en book_source_detail.
    """
    df = df.copy()

    df["source_name"] = "googlebooks"

    # Cálculo best effort de ISBN-13
    df["isbn13_preferred"] = df.apply(
        lambda row: choose_preferred_isbn13(row.get("gb_isbn13"), row.get("gb_isbn10")),
        axis=1,
    )

    # Aseguramos columnas de Goodreads aunque vengan en CSV
    for col in [
        "gr_title",
        "gr_author",
        "gr_rating",
        "gr_ratings_count",
        "gr_book_url",
    ]:
        if col not in df.columns:
            df[col] = None

    # Columnas esenciales para integración coherente
    for col in [
        "gb_title",
        "gb_subtitle",
        "gb_authors",
        "gb_publisher",
        "gb_pub_date",
        "gb_language",
        "gb_categories",
        "gb_isbn10",
        "gb_isbn13",
        "gb_price_amount",
        "gb_price_currency",
        "gb_id",
    ]:
        if col not in df.columns:
            df[col] = None

    return df


def _build_book_source_detail(gr_df: pd.DataFrame, gb_df: pd.DataFrame) -> pd.DataFrame:
    """
    Construye la tabla book_source_detail apilando registros de
    Goodreads y Google Books con un esquema común.

    Aquí no deduplicamos todavía; simplemente trazamos la "historia"
    de cada registro y su posible book_id_candidato.
    """
    gr_norm = _normalize_goodreads(gr_df)
    gb_norm = _normalize_googlebooks(gb_df)

    # Añadimos un identificador único por registro de origen
    gr_norm["source_id"] = "GR_" + gr_norm.index.astype(str)
    gb_norm["source_id"] = "GB_" + gb_norm.index.astype(str)

    # Book_id_candidato: preferimos isbn13_preferred; si no, construimos hash
    def candidate_id(row):
        if row.get("isbn13_preferred"):
            return row["isbn13_preferred"]
        # Hash simple por título+autor
        key = f"{row.get('gr_title') or row.get('gb_title') or ''}|{row.get('gr_author') or row.get('gb_authors') or ''}"
        return f"HASH_{abs(hash(key))}"

    for df in (gr_norm, gb_norm):
        df["book_id_candidato"] = df.apply(candidate_id, axis=1)

    combined = pd.concat([gr_norm, gb_norm], ignore_index=True)

    # Añadimos número de fila original como row_number
    combined["row_number"] = combined.index + 1

    return combined


def _build_dim_book(book_source_detail: pd.DataFrame) -> pd.DataFrame:
    """
    A partir de book_source_detail, genera la tabla canónica dim_book
    aplicando reglas de deduplicación y supervivencia.
    """
    df = book_source_detail.copy()

    # Decidimos el book_id final: todo lo que comparta book_id_candidato
    # se considerará el mismo libro.
    df["book_id"] = df["book_id_candidato"]

    books = []

    # Prioridad de fuentes: Google Books > Goodreads
    source_priority = {"googlebooks": 2, "goodreads": 1}

    for book_id, group in df.groupby("book_id"):
        # Calculamos un "score" de completitud (más campos no nulos = mejor)
        def completeness_score(row):
            non_nulls = row.notna().sum()
            return non_nulls + source_priority.get(row["source_name"], 0)

        group = group.copy()
        group["score"] = group.apply(completeness_score, axis=1)

        # Escogemos la fila ganadora
        winner = group.sort_values("score", ascending=False).iloc[0]

        # Derivamos campos canónicos:
        # título, autor principal, lista de autores, editorial, fechas, etc.
        title = winner["gb_title"] or winner["gr_title"]
        # Para autor principal, si tenemos lista de autores en gb_authors, cogemos el primero
        if isinstance(winner.get("gb_authors"), str) and winner["gb_authors"]:
            autor_principal = winner["gb_authors"].split(";")[0].strip()
            autores_list = [a.strip() for a in winner["gb_authors"].split(";")]
        else:
            autor_principal = winner["gr_author"]
            autores_list = [winner["gr_author"]] if winner["gr_author"] else []

        # Año y fecha de publicación (intentamos parsear)
        pub_date_raw = winner["gb_pub_date"]
        fecha_publicacion = None
        anio_publicacion = None
        if isinstance(pub_date_raw, str) and pub_date_raw.strip():
            # Puede venir como "YYYY", "YYYY-MM" o "YYYY-MM-DD"
            try:
                # Intento "general"
                parsed = pd.to_datetime(pub_date_raw, errors="coerce")
                if pd.notna(parsed):
                    fecha_publicacion = parsed.date().isoformat()
                    anio_publicacion = parsed.year
            except Exception:
                pass

        # Idioma en BCP-47 (simplificamos: lo dejamos en minúsculas)
        idioma = None
        if isinstance(winner.get("gb_language"), str):
            idioma = winner["gb_language"].lower()

        # ISBNs
        isbn10 = winner.get("gb_isbn10") or winner.get("gr_isbn10")
        isbn13 = winner.get("isbn13_preferred")

        # Páginas/formato no los tenemos aquí, así que dejamos None
        paginas = None
        formato = None

        # Categorías: unimos todas las categorías distintas del grupo
        categories = set()
        for _, row in group.iterrows():
            for field in ("gb_categories",):
                val = row.get(field)
                if isinstance(val, str) and val.strip():
                    for cat in val.split(";"):
                        cat = cat.strip()
                        if cat:
                            categories.add(cat)
        categoria_list = sorted(categories) if categories else []

        # Precio y moneda: nos quedamos con el precio de la fuente "prioritaria"
        price_row = (
            group.sort_values(
                ["source_name", "score"],
                ascending=[True, False],
                key=lambda col: col,  # no transformamos
            )
            .iloc[-1]
        )  # truco simple, se podría afinar

        # En realidad usamos el winner si tiene precio
        precio = winner.get("gb_price_amount")
        moneda = winner.get("gb_price_currency")
        if pd.isna(precio):
            precio = None
        if pd.isna(moneda):
            moneda = None

        # Fuente ganadora: de la fila winner
        fuente_ganadora = winner["source_name"]

        # Timestamp de última actualización (cuando ejecutamos el pipeline)
        ts_ultima_actualizacion = datetime.utcnow().isoformat()

        books.append(
            {
                "book_id": book_id,
                "titulo": title,
                "titulo_normalizado": (title or "").strip().lower() if title else None,
                "autor_principal": autor_principal,
                "autores": categoria_list if False else autores_list,  # guardamos autores
                "editorial": winner.get("gb_publisher"),
                "anio_publicacion": anio_publicacion,
                "fecha_publicacion": fecha_publicacion,
                "idioma": idioma,
                "isbn10": isbn10,
                "isbn13": isbn13,
                "paginas": paginas,
                "formato": formato,
                "categoria": categoria_list,
                "precio": precio,
                "moneda": moneda,
                "fuente_ganadora": fuente_ganadora,
                "ts_ultima_actualizacion": ts_ultima_actualizacion,
            }
        )

    dim_book = pd.DataFrame.from_records(books)

    return dim_book


def _compute_quality_metrics(dim_book: pd.DataFrame, book_source_detail: pd.DataFrame) -> Dict:
    """
    Calcula las métricas de calidad que se piden en el enunciado
    y las devuelve en forma de diccionario listo para volcar a JSON.
    """
    metrics = {}

    # % filas válidas (aquí consideramos válidas las que tienen book_id)
    metrics["pct_filas_validas"] = float(dim_book["book_id"].notna().mean()) if len(dim_book) else 0.0

    # % fechas válidas
    metrics["pct_fechas_validas"] = valid_date_ratio(dim_book, "fecha_publicacion")

    # % idiomas válidos (ejemplo: no verificamos lista cerrada, solo que no sea nulo)
    if len(dim_book):
        metrics["pct_idiomas_no_nulos"] = float(dim_book["idioma"].notna().mean())
    else:
        metrics["pct_idiomas_no_nulos"] = 0.0

    # % monedas válidas para un conjunto razonable
    metrics["pct_monedas_validas"] = valid_in_set_ratio(
        dim_book,
        "moneda",
        allowed=["EUR", "USD", "GBP", "JPY"],
    )

    # Duplicados encontrados
    metrics["duplicados_encontrados"] = duplicate_count(dim_book, ["isbn13"])

    # Nulos por campo (solo algunos campos clave)
    campos_clave = [
        "titulo",
        "autor_principal",
        "isbn13",
        "precio",
        "moneda",
        "idioma",
    ]
    metrics["nulos_por_campo"] = null_ratios(dim_book, campos_clave)

    # Filas por fuente (en book_source_detail)
    filas_por_fuente = (
        book_source_detail.groupby("source_name")["source_id"].count().to_dict()
        if len(book_source_detail)
        else {}
    )
    metrics["filas_por_fuente"] = filas_por_fuente

    return metrics


def _write_schema_md():
    """
    Genera un schema.md sencillo según el modelo canónico descrito
    en el enunciado.
    """
    os.makedirs(DOCS_DIR, exist_ok=True)

    lines = [
        "# Esquema del modelo canónico de libros (`dim_book`)\n",
        "",
        "## Tabla: `dim_book.parquet`",
        "",
        "| Campo                    | Tipo       | Null? | Descripción | Ejemplo |",
        "|--------------------------|-----------|-------|-------------|---------|",
        "| `book_id`                | string    | NO    | Identificador canónico del libro (preferente ISBN-13 o hash) | `9781491910399` |",
        "| `titulo`                 | string    | NO    | Título principal del libro | `Python for Data Analysis` |",
        "| `titulo_normalizado`     | string    | NO    | Título en minúsculas y sin espacios extra, para búsquedas | `python for data analysis` |",
        "| `autor_principal`        | string    | SÍ    | Autor principal | `Wes McKinney` |",
        "| `autores`                | array(str)| SÍ    | Lista de autores | `[\"Wes McKinney\"]` |",
        "| `editorial`              | string    | SÍ    | Editorial | `O'Reilly Media` |",
        "| `anio_publicacion`       | int       | SÍ    | Año de publicación | `2017` |",
        "| `fecha_publicacion`      | string    | SÍ    | Fecha ISO 8601 (`YYYY-MM-DD`) | `2017-10-20` |",
        "| `idioma`                 | string    | SÍ    | Código BCP-47 en minúsculas (`en`, `es`, `en-us`, ...) | `en` |",
        "| `isbn10`                 | string    | SÍ    | ISBN-10 (si existe) | `1491910399` |",
        "| `isbn13`                 | string    | SÍ    | ISBN-13 válido (si se puede derivar) | `9781491910399` |",
        "| `paginas`                | int       | SÍ    | Número de páginas | `544` |",
        "| `formato`                | string    | SÍ    | Formato (`paperback`, `ebook`, ...) | `paperback` |",
        "| `categoria`              | array(str)| SÍ    | Lista de categorías normalizadas | `[\"Data Science\", \"Python\"]` |",
        "| `precio`                 | float     | SÍ    | Precio numérico | `39.99` |",
        "| `moneda`                 | string    | SÍ    | Moneda ISO-4217 | `EUR` |",
        "| `fuente_ganadora`        | string    | NO    | Fuente de la fila ganadora (`googlebooks`, `goodreads`, ...) | `googlebooks` |",
        "| `ts_ultima_actualizacion`| string    | NO    | Timestamp ISO-8601 UTC de la última actualización | `2025-11-24T16:30:00Z` |",
        "",
        "## Tabla: `book_source_detail.parquet`",
        "",
        "Tabla con el detalle por registro original y fuente.",
        "",
        "| Campo               | Tipo    | Descripción |",
        "|---------------------|---------|-------------|",
        "| `source_id`         | string  | Identificador único del registro en la fuente (`GR_0`, `GB_3`, etc.) |",
        "| `source_name`       | string  | Nombre lógico de la fuente (`goodreads`, `googlebooks`, ...) |",
        "| `source_file`       | string  | Nombre del fichero de origen en `landing/` (no usado aún, se puede rellenar) |",
        "| `row_number`        | int     | Número de fila dentro de la tabla combinada |",
        "| `book_id_candidato` | string  | Identificador candidato (ISBN-13 o hash de título+autor) |",
        "| ...                 | ...     | Resto de campos originales mapeados de Goodreads / Google Books |",
        "",
        "## Reglas de deduplicación y supervivencia",
        "",
        "- Clave de duplicado principal: `isbn13` (cuando existe).",
        "- Si no hay ISBN-13, se usa un hash de `titulo_normalizado + autor_principal`.",
        "- Se elige como fila ganadora la que tiene más campos no nulos y una fuente de mayor prioridad (`googlebooks` > `goodreads`).",
        "- Para listas (ej. `categoria`) se hace la unión de categorías sin duplicados.",
    ]

    with open(SCHEMA_MD, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def main():
    # Creamos carpetas de salida
    os.makedirs(STANDARD_DIR, exist_ok=True)
    os.makedirs(DOCS_DIR, exist_ok=True)

    print("[INTEGRATE] Cargando datos de landing/...")
    landing = _load_landing_data()
    gr_df = landing["goodreads"]
    gb_df = landing["googlebooks"]

    print("[INTEGRATE] Construyendo book_source_detail...")
    book_source_detail = _build_book_source_detail(gr_df, gb_df)
    book_source_detail.to_parquet(BOOK_SOURCE_DETAIL_PARQUET, index=False)

    print("[INTEGRATE] Construyendo dim_book...")
    dim_book = _build_dim_book(book_source_detail)
    dim_book.to_parquet(DIM_BOOK_PARQUET, index=False)

    print("[INTEGRATE] Calculando métricas de calidad...")
    metrics = _compute_quality_metrics(dim_book, book_source_detail)
    with open(QUALITY_METRICS_JSON, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)

    print("[INTEGRATE] Generando schema.md...")
    _write_schema_md()

    print("[INTEGRATE] Pipeline completado.")
    print(f"  - dim_book: {DIM_BOOK_PARQUET}")
    print(f"  - book_source_detail: {BOOK_SOURCE_DETAIL_PARQUET}")
    print(f"  - quality_metrics: {QUALITY_METRICS_JSON}")
    print(f"  - schema: {SCHEMA_MD}")


if __name__ == "__main__":
    main()
