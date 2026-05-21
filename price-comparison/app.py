from __future__ import annotations

import re
import os
from dataclasses import dataclass
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Iterable
from urllib.parse import quote_plus, urljoin, urlparse

import requests
from bs4 import BeautifulSoup
from flask import Flask, Response, abort, jsonify, render_template, request


app = Flask(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/125.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
    "Accept-Language": "en-IN,en;q=0.9",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

FLIPKART_HEADERS = {
    **HEADERS,
    "Referer": "https://www.flipkart.com/",
    "Connection": "keep-alive",
    "Upgrade-Insecure-Requests": "1",
    "Sec-Fetch-Dest": "document",
    "Sec-Fetch-Mode": "navigate",
    "Sec-Fetch-Site": "same-origin",
    "Sec-Fetch-User": "?1",
}


@dataclass
class ProductResult:
    store: str
    title: str
    price: int | None
    price_text: str
    rating: str
    url: str
    image_url: str

    def to_dict(self) -> dict:
        return {
            "store": self.store,
            "title": self.title,
            "price": self.price,
            "priceText": self.price_text,
            "rating": self.rating,
            "url": self.url,
            "imageUrl": self.image_url,
        }


def clean_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", value or "").strip()


def parse_price(value: str | None) -> int | None:
    if not value:
        return None

    digits = re.sub(r"[^\d]", "", value)
    return int(digits) if digits else None


def first_text(parent: BeautifulSoup, selectors: Iterable[str]) -> str:
    for selector in selectors:
        node = parent.select_one(selector)
        text = clean_text(node.get_text(" ", strip=True)) if node else ""
        if text:
            return text
    return ""


def first_attr(parent: BeautifulSoup, selectors: Iterable[str], attr: str) -> str:
    for selector in selectors:
        node = parent.select_one(selector)
        value = clean_text(node.get(attr)) if node else ""
        if value:
            return value
    return ""


def first_href(parent: BeautifulSoup, selectors: Iterable[str], base_url: str) -> str:
    for selector in selectors:
        node = parent.select_one(selector)
        href = node.get("href") if node else ""
        if href:
            return urljoin(base_url, href)
    return ""


def first_image(parent: BeautifulSoup, selectors: Iterable[str]) -> str:
    for selector in selectors:
        node = parent.select_one(selector)
        if not node:
            continue

        for attr in ("src", "data-src", "data-original"):
            value = clean_text(node.get(attr))
            if value:
                return value

        srcset = clean_text(node.get("srcset"))
        if srcset:
            return clean_text(srcset.split(",")[0].split(" ")[0])

    return ""


def first_mapping_value(mapping: dict[str, Any], keys: Iterable[str]) -> str:
    for key in keys:
        value = mapping.get(key)
        if value is not None:
            return clean_text(str(value))
    return ""


def product_list_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]

    if not isinstance(payload, dict):
        return []

    candidate_keys = (
        "results",
        "products",
        "data",
        "items",
        "search_results",
        "searchProduct",
    )

    for key in candidate_keys:
        value = payload.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
        if isinstance(value, dict):
            nested = product_list_from_payload(value)
            if nested:
                return nested

    return []


def fetch_html(url: str) -> str:
    response = requests.get(url, headers=HEADERS, timeout=12)
    response.raise_for_status()
    return response.text


def fetch_flipkart_html(query: str) -> str:
    encoded_query = quote_plus(query)
    search_urls = [
        f"https://www.flipkart.com/search?q={encoded_query}",
        f"https://www.flipkart.com/search?q={encoded_query}&otracker=search&marketplace=FLIPKART",
        f"https://www.flipkart.com/m/search?q={encoded_query}",
    ]

    errors = []
    with requests.Session() as session:
        try:
            session.get("https://www.flipkart.com/", headers=FLIPKART_HEADERS, timeout=(5, 12))
        except requests.RequestException as exc:
            errors.append(f"home page warmup failed: {exc}")

        for url in search_urls:
            try:
                response = session.get(url, headers=FLIPKART_HEADERS, timeout=(5, 18))
                if response.status_code in {401, 403, 429}:
                    errors.append(f"{response.status_code} blocked for {url}")
                    continue
                response.raise_for_status()
                if "captcha" in response.text.lower() or "access denied" in response.text.lower():
                    errors.append(f"bot protection page returned for {url}")
                    continue
                return response.text
            except requests.RequestException as exc:
                errors.append(f"{url}: {exc}")

    raise requests.RequestException(
        "Flipkart blocked or timed out for automated scraping. "
        + " | ".join(errors[-3:])
    )


def scrape_flipkart_api(query: str) -> ProductResult | None:
    api_key = clean_text(os.environ.get("FLIPKART_SCRAPER_API_KEY"))
    if not api_key:
        return None

    search_url = f"https://www.flipkart.com/search?q={quote_plus(query)}"
    response = requests.get(
        "https://api.scrapingdog.com/flipkart/search",
        params={"api_key": api_key, "url": search_url},
        timeout=20,
    )
    response.raise_for_status()
    payload = response.json()

    products = product_list_from_payload(payload)
    for product in products:
        title = first_mapping_value(product, ("title", "name", "product_title", "productName"))
        price_text = first_mapping_value(
            product,
            ("price", "price_text", "current_price", "sale_price", "selling_price", "final_price"),
        )
        product_url = first_mapping_value(
            product,
            ("url", "link", "product_url", "product_link", "productUrl", "productLink"),
        )

        if product_url.startswith("/"):
            product_url = urljoin("https://www.flipkart.com", product_url)

        if title and price_text and product_url:
            return ProductResult(
                store="Flipkart",
                title=title,
                price=parse_price(price_text),
                price_text=price_text,
                rating=first_mapping_value(product, ("rating", "ratings", "average_rating")),
                url=product_url,
                image_url=first_mapping_value(
                    product,
                    ("image", "image_url", "thumbnail", "thumbnail_url", "product_image", "imageUrl"),
                ),
            )

    return None


@app.get("/api/image")
def proxy_image():
    image_url = clean_text(request.args.get("url"))
    parsed = urlparse(image_url)
    allowed_hosts = (
        "m.media-amazon.com",
        "images-na.ssl-images-amazon.com",
        "rukminim2.flixcart.com",
        "rukminim1.flixcart.com",
        "img1a.flixcart.com",
    )

    if parsed.scheme not in {"http", "https"} or parsed.hostname not in allowed_hosts:
        abort(400)

    try:
        response = requests.get(image_url, headers=HEADERS, timeout=12)
        response.raise_for_status()
    except requests.RequestException:
        abort(502)

    content_type = response.headers.get("Content-Type", "image/jpeg")
    return Response(response.content, content_type=content_type)


def scrape_amazon(query: str) -> ProductResult | None:
    url = f"https://www.amazon.in/s?k={quote_plus(query)}"
    soup = BeautifulSoup(fetch_html(url), "html.parser")

    for item in soup.select('[data-component-type="s-search-result"]'):
        title = first_attr(item, ["h2[aria-label]", "a[aria-label]"], "aria-label")
        if not title:
            title = first_text(item, ["h2 span", ".a-size-medium.a-color-base.a-text-normal"])
        price_text = first_text(item, [".a-price .a-offscreen", ".a-price-whole"])
        product_url = first_href(item, ["h2 a", "a.a-link-normal.s-no-outline"], "https://www.amazon.in")

        if title and price_text and product_url:
            return ProductResult(
                store="Amazon",
                title=title,
                price=parse_price(price_text),
                price_text=price_text,
                rating=first_text(item, [".a-icon-alt"]),
                url=product_url,
                image_url=first_image(item, ["img.s-image", "img"]),
            )

    return None


def scrape_flipkart(query: str) -> ProductResult | None:
    api_result = scrape_flipkart_api(query)
    if api_result:
        return api_result

    soup = BeautifulSoup(fetch_flipkart_html(query), "html.parser")

    selectors = [
        "div[data-id]",
        "._1AtVbE",
    ]

    cards = []
    for selector in selectors:
        cards.extend(soup.select(selector))

    for item in cards:
        title = first_text(item, ["._4rR01T", ".s1Q9rs", ".IRpwTa", "a[title]", ".KzDlHZ", ".wjcEIp", ".WKTcLC"])
        price_text = first_text(item, ["._30jeq3", ".Nx9bqj", ".hl05eU .Nx9bqj"])
        product_url = first_href(item, ["a._1fQZEK", "a.s1Q9rs", "a.IRpwTa", "a.CGtC98", "a.VJA3rP", "a"], "https://www.flipkart.com")

        if title and price_text and product_url:
            return ProductResult(
                store="Flipkart",
                title=title,
                price=parse_price(price_text),
                price_text=price_text,
                rating=first_text(item, ["._3LWZlK", ".XQDdHH"]),
                url=product_url,
                image_url=first_image(item, ["img._396cs4", "img.DByuf4", "img"]),
            )

    return None


def fallback_flipkart_result(query: str) -> ProductResult:
    search_url = f"https://www.flipkart.com/search?q={quote_plus(query)}"
    return ProductResult(
        store="Flipkart",
        title=f"{query} on Flipkart",
        price=None,
        price_text="Price unavailable",
        rating="",
        url=search_url,
        image_url="/static/flipkart-product.avif",
    )


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/favicon.ico")
def favicon():
    return Response(status=204)


@app.get("/<page>")
def content_page(page: str):
    pages = {
        "login": {
            "title": "Login",
            "heading": "Login",
            "body": "Create a local account flow here when you are ready to save searches and watched products.",
        },
        "about": {
            "title": "About",
            "heading": "About DealPilot",
            "body": "DealPilot compares matching Amazon and Flipkart listings so shoppers can quickly spot the better current price.",
        },
        "contact": {
            "title": "Contact",
            "heading": "Contact",
            "body": "For support or feedback, add your contact form or email address on this page.",
        },
        "help": {
            "title": "Help",
            "heading": "Help",
            "body": "Search with a clear product name, then open the product image or listing link to view the item on the seller site.",
        },
    }

    if page not in pages:
        return render_template("page.html", title="Not Found", heading="Page not found", body="This page does not exist."), 404

    return render_template("page.html", **pages[page])


@app.get("/api/compare")
def compare():
    query = clean_text(request.args.get("q"))
    if not query:
        return jsonify({"error": "Enter a product name to compare."}), 400

    scrapers = [scrape_amazon, scrape_flipkart]
    results = []
    errors = []

    with ThreadPoolExecutor(max_workers=len(scrapers)) as executor:
        future_to_scraper = {executor.submit(scraper, query): scraper for scraper in scrapers}

        for future in as_completed(future_to_scraper):
            scraper = future_to_scraper[future]
            store_name = scraper.__name__.replace("scrape_", "").title()
            try:
                result = future.result()
                if result:
                    results.append(result)
                else:
                    errors.append(f"{store_name} did not return a matching product.")
            except requests.RequestException as exc:
                if store_name == "Flipkart" and not clean_text(os.environ.get("FLIPKART_SCRAPER_API_KEY")):
                    errors.append(
                        "Flipkart request failed because direct scraping is blocked. "
                        "Set FLIPKART_SCRAPER_API_KEY to use Flipkart data in the price comparison."
                    )
                else:
                    errors.append(f"{store_name} request failed: {exc}")
            except Exception as exc:  # Keeps the UI useful if a marketplace changes markup.
                errors.append(f"{store_name} parsing failed: {exc}")

    if not any(item.store == "Flipkart" for item in results):
        results.append(fallback_flipkart_result(query))

    results.sort(key=lambda item: (item.price is None, item.price or 0, item.store))

    if not results:
        return jsonify(
            {
                "query": query,
                "results": [],
                "errors": errors or ["No marketplace returned usable product data."],
            }
        )

    comparable = [item for item in results if item.price is not None]
    prices = [item.price for item in comparable]
    best_price = min(prices, default=None)
    highest_price = max(prices, default=None)

    return jsonify(
        {
            "query": query,
            "results": [
                {
                    **item.to_dict(),
                    "best": item.price == best_price if best_price is not None else False,
                    "saving": (
                        highest_price - item.price
                        if highest_price is not None and item.price is not None
                        else None
                    ),
                }
                for item in results
            ],
            "errors": errors,
        }
    )


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False)
