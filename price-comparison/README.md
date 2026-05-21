# Price Compare

A small Flask website that searches Amazon India and Flipkart for a product name, extracts the first matching listing, and compares prices.

## Run

```powershell
cd price-comparison
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`.

Search for a product name on the home page. The browser calls `/api/compare?q=...`, the Flask app scrapes marketplace search pages, and the page marks the lowest returned price.

## Notes

Marketplace pages change often and may block automated requests. Amazon may return data directly from this app, but Flipkart commonly blocks direct scraping. To enable the optional Flipkart scraper API path, set `FLIPKART_SCRAPER_API_KEY` before starting Flask.

Use this project for learning, keep request volume low, and follow each site's terms and robots rules before using scraped data beyond personal testing.
