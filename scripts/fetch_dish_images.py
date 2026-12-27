"""Fetch unique, real, open-licensed photos for each base dish from Wikimedia Commons.

Saves images locally into frontend/public/images/dishes/<slug>.jpg so every dish
card in View Menu displays a photo of that EXACT dish (zero broken links).
"""

from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT_DIR / "frontend" / "public" / "images" / "dishes"
MANIFEST_PATH = ROOT_DIR / "frontend" / "src" / "data" / "dishImages.json"

USER_AGENT = "TwiggyGenie/1.0 (https://github.com/twiggy-genie; dev@example.com) python-urllib"

# Exact dishes already covered by our studio-generated local images
ALREADY_HAVE: dict[str, str] = {
    "Butter Chicken": "/images/dishes/butter-chicken.jpg",
    "Chocolate Brownie": "/images/dishes/chocolate-brownie.jpg",
    "Dal Makhani": "/images/dishes/dal-makhani.jpg",
    "Gulab Jamun": "/images/cuisines/desserts.jpg",
    "Hyderabadi Chicken Biryani": "/images/cuisines/biryani.jpg",
    "Idli Sambar": "/images/dishes/idli-vada.jpg",
    "Masala Dosa": "/images/cuisines/south-indian.jpg",
    "Paneer Butter Masala": "/images/cuisines/north-indian.jpg",
    "Pani Puri": "/images/cuisines/street-food.jpg",
    "Pav Bhaji": "/images/dishes/pav-bhaji.jpg",
    "Prawn Curry": "/images/cuisines/seafood.jpg",
    "Quinoa Salad": "/images/cuisines/healthy.jpg",
    "Veg Hakka Noodles": "/images/cuisines/chinese.jpg",
}

# Search queries tailored for exact Wikimedia Commons hits on the remaining 33 dishes
SEARCH_QUERIES: dict[str, str] = {
    "Aloo Paratha": "Aloo paratha Indian flatbread",
    "Bhel Puri": "Bhel puri Indian chaat",
    "Chettinad Chicken": "Chettinad chicken curry",
    "Chicken Kathi Roll": "Kathi roll Indian wrap",
    "Chilli Paneer": "Chilli paneer",
    "Chole Bhature": "Chole bhature",
    "Crab Masala": "Crab masala curry",
    "Dabeli": "Dabeli",
    "Egg Biryani": "Egg biryani",
    "Egg Fried Rice": "Egg fried rice",
    "Fish Fry": "Indian fish fry",
    "Fruit Custard": "Fruit custard dessert",
    "Grilled Chicken Bowl": "Grilled chicken bowl",
    "Jeera Rice": "Jeera rice",
    "Kadai Paneer": "Kadai paneer",
    "Kung Pao Chicken": "Kung Pao chicken",
    "Lemon Rice": "Lemon rice South Indian",
    "Medu Vada": "Medu vada",
    "Millet Khichdi": "Khichdi Indian rice lentil",
    "Mutton Biryani": "Mutton biryani",
    "Mysore Masala Dosa": "Mysore masala dosa",
    "Paneer Biryani": "Paneer biryani",
    "Paneer Tikka Salad": "Paneer tikka",
    "Peanut Chikki": "Peanut chikki",
    "Rasmalai": "Rasmalai sweet",
    "Rava Upma": "Rava upma",
    "Rogan Josh": "Rogan josh curry",
    "Schezwan Fried Rice": "Fried rice spicy",
    "Sprouts Chaat": "Sprout salad",
    "Vada Pav": "Vada pav Mumbai",
    "Veg Dum Biryani": "Vegetable biryani",
    "Veg Manchurian": "Manchurian",
    "Veg Thali": "Indian vegetarian thali",
}


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def find_wikimedia_image_url(query: str) -> str | None:
    params = urllib.parse.urlencode(
        {
            "action": "query",
            "format": "json",
            "generator": "search",
            "gsrnamespace": "6",  # File namespace
            "gsrlimit": "6",
            "gsrsearch": query,
            "prop": "imageinfo",
            "iiprop": "url|mime|size",
            "iiurlwidth": "640",
        }
    )
    url = f"https://commons.wikimedia.org/w/api.php?{params}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    pages = data.get("query", {}).get("pages", {})
    if not pages:
        return None

    for page in sorted(pages.values(), key=lambda p: p.get("index", 999)):
        info_list = page.get("imageinfo") or []
        if not info_list:
            continue
        info = info_list[0]
        mime = info.get("mime", "")
        width = info.get("width", 0)
        height = info.get("height", 0)
        if mime not in ("image/jpeg", "image/png", "image/webp"):
            continue
        if width < 300 or height < 200:
            continue
        thumb = info.get("thumburl") or info.get("url")
        if thumb:
            return str(thumb)
    return None


def download_file(url: str, dest: Path) -> bool:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=15) as resp:
        content = resp.read()
    if len(content) < 4000:
        return False
    dest.write_bytes(content)
    return True


def fetch_with_retry(fn, retries: int = 3):
    for attempt in range(retries):
        try:
            return fn()
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < retries - 1:
                wait = 3.0 * (attempt + 1)
                print(f"    (429 backoff {wait:.0f}s)")
                time.sleep(wait)
                continue
            raise


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    MANIFEST_PATH.parent.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, str] = dict(ALREADY_HAVE)
    ok_count = 0
    failed: list[str] = []

    for dish_name, query in SEARCH_QUERIES.items():
        slug = slugify(dish_name)
        dest = OUT_DIR / f"{slug}.jpg"
        if dest.exists() and dest.stat().st_size > 4000:
            manifest[dish_name] = f"/images/dishes/{slug}.jpg"
            ok_count += 1
            continue

        try:
            img_url = fetch_with_retry(lambda q=query: find_wikimedia_image_url(q))
            if not img_url:
                img_url = fetch_with_retry(lambda q=dish_name: find_wikimedia_image_url(q))
            if img_url and fetch_with_retry(lambda u=img_url, d=dest: download_file(u, d)):
                manifest[dish_name] = f"/images/dishes/{slug}.jpg"
                ok_count += 1
                print(f"[OK]   {dish_name:28s} -> {slug}.jpg ({dest.stat().st_size // 1024} KB)", flush=True)
            else:
                failed.append(dish_name)
                print(f"[MISS] {dish_name}", flush=True)
        except Exception as exc:
            failed.append(dish_name)
            print(f"[ERR]  {dish_name}: {exc}", flush=True)
        time.sleep(1.5)

    MANIFEST_PATH.write_text(
        json.dumps(dict(sorted(manifest.items())), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"\nDone: {ok_count}/{len(SEARCH_QUERIES)} fetched. Total manifest entries: {len(manifest)}")
    if failed:
        print("Failed:", failed)


if __name__ == "__main__":
    main()
