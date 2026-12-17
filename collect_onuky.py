#!/usr/bin/env python3
"""
Автоматический сборщик открытых публикаций о батальоне «Онуки Адольфівни» (66 ОМБр)
с тега АрміяInform с извлечением фактов через Gemini API (strict JSON, без галлюцинаций).

Выходные файлы:
  - data/operations.json — структурированная база публикаций (с дедупликацией по URL)
  - research.md          — готовый Markdown-файл для сайта и промптов в Antigravity
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("onuky-collector")

TAG_URL = "https://armyinform.com.ua/tag/onuky-adolfivny/"
ARTICLE_URL_RE = re.compile(r"^https://armyinform\.com\.ua/\d{4}/\d{2}/\d{2}/[^/?#]+/?$")
USER_AGENT = (
    "Mozilla/5.0 (compatible; OnukyArchiveBot/1.0; +https://armyinform.com.ua/)"
)
DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")

SYSTEM_PROMPT = """Ты — строгий OSINT-архивариус. Тебе передают текст ОДНОЙ статьи с официального сайта АрміяInform.
Твоя задача — извлечь структурированные факты СТРОГО из переданного текста статьи.

КРИТИЧЕСКИЕ ПРАВИЛА:
1. Ничего не додумывай, не используй внешние знания и не добавляй факты, которых нет в тексте статьи.
2. Если какого-то поля нет в тексте (например, не указан населённый пункт или название операции) — верни null (или пустой список []).
3. Поле `evidence_quote` должно быть КОРОТКОЙ ДОСЛОВНОЙ цитатой из текста статьи (на языке оригинала, без перефразирования).
4. Все описания (`summary_uk`, `title_uk`) пиши на украинском языке, опираясь только на факты из статьи.
5. Не выдумывай потери, даты, фамилии, координаты или позывные, если их нет в тексте."""


UnitRole = Literal[
    "піхота",
    "БПЛА",
    "міномети",
    "артилерія",
    "НРК",
    "штурмова операція",
    "історія та символіка",
    "інше",
]


class ExtractedArticle(BaseModel):
    title_uk: str = Field(description="Заголовок публикации на украинском языке (как в статье).")
    published_date: str | None = Field(
        default=None,
        description="Дата публикации в формате YYYY-MM-DD (если видна в тексте или URL).",
    )
    operation_name: str | None = Field(
        default=None,
        description="Название операции (например, 'Вівальді'), только если прямо названо в статье.",
    )
    direction: str | None = Field(
        default=None,
        description="Направление (например, 'Лиманський напрямок'), только если упомянуто.",
    )
    locations: list[str] = Field(
        default_factory=list,
        description="Населённые пункты или ориентиры (например, 'Шандриголове', 'Чорний Жеребець').",
    )
    unit_roles: list[UnitRole] = Field(
        default_factory=list,
        description="Задействованные направления работы подразделения из статьи.",
    )
    key_facts: list[str] = Field(
        default_factory=list,
        description="От 1 до 4 коротких конкретных фактов строго из статьи (без воды и пафоса).",
    )
    summary_uk: str = Field(
        description="Краткая нейтральная выжимка (1–2 предложения на украинском) строго по тексту."
    )
    evidence_quote: str = Field(
        description="Одна короткая дословная цитата из статьи, подтверждающая главный факт."
    )
    is_notable_milestone: bool = Field(
        default=False,
        description="true, если это крупный эпизод: освобождение н.п., именованная операция или история названия/шеврона.",
    )


def fetch_html(client: httpx.Client, url: str) -> str:
    resp = client.get(url, follow_redirects=True, timeout=25.0)
    resp.raise_for_status()
    return resp.text


def discover_article_urls(client: httpx.Client, max_pages: int = 5) -> list[str]:
    """Обходит страницы тега АрміяInform (включая пагинацию /page/2/, ...)."""
    found: dict[str, None] = {}

    for page in range(1, max_pages + 1):
        url = TAG_URL if page == 1 else f"{TAG_URL}page/{page}/"
        try:
            html = fetch_html(client, url)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code == 404:
                log.info("Пагинация закончилась на странице %d (404).", page)
                break
            raise

        soup = BeautifulSoup(html, "html.parser")
        page_links = 0
        for a in soup.find_all("a", href=True):
            href = urljoin(url, a["href"]).split("#")[0].split("?")[0]
            if ARTICLE_URL_RE.match(href):
                if href not in found:
                    found[href] = None
                    page_links += 1

        log.info("Страница %d: найдено %d новых ссылок (всего %d).", page, page_links, len(found))
        if page_links == 0:
            break
        time.sleep(0.8)

    return list(found.keys())


def infer_date_from_url(url: str) -> str | None:
    parts = urlparse(url).path.strip("/").split("/")
    if len(parts) >= 3 and all(p.isdigit() for p in parts[:3]):
        return f"{parts[0]}-{parts[1]}-{parts[2]}"
    return None


def extract_clean_article(html: str, url: str) -> dict[str, str | None]:
    """Извлекает заголовок, дату и чистый текст статьи."""
    soup = BeautifulSoup(html, "html.parser")

    # Заголовок
    h1 = soup.find("h1")
    title = h1.get_text(" ", strip=True) if h1 else None

    # Дата из <time datetime="..."> или из meta
    pub_date = None
    time_tag = soup.find("time", attrs={"datetime": True})
    if time_tag and time_tag.get("datetime"):
        pub_date = time_tag["datetime"][:10]
    if not pub_date:
        meta_date = soup.find("meta", attrs={"property": "article:published_time"})
        if meta_date and meta_date.get("content"):
            pub_date = meta_date["content"][:10]
    if not pub_date:
        pub_date = infer_date_from_url(url)

    # Текст статьи: удаляем шум (скрипты, навигацию, футер, cookie-баннеры)
    for tag in soup.select("script, style, noscript, nav, footer, header, aside, form"):
        tag.decompose()

    container = (
        soup.find("article")
        or soup.find("main")
        or soup.select_one(".entry-content, .article-content, .post-content")
        or soup.body
    )
    paragraphs = []
    if container:
        for el in container.find_all(["p", "h2", "h3", "li"]):
            txt = el.get_text(" ", strip=True)
            if len(txt) >= 25:
                paragraphs.append(txt)

    body_text = "\n".join(paragraphs)
    # Ограничим длину, чтобы не переплачивать за токены на очень длинных репортажах
    body_text = body_text[:18000]

    return {
        "title": title,
        "published_date": pub_date,
        "text": body_text,
    }


def structure_with_gemini(
    gemini_client: genai.Client,
    url: str,
    title: str | None,
    pub_date: str | None,
    text: str,
) -> ExtractedArticle:
    prompt = (
        f"URL: {url}\n"
        f"Заголовок со страницы: {title or 'не указан'}\n"
        f"Дата со страницы/URL: {pub_date or 'не указана'}\n\n"
        f"ТЕКСТ СТАТЬИ:\n{text}"
    )

    response = gemini_client.models.generate_content(
        model=DEFAULT_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            temperature=0.0,
            response_mime_type="application/json",
            response_schema=ExtractedArticle,
        ),
    )

    parsed = json.loads(response.text)
    result = ExtractedArticle.model_validate(parsed)
    # Страховка: если LLM не заполнила дату, подставляем дату со страницы/URL
    if not result.published_date and pub_date:
        result.published_date = pub_date
    return result


def load_existing(json_path: Path) -> dict[str, dict]:
    if not json_path.exists():
        return {}
    raw = json.loads(json_path.read_text(encoding="utf-8"))
    items = raw.get("items", []) if isinstance(raw, dict) else raw
    return {item["source_url"]: item for item in items if "source_url" in item}


def render_markdown(items: list[dict], updated_at: str) -> str:
    lines: list[str] = [
        "# OSINT-архів: «Онуки Адольфівни» (2-й мехбат 66 ОМБр)",
        "",
        f"> Автоматично зібрано з тегу АрміяInform: {TAG_URL}  ",
        f"> Останнє оновлення (UTC): `{updated_at}`  ",
        f"> Всього матеріалів: **{len(items)}**  ",
        "> Ліцензія джерела: CC BY 4.0 — при публікації на сайті обов’язкове пряме посилання на `armyinform.com.ua`.",
        "",
    ]

    milestones = [i for i in items if i.get("is_notable_milestone")]
    if milestones:
        lines.extend(["## Ключові епізоди та історія підрозділу", ""])
        for item in milestones:
            date = item.get("published_date") or "без дати"
            title = item.get("title_uk", "")
            url = item["source_url"]
            op = f" · Операція «{item['operation_name']}»" if item.get("operation_name") else ""
            lines.append(f"### {date} — [{title}]({url}){op}")
            if item.get("direction") or item.get("locations"):
                loc_parts = []
                if item.get("direction"):
                    loc_parts.append(item["direction"])
                if item.get("locations"):
                    loc_parts.append(", ".join(item["locations"]))
                lines.append(f"- **Локація:** {' / '.join(loc_parts)}")
            if item.get("unit_roles"):
                lines.append(f"- **Напрямки роботи:** {', '.join(item['unit_roles'])}")
            lines.append(f"- **Суть:** {item.get('summary_uk', '')}")
            if item.get("evidence_quote"):
                lines.append(f"- **Цитата з джерела:** «{item['evidence_quote']}»")
            lines.append("")

    lines.extend(["## Повна хронологія публікацій", ""])
    for item in items:
        date = item.get("published_date") or "без дати"
        title = item.get("title_uk", "")
        url = item["source_url"]
        roles = f" _({', '.join(item['unit_roles'])})_" if item.get("unit_roles") else ""
        lines.append(f"- **{date}** — [{title}]({url}){roles}  ")
        lines.append(f"  {item.get('summary_uk', '')}")

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Сбор публикаций об «Онуках Адольфівни» с АрміяInform.")
    parser.add_argument("--json-out", type=Path, default=Path("data/operations.json"))
    parser.add_argument("--md-out", type=Path, default=Path("research.md"))
    parser.add_argument("--max-pages", type=int, default=5, help="Максимум страниц пагинации тега.")
    parser.add_argument("--limit", type=int, default=0, help="Ограничить число новых статей за запуск (0 = без лимита).")
    args = parser.parse_args()

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise SystemExit("Ошибка: не задана переменная окружения GEMINI_API_KEY.")

    existing = load_existing(args.json_out)
    log.info("В кэше уже %d публикаций.", len(existing))

    gemini_client = genai.Client(api_key=api_key)
    new_count = 0

    with httpx.Client(headers={"User-Agent": USER_AGENT}) as http:
        urls = discover_article_urls(http, max_pages=args.max_pages)
        new_urls = [u for u in urls if u not in existing]
        log.info("Новых публикаций к обработке: %d", len(new_urls))

        if args.limit > 0:
            new_urls = new_urls[: args.limit]

        for idx, url in enumerate(new_urls, start=1):
            log.info("[%d/%d] Обработка: %s", idx, len(new_urls), url)
            try:
                html = fetch_html(http, url)
                article = extract_clean_article(html, url)
                text = article["text"] or ""
                if len(text) < 120:
                    log.warning("Слишком короткий текст (%d симв.), пропуск: %s", len(text), url)
                    continue

                structured = structure_with_gemini(
                    gemini_client=gemini_client,
                    url=url,
                    title=article["title"],
                    pub_date=article["published_date"],
                    text=text,
                )

                record = structured.model_dump()
                record["source_url"] = url
                record["source_site"] = "armyinform.com.ua"
                record["content_sha256"] = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
                existing[url] = record
                new_count += 1
                time.sleep(1.0)
            except Exception as exc:
                log.error("Не удалось обработать %s: %s", url, exc)

    items_sorted = sorted(
        existing.values(),
        key=lambda x: (x.get("published_date") or "0000-00-00", x.get("source_url", "")),
        reverse=True,
    )
    updated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "unit": "2-й механізований батальйон 66 ОМБр «Онуки Адольфівни»",
        "source_tag": TAG_URL,
        "updated_at": updated_at,
        "total_items": len(items_sorted),
        "items": items_sorted,
    }
    args.json_out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    args.md_out.parent.mkdir(parents=True, exist_ok=True)
    args.md_out.write_text(render_markdown(items_sorted, updated_at), encoding="utf-8")

    log.info(
        "Готово! Добавлено новых: %d, всего в архиве: %d. Сохранено в %s и %s.",
        new_count,
        len(items_sorted),
        args.json_out,
        args.md_out,
    )


if __name__ == "__main__":
    main()