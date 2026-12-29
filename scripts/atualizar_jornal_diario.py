#!/usr/bin/env python3
"""Atualizador diário do data/jornal_diario.json para o Painel da Roça (stdlib pura).

Editorias: Agricultura, Política (interna e externa), Futebol, Geopolítica e Curiosidades.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DAILY_PATH = ROOT_DIR / "data" / "jornal_diario.json"
BRT = timezone(timedelta(hours=-3))

USER_AGENT = "PainelDaRoca/3.0 (+https://raphaelvitoi.github.io/roca/)"
ITEMS_PER_SECTION = 3

NOISE_WORDS = (
    "bbb",
    "big brother",
    "novela",
    "fofoca",
    "horóscopo",
    "horoscopo",
    "loteria",
    "mega-sena",
    "quina",
    "aposta",
    "bet ",
    "bets ",
    "palpite",
    "onde assistir",
    "escalação provável",
    "escalacao provavel",
    "ao vivo:",
    "vídeo ao vivo",
    "video ao vivo",
    "influenciador",
    "tiktok",
    "famosos",
    "celebridade",
    "podcast",
    "quiz",
    "processo seletivo",
    "concurso público",
    "concurso publico",
    "edital",
    "abre vagas",
    "com 2 vagas",
    "vagas abertas",
    "inscrições abertas",
    "inscricoes abertas",
)

TRUSTED_SOURCES = (
    "agência brasil",
    "agencia brasil",
    "agência minas",
    "agencia minas",
    "embrapa",
    "conab",
    "bbc",
    "g1",
    "ge",
    "globo rural",
    "canal rural",
    "compre rural",
    "folha",
    "estadão",
    "estadao",
    "valor",
    "uol",
    "cnn brasil",
    "dw",
    "reuters",
    "superinteressante",
    "national geographic",
    "o tempo",
    "estado de minas",
    "jovem pan",
    "poder360",
    "infomoney",
    "exame",
    "globo",
    "r7",
    "terra",
    "band",
)

SECTIONS_CONFIG = [
    {
        "id": "agricultura",
        "label": "Agricultura",
        "emoji": "🌾",
        "badge": "🌾 Agricultura",
        "badgeClass": "badge-ok",
        "queries": [
            {
                "q": '("agricultura" OR "safra" OR "agronegócio" OR "Embrapa" OR "Conab") ("Brasil" OR "Minas Gerais") when:2d',
                "scope": "Brasil",
                "target": 3,
            }
        ],
    },
    {
        "id": "politica",
        "label": "Política",
        "emoji": "🏛️",
        "badge": "🏛️ Política",
        "badgeClass": "badge-info",
        "queries": [
            {
                "q": '("Congresso" OR "Senado" OR "Câmara" OR "STF" OR "governo federal" OR "economia brasileira") Brasil when:2d',
                "scope": "Brasil",
                "target": 2,
            },
            {
                "q": '("política internacional" OR "eleições" OR "presidente" OR "EUA" OR "Europa" OR "América Latina") when:2d',
                "scope": "Exterior",
                "target": 1,
            },
        ],
    },
    {
        "id": "futebol",
        "label": "Futebol",
        "emoji": "⚽",
        "badge": "⚽ Futebol",
        "badgeClass": "badge-ok",
        "queries": [
            {
                "q": '("Brasileirão" OR "Seleção Brasileira" OR "Atlético-MG" OR "Cruzeiro" OR "futebol brasileiro") when:2d',
                "scope": "",
                "target": 3,
            }
        ],
    },
    {
        "id": "geopolitica",
        "label": "Geopolítica",
        "emoji": "🌍",
        "badge": "🌍 Geopolítica",
        "badgeClass": "badge-warn",
        "queries": [
            {
                "q": '("geopolítica" OR "ONU" OR "BRICS" OR "acordo comercial" OR "China EUA" OR "União Europeia" OR "guerra") when:3d',
                "scope": "Mundo",
                "target": 3,
            }
        ],
    },
    {
        "id": "curiosidades",
        "label": "Curiosidades",
        "emoji": "💡",
        "badge": "💡 Curiosidades",
        "badgeClass": "badge-info",
        "queries": [
            {
                "q": '("descoberta científica" OR "astronomia" OR "arqueologia" OR "natureza" OR "história do Brasil" OR "curiosidades") -fofoca -BBB -novela -famosos -concurso -edital -vagas when:7d',
                "scope": "",
                "target": 3,
            }
        ],
    },
]


def build_rss_url(query: str) -> str:
    params = urllib.parse.urlencode(
        {"q": query, "hl": "pt-BR", "gl": "BR", "ceid": "BR:pt-419"}
    )
    return f"https://news.google.com/rss/search?{params}"


def clean_text(raw: str) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    no_tags = re.sub(r"<[^>]+>", " ", unescaped)
    return re.sub(r"\s+", " ", no_tags).strip()


def normalize_key(text: str) -> str:
    low = clean_text(text).lower()
    low = re.sub(r"[^a-z0-9áéíóúâêôãõç ]+", "", low)
    return re.sub(r"\s+", " ", low).strip()[:95]


def make_slug(text: str) -> str:
    slug = normalize_key(text).replace(" ", "-")
    slug = re.sub(r"[^a-z0-9-]+", "", slug)[:32].strip("-")
    return slug or f"nota-{int(datetime.now(BRT).timestamp())}"


def split_title_and_source(raw_title: str, raw_source: str) -> tuple[str, str]:
    title = clean_text(raw_title)
    source = clean_text(raw_source)
    if " - " in title:
        head, tail = title.rsplit(" - ", 1)
        if len(head) >= 18 and 2 <= len(tail) <= 45:
            title = head.strip()
            if not source:
                source = tail.strip()
    return title, source or "Portal brasileiro"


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


def source_score(source: str) -> int:
    low = source.lower()
    if any(t in low for t in TRUSTED_SOURCES):
        return 10
    return 0


def is_noisy(title: str) -> bool:
    low = f" {title.lower()} "
    return any(w in low for w in NOISE_WORDS)


def fetch_rss_items(query: str, timeout: int = 12) -> list[dict]:
    url = build_rss_url(query)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
    except Exception as exc:
        print(f"[aviso] Falha RSS ({query[:45]}...): {exc}", file=sys.stderr)
        return []

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        print(f"[aviso] XML inválido: {exc}", file=sys.stderr)
        return []

    items = []
    return _dedupe_and_sort(root, items)


STOPWORDS = {
    "para", "com", "sobre", "apos", "após", "entre", "mais", "como", "pela", "pelo",
    "nova", "novo", "novas", "novos", "esta", "está", "será", "sera", "pode", "anos",
    "dias", "hoje", "diz", "veja", "abre", "tem", "dos", "das", "nos", "nas", "por",
    "que", "uma", "seu", "sua", "brasil", "mundo", "contra", "todo", "toda", "ainda",
}


def token_set(title: str) -> set[str]:
    words = re.findall(r"[a-zà-ÿ0-9]{4,}", title.lower())
    return {w for w in words if w not in STOPWORDS}


def is_similar_to_any(title: str, existing_sets: list[set[str]]) -> bool:
    cand = token_set(title)
    if len(cand) < 2:
        return False
    for ref in existing_sets:
        if not ref:
            continue
        inter = len(cand & ref)
        if inter >= 3 or (inter / min(len(cand), len(ref))) >= 0.6:
            return True
    return False


def _dedupe_and_sort(root: ET.Element, items: list[dict]) -> list[dict]:
    for node in root.findall(".//item"):
        raw_title = node.findtext("title") or ""
        raw_link = (node.findtext("link") or "").strip()
        raw_desc = node.findtext("description") or ""
        raw_pub = node.findtext("pubDate") or ""
        source_node = node.find("source")
        raw_source = source_node.text if source_node is not None and source_node.text else ""

        title, source = split_title_and_source(raw_title, raw_source)
        if len(title) < 22 or not raw_link.startswith(("https://", "http://")):
            continue
        if is_noisy(title):
            continue

        desc = clean_text(raw_desc)
        if desc.startswith(title):
            desc = desc[len(title):].lstrip(" -–—:·")
        if source and desc.endswith(source):
            desc = desc[: -len(source)].rstrip(" -–—:·")
        # Remove ruídos residuais de repetição de título.
        if len(desc) < 30 or normalize_key(desc)[:40] == normalize_key(title)[:40]:
            desc = ""

        date_str, ts = format_pubdate(raw_pub)
        items.append(
            {
                "title": title,
                "source": source,
                "desc": desc[:280].rstrip(),
                "url": raw_link,
                "date": date_str,
                "ts": ts,
                "score": source_score(source),
            }
        )

    # Ordena priorizando veículos confiáveis e recência (janelas de 6h para empatar bem).
    items.sort(key=lambda x: (x["score"], int(x["ts"] // 21600), x["ts"]), reverse=True)
    return items


def build_summary(item: dict, section_label: str) -> str:
    if item["desc"]:
        return item["desc"]
    return f"Destaque de {section_label} publicado por {item['source']}. Toque em “Ler na fonte” se quiser abrir a reportagem completa."


def load_previous() -> dict[str, list[dict]]:
    if not DAILY_PATH.exists():
        return {}
    try:
        raw = json.loads(DAILY_PATH.read_text(encoding="utf-8"))
        out: dict[str, list[dict]] = {}
        for sec in raw.get("sections", []):
            sid = sec.get("id")
            if sid and isinstance(sec.get("items"), list):
                out[sid] = sec["items"]
        return out
    except Exception:
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza data/jornal_diario.json.")
    parser.add_argument("--dry-run", action="store_true", help="Não grava no disco.")
    args = parser.parse_args()

    prev_map = load_previous()
    global_seen_titles: set[str] = set()
    global_seen_urls: set[str] = set()
    global_token_sets: list[set[str]] = []

    sections_out = []
    total_fresh = 0

    for cfg in SECTIONS_CONFIG:
        picked: list[dict] = []
        pool_fallback: list[dict] = []
        section_sources: dict[str, int] = {}

        for qcfg in cfg["queries"]:
            fetched = fetch_rss_items(qcfg["q"])
            scope = qcfg["scope"]
            target = qcfg["target"]
            taken_here = 0
            for item in fetched:
                tk = normalize_key(item["title"])
                if tk in global_seen_titles or item["url"] in global_seen_urls:
                    continue
                if is_similar_to_any(item["title"], global_token_sets):
                    continue
                candidate = {
                    "id": f"{cfg['id']}-{make_slug(item['title'])}",
                    "title": item["title"],
                    "summary": build_summary(item, cfg["label"]),
                    "source": item["source"],
                    "date": item["date"],
                    "scope": scope,
                    "url": item["url"],
                }
                src_key = item["source"].lower()
                if taken_here < target and len(picked) < ITEMS_PER_SECTION and section_sources.get(src_key, 0) < 1:
                    picked.append(candidate)
                    global_seen_titles.add(tk)
                    global_seen_urls.add(item["url"])
                    global_token_sets.append(token_set(item["title"]))
                    section_sources[src_key] = section_sources.get(src_key, 0) + 1
                    taken_here += 1
                    total_fresh += 1
                else:
                    pool_fallback.append((tk, candidate))

        # Completa preferindo variedade se ainda faltar algum item na editoria.
        for tk, candidate in pool_fallback:
            if len(picked) >= ITEMS_PER_SECTION:
                break
            if tk in global_seen_titles or candidate["url"] in global_seen_urls:
                continue
            if is_similar_to_any(candidate["title"], global_token_sets):
                continue
            picked.append(candidate)
            global_seen_titles.add(tk)
            global_seen_urls.add(candidate["url"])
            global_token_sets.append(token_set(candidate["title"]))
            total_fresh += 1

        # Completa com itens da edição anterior se algum RSS falhar.
        for prev_item in prev_map.get(cfg["id"], []):
            if len(picked) >= ITEMS_PER_SECTION:
                break
            tk = normalize_key(prev_item.get("title", ""))
            url = prev_item.get("url", "")
            if tk in global_seen_titles or url in global_seen_urls:
                continue
            picked.append(prev_item)
            global_seen_titles.add(tk)
            global_seen_urls.add(url)

        sections_out.append(
            {
                "id": cfg["id"],
                "label": cfg["label"],
                "emoji": cfg["emoji"],
                "badge": cfg["badge"],
                "badgeClass": cfg["badgeClass"],
                "items": picked[:ITEMS_PER_SECTION],
            }
        )

    now_brt = datetime.now(BRT)
    payload = {
        "updated_at": now_brt.isoformat(timespec="seconds"),
        "date_label": now_brt.strftime("%d/%m/%Y"),
        "time_label": now_brt.strftime("%H:%M"),
        "sections": sections_out,
    }

    counts = ", ".join(f"{s['id']}={len(s['items'])}" for s in sections_out)
    print(f"[resumo] Jornal do Dia: total_fresh={total_fresh} | {counts} | dry_run={args.dry_run}")

    if any(len(s["items"]) == 0 for s in sections_out):
        print("[erro] Uma ou mais editorias ficaram vazias.", file=sys.stderr)
        return 1

    if args.dry_run:
        return 0

    DAILY_PATH.parent.mkdir(parents=True, exist_ok=True)
    DAILY_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[ok] Gravado {DAILY_PATH} ({payload['date_label']} {payload['time_label']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
