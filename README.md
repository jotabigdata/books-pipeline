
# Mini-pipeline de libros (Goodreads + Google Books)

## 1. Descripción breve

Proyecto de ejemplo para el RA1 de Big Data: construcción de un mini-pipeline
`Extracción → Enriquecimiento → Integración` sobre datos de libros obtenidos desde
Goodreads (scraping) y Google Books API.

## 2. Cómo ejecutar

```bash
python -m venv .venv
source .venv/bin/activate  # en Windows: .venv\Scripts\activate
pip install -r requirements.txt

# 1) Scraping Goodreads
python src/scrape_goodreads.py

# 2) Enriquecimiento Google Books
python src/enrich_googlebooks.py

# 3) Integración y generación de Parquet + métricas
python src/integrate_pipeline.py
