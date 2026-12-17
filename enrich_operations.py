#!/usr/bin/env python3
"""
Fetch real images and article text from ArmyInform source_url entries in data/operations.json.
Saves local images to assets/ops/ and enriches data/operations.json with:
- local_image
- gallery (up to 3 photos)
- excerpt (3-4 sentences from the article body)
- full_text_preview (main paragraphs for the dossier drawer)
"""

import json
import re
import struct
from pathlib import Path
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
DATA_PATH = ROOT / "data" / "operations.json"
OPS_DIR = ROOT / "assets" / "ops"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "uk-UA,uk;q=0.9,en;q=0.8",
}

SKIP_IMG_SUBSTRINGS = (
    "data:image",
    "logo",
    "icon",
    "avatar",
    "favicon",
    ".svg",
    "150x150",
    "300x",
    "400x300",
    "placeholder",
)

GARBAGE_TEXT_MARKERS = (
    "соціального супроводу військових",
    "єдиних підходів до формування державної політики",
)


def get_image_dimensions(data: bytes) -> tuple[int, int] | None:
    """Best-effort pure-Python dimension parser for PNG, JPEG, WEBP."""
    if len(data) < 30:
        return None
    # PNG
    if data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR":
        w, h = struct.unpack(">II", data[16:24])
        return w, h
    # WEBP
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8 " and len(data) >= 30:
            w = struct.unpack("<H", data[26:28])[0] & 0x3FFF
            h = struct.unpack("<H", data[28:30])[0] & 0x3FFF
            return w, h
        if chunk == b"VP8L" and len(data) >= 25:
            b0, b1, b2, b3 = data[21:25]
            w = 1 + (((b1 & 0x3F) << 8) | b0)
            h = 1 + (((b3 & 0xF) << 10) | (b2 << 2) | ((b1 & 0xC0) >> 6))
            return w, h
        if chunk == b"VP8X" and len(data) >= 30:
            w = 1 + int.from_bytes(data[24:27], "little")
            h = 1 + int.from_bytes(data[27:30], "little")
            return w, h
    # JPEG
    if data[:2] == b"\xff\xd8":
        idx = 2
        while idx + 9 < len(data):
            if data[idx] != 0xFF:
                idx += 1
                continue
            marker = data[idx + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[idx + 5 : idx + 9])
                return w, h
            if marker in (0xD8, 0xD9, 0x01) or (0xD0 <= marker <= 0xD7):
                idx += 2
            else:
                if idx + 4 > len(data):
                    break
                seg_len = struct.unpack(">H", data[idx + 2 : idx + 4])[0]
                if seg_len < 2:
                    break
                idx += 2 + seg_len
    return None


def guess_ext(url: str, content_type: str | None) -> str:
    path = urlparse(url).path.lower()
    for ext in (".jpg", ".jpeg", ".png", ".webp"):
        if path.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    if content_type:
        ct = content_type.lower()
        if "webp" in ct:
            return ".webp"
        if "png" in ct:
            return ".png"
    return ".jpg"


def split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?…])\s+(?=[А-ЯІЇЄҐA-Z«\"])", text.strip())
    return [p.strip() for p in parts if len(p.strip()) > 15]


def clean_paragraphs(soup: BeautifulSoup) -> list[str]:
    container = soup.select_one(".single-content")
    if not container:
        return []
    paragraphs: list[str] = []
    for p in container.find_all("p"):
        txt = re.sub(r"\s+", " ", p.get_text(" ", strip=True)).strip()
        if not txt or len(txt) < 25:
            continue
        low = txt.lower()
        if low.startswith("читайте також") or low.startswith("як повідомляла арміяinform"):
            continue
        if txt not in paragraphs:
            paragraphs.append(txt)
    return paragraphs


def extract_image_candidates(soup: BeautifulSoup, base_url: str) -> list[tuple[str, str]]:
    candidates: list[tuple[str, str]] = []
    seen_urls: set[str] = set()

    og = soup.find("meta", property="og:image")
    if og and og.get("content"):
        u = og["content"].strip()
        if u and not any(s in u.lower() for s in SKIP_IMG_SUBSTRINGS):
            full = urljoin(base_url, u)
            seen_urls.add(full)
            candidates.append((full, ""))

    sc = soup.select_one(".single-content")
    if sc:
        for img in sc.find_all("img"):
            raw = (img.get("src") or img.get("data-src") or img.get("data-lazy-src") or "").strip()
            if not raw or any(s in raw.lower() for s in SKIP_IMG_SUBSTRINGS):
                continue
            w_attr = img.get("width")
            if w_attr and str(w_attr).isdigit() and int(w_attr) < 500:
                continue
            full = urljoin(base_url, raw)
            if full in seen_urls:
                continue
            seen_urls.add(full)
            alt = (img.get("alt") or "").strip()
            candidates.append((full, alt))

    return candidates


def download_image(client: httpx.Client, url: str) -> tuple[bytes, str] | None:
    try:
        resp = client.get(url, timeout=20.0)
        resp.raise_for_status()
        data = resp.content
        if len(data) < 12_000:
            return None
        dims = get_image_dimensions(data)
        if dims and dims[0] < 500:
            return None
        ext = guess_ext(url, resp.headers.get("content-type"))
        return data, ext
    except Exception as exc:
        print(f"  [warn] failed image {url}: {exc}")
        return None


def main() -> None:
    OPS_DIR.mkdir(parents=True, exist_ok=True)
    payload = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    items = payload.get("items", [])

    with httpx.Client(headers=HEADERS, follow_redirects=True) as client:
        for idx, item in enumerate(items, start=1):
            url = item.get("source_url")
            if not url:
                continue
            prefix = f"op-{idx:02d}"
            print(f"[{idx:02d}/{len(items)}] Fetching {url}")
            try:
                resp = client.get(url, timeout=20.0)
                resp.raise_for_status()
            except Exception as exc:
                print(f"  [error] failed page: {exc}")
                continue

            soup = BeautifulSoup(resp.text, "html.parser")

            # 1. Images
            candidates = extract_image_candidates(soup, url)
            gallery: list[dict[str, str]] = []
            for img_url, alt in candidates:
                if len(gallery) >= 3:
                    break
                dl = download_image(client, img_url)
                if not dl:
                    continue
                data, ext = dl
                slot = len(gallery) + 1
                filename = f"{prefix}{ext}" if slot == 1 else f"{prefix}-{slot}{ext}"
                out_path = OPS_DIR / filename
                out_path.write_bytes(data)
                rel_path = f"./assets/ops/{filename}"
                gallery.append({
                    "src": rel_path,
                    "alt": alt or item.get("title_uk", ""),
                })

            if gallery:
                item["local_image"] = gallery[0]["src"]
                item["gallery"] = gallery
                print(f"  saved {len(gallery)} image(s), main={item['local_image']}")
            else:
                item["local_image"] = None
                item["gallery"] = []
                print("  [warn] no qualifying images found")

            # 2. Text enrichment
            paragraphs = clean_paragraphs(soup)
            if paragraphs:
                all_sentences: list[str] = []
                for p in paragraphs[:5]:
                    all_sentences.extend(split_sentences(p))
                excerpt_sentences = all_sentences[:4] if len(all_sentences) >= 3 else all_sentences
                item["excerpt"] = " ".join(excerpt_sentences) if excerpt_sentences else paragraphs[0]
                item["full_text_preview"] = paragraphs[:8]

                # Replace broken/boilerplate summary_uk or evidence_quote if present
                old_sum = (item.get("summary_uk") or "").lower()
                if any(m in old_sum for m in GARBAGE_TEXT_MARKERS) or "відсутні" in old_sum or "технічний" in old_sum or "дублює" in old_sum:
                    item["summary_uk"] = " ".join(all_sentences[:2]) if all_sentences else paragraphs[0]

                old_quote = (item.get("evidence_quote") or "").lower()
                if any(m in old_quote for m in GARBAGE_TEXT_MARKERS) or not item.get("evidence_quote"):
                    quoted = None
                    for p in paragraphs:
                        m = re.search(r"«([^»]{25,220})»", p)
                        if m:
                            quoted = m.group(1)
                            break
                    item["evidence_quote"] = quoted or (all_sentences[0] if all_sentences else paragraphs[0])

                # Clean broken key_facts if they only had the boilerplate
                facts = item.get("key_facts") or []
                cleaned_facts = [f for f in facts if not any(m in f.lower() for m in GARBAGE_TEXT_MARKERS)]
                if not cleaned_facts and len(all_sentences) >= 2:
                    cleaned_facts = all_sentences[:3]
                item["key_facts"] = cleaned_facts

    DATA_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("Done! Updated data/operations.json")


if __name__ == "__main__":
    main()
