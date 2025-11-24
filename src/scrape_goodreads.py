"""
scrape_goodreads.py

Bloque / Ejercicio 1:
Scrapea resultados de búsqueda de Goodreads y genera landing/goodreads_books.json

- Entrada: ninguna (llamada HTTP a Goodreads).
- Salida: JSON con una lista de libros (>=10-15 registros).

IMPORTANTE: Goodreads cambia el HTML de vez en cuando.
Los selectores CSS de abajo pueden necesitar ajuste.
"""

import json
import time
import os
from typing import List, Dict

import requests
from bs4 import BeautifulSoup

# URL base de búsqueda en Goodreads (ejemplo: "data science")
SEARCH_QUERY = "data science"
GOODREADS_SEARCH_URL = "https://www.goodreads.com/search"

# Cabecera con User-Agent "realista" para ser más educados con el sitio
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0 Safari/537.36"
    )
}

# Número mínimo y máximo de libros que queremos scrapear
MIN_BOOKS = 12
MAX_BOOKS = 20

# Ruta de salida (según estructura del proyecto)
LANDING_DIR = os.path.join(os.path.dirname(__file__), "..", "landing")
OUTPUT_JSON = os.path.join(LANDING_DIR, "goodreads_books.json")


def fetch_search_page(query: str, page: int = 1) -> str:
    """
    Descarga el HTML de una página de resultados de Goodreads.

    :param query: texto de búsqueda (ej. "data science")
    :param page: número de página (1, 2, 3, ...)
    :return: HTML en texto
    """
    params = {"q": query, "page": page, "search_type": "books"}
    resp = requests.get(GOODREADS_SEARCH_URL, params=params, headers=HEADERS, timeout=15)
    resp.raise_for_status()
    return resp.text


def parse_books_from_html(html: str) -> List[Dict]:
    """
    Extrae los datos de libros desde el HTML de búsqueda.

    NOTA: la estructura real puede variar; estos selectores
    son un ejemplo. Es posible que tengas que inspeccionar el
    HTML con las herramientas de desarrollador del navegador
    y ajustar las clases/nodos.

    :param html: HTML de la página
    :return: lista de diccionarios libro
    """
    soup = BeautifulSoup(html, "lxml")

    books = []

    # Ejemplo típico en Goodreads: filas en una tabla con clase 'tableList'
    results_table = soup.find("table", class_="tableList")
    if not results_table:
        return books

    for row in results_table.find_all("tr"):
        # Título
        title_link = row.find("a", class_="bookTitle")
        title = title_link.get_text(strip=True) if title_link else None
        book_url = (
            "https://www.goodreads.com" + title_link["href"]
            if title_link and title_link.has_attr("href")
            else None
        )

        # Autor principal
        author_link = row.find("a", class_="authorName")
        author = author_link.get_text(strip=True) if author_link else None

        # Rating medio
        avg_rating_span = row.find("span", class_="minirating")
        # Ejemplo de texto: "3.98 avg rating — 12,345 ratings"
        rating = None
        ratings_count = None
        if avg_rating_span:
            text = avg_rating_span.get_text(strip=True)
            # Hacemos un parseo "rápido" sin volvernos locos
            # Buscamos el primer número como rating y el siguiente como count
            # En la práctica se puede usar regex.
            import re

            rating_match = re.search(r"([0-9]\.[0-9]+)", text)
            count_match = re.search(r"([0-9][0-9,]*)\s+ratings", text)
            if rating_match:
                rating = float(rating_match.group(1))
            if count_match:
                ratings_count = int(count_match.group(1).replace(",", ""))

        # ISBNs: normalmente NO aparecen en la lista, habría que ir al detalle.
        # Para mantener razonable el scraping (y no abusar), aquí dejamos None
        # y los completaremos con Google Books.
        isbn10 = None
        isbn13 = None

        books.append(
            {
                "title": title,
                "author": author,
                "rating": rating,
                "ratings_count": ratings_count,
                "book_url": book_url,
                "isbn10": isbn10,
                "isbn13": isbn13,
                "source": "goodreads",
            }
        )

    return books


def scrape_goodreads(query: str) -> List[Dict]:
    """
    Orquesta el scraping sobre varias páginas de resultados
    hasta llegar al número mínimo de libros deseado.
    """
    all_books: List[Dict] = []
    page = 1

    while len(all_books) < MIN_BOOKS and page <= 5:  # límite de seguridad de 5 páginas
        print(f"[GOODREADS] Descargando página {page}...")
        html = fetch_search_page(query, page=page)
        books = parse_books_from_html(html)

        if not books:
            # Si no hay resultados, dejamos de avanzar
            print("[GOODREADS] No se encontraron libros en esta página. Cortando.")
            break

        all_books.extend(books)

        # Respetar pausas para no castigar el sitio
        time.sleep(1.0)
        page += 1

    # Recortamos a MAX_BOOKS por si hemos pasado
    return all_books[:MAX_BOOKS]


def main():
    # Nos aseguramos de que la carpeta landing existe
    os.makedirs(LANDING_DIR, exist_ok=True)

    print(f"[GOODREADS] Iniciando scraping para query='{SEARCH_QUERY}'...")
    books = scrape_goodreads(SEARCH_QUERY)
    print(f"[GOODREADS] Libros extraídos: {len(books)}")

    # Guardamos JSON en landing/goodreads_books.json
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(books, f, ensure_ascii=False, indent=2)

    print(f"[GOODREADS] JSON guardado en: {OUTPUT_JSON}")


if __name__ == "__main__":
    main()
