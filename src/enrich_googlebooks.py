"""
enrich_googlebooks.py

Bloque / Ejercicio 2:
Lee landing/goodreads_books.json, consulta la API de Google Books
y genera landing/googlebooks_books.csv con los campos solicitados.
"""

import json
import os
import time
from typing import Dict, List, Optional

import requests
import pandas as pd
from dotenv import load_dotenv

from utils_isbn import choose_preferred_isbn13

LANDING_DIR = os.path.join(os.path.dirname(__file__), "..", "landing")
INPUT_JSON = os.path.join(LANDING_DIR, "goodreads_books.json")
OUTPUT_CSV = os.path.join(LANDING_DIR, "googlebooks_books.csv")

GOOGLE_BOOKS_URL = "https://www.googleapis.com/books/v1/volumes"


def load_books_from_goodreads() -> List[Dict]:
    """
    Carga la lista de libros scrapados de Goodreads desde el JSON.
    """
    with open(INPUT_JSON, "r", encoding="utf-8") as f:
        return json.load(f)


def _build_query(book: Dict) -> str:
    """
    Construye el parámetro 'q' para Google Books según prioridad:
    1) isbn:...
    2) intitle:... + inauthor:...
    """
    # Preferimos ISBN-13 si existe o se puede derivar
    isbn13_candidate = choose_preferred_isbn13(book.get("isbn13"), book.get("isbn10"))
    if isbn13_candidate:
        return f"isbn:{isbn13_candidate}"

    # Fallback: título + autor
    title = (book.get("title") or "").strip()
    author = (book.get("author") or "").strip()
    parts = []
    if title:
        parts.append(f'intitle:"{title}"')
    if author:
        parts.append(f'inauthor:"{author}"')
    return " ".join(parts) or " "  # query mínima para que no falle


def _get_google_books_api_key() -> Optional[str]:
    """
    Lee la API key desde la variable de entorno GOOGLE_BOOKS_API_KEY
    si existe (.env gestionado por python-dotenv).
    """
    load_dotenv()
    return os.getenv("GOOGLE_BOOKS_API_KEY")


def query_google_books(q: str, api_key: Optional[str]) -> Optional[Dict]:
    """
    Llama a la API de Google Books con una query dada.
    Devuelve el primer item del resultado (si hay).
    """
    params = {"q": q, "maxResults": 1}
    if api_key:
        params["key"] = api_key

    resp = requests.get(GOOGLE_BOOKS_URL, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    if data.get("totalItems", 0) == 0:
        return None
    items = data.get("items", [])
    return items[0] if items else None


def parse_google_book_item(item: Dict, goodreads_book: Dict) -> Dict:
    """
    Extrae del item de Google Books los campos requeridos y los
    devuelve en un diccionario plano preparado para CSV.

    Hacemos un mapeo claro: volumeInfo y saleInfo.
    """
    volume = item.get("volumeInfo", {})
    sale = item.get("saleInfo", {})

    # Identificadores (pueden venir varios)
    isbn10 = None
    isbn13 = None
    for ident in volume.get("industryIdentifiers", []):
        if ident.get("type") == "ISBN_10":
            isbn10 = ident.get("identifier")
        elif ident.get("type") == "ISBN_13":
            isbn13 = ident.get("identifier")

    # Precio (si existe)
    price_amount = None
    price_currency = None
    list_price = sale.get("listPrice")
    if isinstance(list_price, dict):
        price_amount = list_price.get("amount")
        price_currency = list_price.get("currencyCode")

    return {
        "gb_id": item.get("id"),
        "gb_title": volume.get("title"),
        "gb_subtitle": volume.get("subtitle"),
        "gb_authors": "; ".join(volume.get("authors", [])) if volume.get("authors") else None,
        "gb_publisher": volume.get("publisher"),
        "gb_pub_date": volume.get("publishedDate"),
        "gb_language": volume.get("language"),
        "gb_categories": "; ".join(volume.get("categories", []))
        if volume.get("categories")
        else None,
        "gb_isbn10": isbn10,
        "gb_isbn13": isbn13,
        "gb_price_amount": price_amount,
        "gb_price_currency": price_currency,
        # Campos de enlace con Goodreads (opcional, útil después)
        "gr_title": goodreads_book.get("title"),
        "gr_author": goodreads_book.get("author"),
        "gr_rating": goodreads_book.get("rating"),
        "gr_ratings_count": goodreads_book.get("ratings_count"),
        "gr_book_url": goodreads_book.get("book_url"),
    }


def main():
    os.makedirs(LANDING_DIR, exist_ok=True)

    books = load_books_from_goodreads()
    api_key = _get_google_books_api_key()

    records = []

    print(f"[GOOGLE BOOKS] Procesando {len(books)} libros desde Goodreads...")
    for idx, book in enumerate(books, start=1):
        q = _build_query(book)
        print(f"[GOOGLE BOOKS] ({idx}/{len(books)}) Query: {q}")

        try:
            item = query_google_books(q, api_key)
        except Exception as e:
            print(f"[GOOGLE BOOKS] Error consultando API: {e}")
            continue

        if not item:
            print("[GOOGLE BOOKS] Sin resultados para este libro.")
            continue

        record = parse_google_book_item(item, book)
        records.append(record)

        # Pausa ligera por cortesía
        time.sleep(0.5)

    # Creamos DataFrame y guardamos CSV (UTF-8, separador ;)
    df = pd.DataFrame.from_records(records)
    df.to_csv(OUTPUT_CSV, sep=";", index=False, encoding="utf-8")

    print(f"[GOOGLE BOOKS] CSV guardado en: {OUTPUT_CSV}")
    print(f"[GOOGLE BOOKS] Registros finales: {len(df)}")


if __name__ == "__main__":
    main()
