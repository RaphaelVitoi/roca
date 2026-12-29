#!/usr/bin/env python3
"""Atualizador semanal do data/edicao.json para o Painel da Roça (stdlib pura).

Regras editoriais:
- Usa feeds diretos com lide real (Globo Rural, Canal Rural, Compre Rural, Agência Brasil).
- NUNCA gera texto-padrão em `body` ou `details` (itens vindos de RSS ficam com `details: []`).
- Protege histórias curadas (`"curated": true`) para evitar erosão do acervo de MG/Embrapa.
- Mantém foco temático no perfil do sítio (MG, milho, mamão, abacate, fruticultura, cisterna, irrigação).
"""

from __future__ import annotations

import argparse
import gzip
import html
import json
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
EDITION_PATH = ROOT_DIR / "data" / "edicao.json"
BRT = timezone(timedelta(hours=-3))

USER_AGENT = "Mozilla/5.0 (compatible; PainelDaRoca/4.0; +https://raphaelvitoi.github.io/roca/)"
MAX_MERCADO = 4
MAX_JORNAL = 6
MAX_DYNAMIC_JORNAL = 2

DIRECT_FEEDS = [
    ("Globo Rural", "https://globorural.globo.com/rss/globorural/"),
    ("Canal Rural", "https://www.canalrural.com.br/feed/"),
    ("Compre Rural", "https://www.comprerural.com/feed/"),
    ("Agência Brasil", "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml"),
]

PROFILE_MERCADO_KEYWORDS = (
    "milho", "mamao", "abacate", "fruta", "fruticultura", "conab", "ceasa",
    "minas gerais", "safra", "chuva", "seca", "el nino", "la nina", "inmet", "irrigacao",
)

PROFILE_JORNAL_KEYWORDS = (
    "agricultura familiar", "pequeno produtor", "pequenos produtores", "emater", "embrapa",
    "cisterna", "gotejamento", "irrigacao", "mamao", "abacate", "fruticultura",
    "milho verde", "minas gerais", "pronaf", "agroecologia", "hortifruti", "nascente",
)

OFF_PROFILE_WORDS = (
    "santa catarina", "maca", "macas", "uva", "vinicola", "vinho", "soja",
    "boi gordo", "suino", "frango", "recuperacao judicial", "endividamento",
    "camarao", "salmao", "tilapia", "algodao", "celulose", "trigo",
)


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def clean_html_text(raw: str) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    no_blocks = re.sub(r"<(script|style|figure)[^>]*>.*?</\1>", " ", unescaped, flags=re.IGNORECASE | re.DOTALL)
    no_tags = re.sub(r"<[^>]+>", " ", no_blocks)
    return re.sub(r"\s+", " ", no_tags).strip()


def trim_lead(text: str, max_len: int = 230) -> str:
    clean = (text or "").strip()
    if len(clean) <= max_len:
        return clean
    chunk = clean[:max_len]
    last_dot = max(chunk.rfind(". "), chunk.rfind("! "), chunk.rfind("? "))
    if last_dot >= int(max_len * 0.55):
        return chunk[: last_dot + 1].strip()
    last_space = chunk.rfind(" ")
    if last_space > 40:
        return chunk[:last_space].rstrip(" ,;:-–—") + "..."
    return chunk.rstrip() + "..."


def normalize_key(text: str) -> str:
    low = strip_accents(clean_html_text(text)).lower()
    low = re.sub(r"[^a-z0-9 ]+", "", low)
    return re.sub(r"\s+", " ", low).strip()[:95]


def make_slug(text: str) -> str:
    slug = normalize_key(text).replace(" ", "-")
    slug = re.sub(r"[^a-z0-9-]+", "", slug)[:32].strip("-")
    return slug or f"nota-{int(datetime.now(BRT).timestamp())}"


def format_pubdate(raw_date: str) -> tuple[str, float]:
    if not raw_date:
        return datetime.now(BRT).strftime("%d/%m/%Y"), 0.0
    try:
        dt = parsedate_to_datetime(raw_date)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_brt = dt.astimezone(BRT)
        return dt_brt.strftime("%d/%m/%Y"), dt.timestamp()
    except Exception:
        return datetime.now(BRT).strftime("%d/%m/%Y"), 0.0


def fetch_direct_items(source_name: str, url: str, timeout: int = 10) -> list[dict]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            if resp.headers.get("Content-Encoding", "").lower() == "gzip" or data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
    except Exception as exc:
        print(f"[aviso] Falha RSS {source_name}: {exc}", file=sys.stderr)
        return []

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        print(f"[aviso] XML inválido em {source_name}: {exc}", file=sys.stderr)
        return []

    items = []
    for node in root.findall(".//item")[:50]:
        title = clean_html_text(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        raw_desc = node.findtext("description") or ""
        raw_pub = node.findtext("pubDate") or ""
        if len(title) < 22 or not link.startswith(("https://", "http://")):
            continue

        lead = clean_html_text(re.sub(r"<(img|figure|figcaption)[^>]*>.*?</\1>|<img\b[^>]*>", "\n", html.unescape(raw_desc), flags=re.IGNORECASE | re.DOTALL))
        lead = re.sub(r"\s*O post\b.*$", "", lead, flags=re.IGNORECASE).strip()
        lead = re.sub(r"^(Foto|Crédito|Vídeo|Imagem)\s*:[^.]*\.\s*", "", lead, flags=re.IGNORECASE).strip()
        if lead.lower().startswith(title.lower()):
            lead = lead[len(title):].lstrip(" -–—:·.")
        if len(lead) < 40:
            continue  # Sem lide real -> não entra no semanal

        date_str, ts = format_pubdate(raw_pub)
        items.append(
            {
                "title": title,
                "source": source_name,
                "lead": trim_lead(lead),
                "url": link,
                "date": date_str,
                "ts": ts,
            }
        )
    items.sort(key=lambda x: x["ts"], reverse=True)
    return items


def classify_mercado_badge(text_norm: str) -> tuple[str, str]:
    if any(k in text_norm for k in ("el nino", "la nina", "inmet", "chuva", "seca")):
        return "🌦️ Clima MG", "badge-warn"
    if "milho" in text_norm:
        return "🌽 Milho", "badge-info"
    if any(k in text_norm for k in ("mamao", "abacate", "fruta", "fruticultura", "ceasa")):
        return "🍈 Frutas / CEASA", "badge-ok"
    return "📈 Safra / Mercado", "badge-ok"


def classify_jornal_meta(text_norm: str) -> tuple[str, str, list[str], str]:
    tags = ["brasil"]
    if any(k in text_norm for k in ("cisterna", "agua", "irrigacao", "gotejamento", "nascente")):
        tags.append("agua")
        return (
            "💧 Brasil • Água e Solo",
            "badge-info",
            tags,
            "Guardar água da chuva e cobrir o solo com palhada protege a raiz tanto no calor quanto no aguaceiro.",
        )
    if any(k in text_norm for k in ("mamao", "abacate", "fruticultura", "fruta")):
        return (
            "🍈 Brasil • Frutas",
            "badge-ok",
            tags,
            "Cuidar do ponto de colheita e da seleção da fruta ajuda a conseguir preço melhor na feira e no atacado.",
        )
    if "milho" in text_norm:
        return (
            "🌽 Brasil • Milho",
            "badge-info",
            tags,
            "Aproveitar janelas de tempo certo para adubação e colheita evita perdas e melhora o rendimento do milho.",
        )
    return (
        "🌱 Minas / Brasil • Apoio",
        "badge-ok",
        tags,
        "Vale conferir no escritório da Emater-MG em Divinópolis se programas parecidos, mudas ou orientações técnicas estão disponíveis.",
    )


def token_set_simple(text: str) -> set[str]:
    norm = strip_accents(clean_html_text(text)).lower()
    stop = {"com", "por", "dos", "das", "uma", "nao", "que", "nos", "nas", "para", "mais", "diz", "brasil", "safra", "ano", "anos", "sobre", "apos", "entre"}
    return {t for t in re.findall(r"[a-z0-9]{3,}", norm) if t not in stop}


def merge_mercado(existing: list[dict], all_items: list[dict]) -> tuple[list[dict], int]:
    seen_titles = {normalize_key(i.get("title", "")) for i in existing}
    seen_urls = {i.get("url", "") for i in existing}
    seen_tokens = [token_set_simple(i.get("title", "")) for i in existing]
    foreign_words = ("ucrania", "argentina", "paraguai", "eua", "estados unidos", "china", "europa", "franca", "alemanha", "russia", "india", "australia", "us$")
    br_words = ("brasil", "brasileir", "minas", "divinopolis", "conab", "ceasa", "ibge", "embrapa", "emater", "bndes", "plano safra", "pronaf", "r$")
    fresh = []
    for item in all_items:
        norm = strip_accents(item["title"] + " " + item["lead"]).lower()
        if not any(k in norm for k in PROFILE_MERCADO_KEYWORDS):
            continue
        if any(w in norm for w in ("recuperacao judicial", "endividamento", "boi gordo", "bovinos", "gado", "nelore", "pecuarista", "chifres", "cana-de-acucar", "acucar", "cacau")):
            continue
        if any(fw in norm for fw in foreign_words) and not any(bw in norm for bw in br_words):
            continue
        tk = normalize_key(item["title"])
        if tk in seen_titles or item["url"] in seen_urls:
            continue
        tset = token_set_simple(item["title"])
        if any(len(tset & ref) >= 3 for ref in seen_tokens if ref):
            continue
        badge, cls = classify_mercado_badge(norm)
        fresh.append(
            {
                "badge": badge,
                "badgeClass": cls,
                "meta": f"{item['date']} • {item['source']}",
                "title": item["title"],
                "summary": item["lead"],
                "url": item["url"],
                "lang": "pt",
            }
        )
        seen_titles.add(tk)
        seen_urls.add(item["url"])
        seen_tokens.append(tset)
        if len(fresh) >= 2:
            break

    if not fresh:
        return existing[:MAX_MERCADO], 0
    return (fresh + existing)[:MAX_MERCADO], len(fresh)


def merge_jornal(existing: list[dict], all_items: list[dict]) -> tuple[list[dict], int]:
    curated = [s for s in existing if s.get("curated") is True]
    prev_dynamic = [s for s in existing if s.get("curated") is not True]

    seen_titles = {normalize_key(i.get("title", "")) for i in curated + prev_dynamic}
    seen_urls = {i.get("url", "") for i in curated + prev_dynamic}

    fresh = []
    for item in all_items:
        norm = strip_accents(item["title"] + " " + item["lead"]).lower()
        if not any(k in norm for k in PROFILE_JORNAL_KEYWORDS):
            continue
        if any(w in norm for w in OFF_PROFILE_WORDS):
            continue
        tk = normalize_key(item["title"])
        if tk in seen_titles or item["url"] in seen_urls:
            continue
        badge, cls, tags, takeaway = classify_jornal_meta(norm)
        fresh.append(
            {
                "id": f"rss-{make_slug(item['title'])}",
                "curated": False,
                "tags": tags,
                "badge": badge,
                "badgeClass": cls,
                "date": f"{item['date']} • {item['source']}",
                "title": item["title"],
                "body": item["lead"],
                "details": [],  # Sem texto automático inventado — botão "Ler mais aqui" só aparece se houver details reais
                "takeaway": takeaway,
                "url": item["url"],
                "source_lang": "pt",
            }
        )
        seen_titles.add(tk)
        seen_urls.add(item["url"])
        if len(fresh) >= MAX_DYNAMIC_JORNAL:
            break

    dynamic_pool = (fresh + prev_dynamic)[:MAX_DYNAMIC_JORNAL]
    curated_slots = MAX_JORNAL - len(dynamic_pool)
    # Garante presença equilibrada de histórias curadas de MG/Brasil + Mundo
    curated_br = [s for s in curated if "brasil" in (s.get("tags") or [])]
    curated_world = [s for s in curated if "mundo" in (s.get("tags") or [])]
    keep_br = curated_br[: max(2, curated_slots - 2)]
    keep_world = curated_world[: max(0, curated_slots - len(keep_br))]
    chosen_curated = keep_br + keep_world
    if len(chosen_curated) < curated_slots:
        chosen_ids = {s["id"] for s in chosen_curated}
        for s in curated:
            if len(chosen_curated) >= curated_slots:
                break
            if s["id"] not in chosen_ids:
                chosen_curated.append(s)

    return (dynamic_pool + chosen_curated)[:MAX_JORNAL], len(fresh)


def validate_edition(data: dict) -> None:
    for key in ("updated_at", "edicao_label", "enso", "mercado", "jornal"):
        if key not in data:
            raise ValueError(f"Campo obrigatório ausente: {key}")
    if not data["mercado"] or not data["jornal"]:
        raise ValueError("mercado e jornal não podem estar vazios")


def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza data/edicao.json com feeds diretos e proteção do acervo curado.")
    parser.add_argument("--dry-run", action="store_true", help="Não grava no disco.")
    args = parser.parse_args()

    if not EDITION_PATH.exists():
        print(f"[erro] Arquivo base não encontrado: {EDITION_PATH}", file=sys.stderr)
        return 1

    edition = json.loads(EDITION_PATH.read_text(encoding="utf-8"))
    validate_edition(edition)

    all_items: list[dict] = []
    for name, url in DIRECT_FEEDS:
        all_items.extend(fetch_direct_items(name, url))
    all_items.sort(key=lambda x: x["ts"], reverse=True)

    new_mercado, added_mercado = merge_mercado(edition["mercado"], all_items)
    new_jornal, added_jornal = merge_jornal(edition["jornal"], all_items)

    now_brt = datetime.now(BRT)
    changed = (added_mercado > 0) or (added_jornal > 0)

    if changed:
        edition["mercado"] = new_mercado
        edition["jornal"] = new_jornal
        edition["updated_at"] = now_brt.isoformat(timespec="seconds")
        edition["edicao_label"] = f"Semana de {now_brt.strftime('%d/%m/%Y')}"

    validate_edition(edition)
    print(
        f"[resumo] Feeds diretos={len(all_items)} | adicionados: mercado={added_mercado}, jornal={added_jornal} "
        f"| curados_preservados={sum(1 for s in new_jornal if s.get('curated'))} | alterado={changed} | dry_run={args.dry_run}"
    )

    if args.dry_run:
        return 0

    if changed:
        EDITION_PATH.write_text(
            json.dumps(edition, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"[ok] Atualizado {EDITION_PATH}")
    else:
        print("[ok] Nenhuma novidade dentro do perfil do sítio; acervo curado preservado.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
