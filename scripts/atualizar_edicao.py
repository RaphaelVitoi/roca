#!/usr/bin/env python3
"""Atualizador semanal do data/edicao.json para o Painel da Roça (stdlib pura)."""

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
EDITION_PATH = ROOT_DIR / "data" / "edicao.json"
BRT = timezone(timedelta(hours=-3))

USER_AGENT = "PainelDaRoca/2.0 (+https://raphaelvitoi.github.io/roca/)"
MAX_MERCADO = 5
MAX_JORNAL = 6

FEEDS = {
    "mercado": (
        '("milho" OR "mamão" OR "abacate" OR "CEASA") '
        '("Minas Gerais" OR "Conab" OR "preço") when:14d'
    ),
    "jornal": (
        '("agricultura familiar" OR "pequeno produtor") '
        '("Minas Gerais" OR "Emater" OR "Embrapa" OR "cisterna" OR "fruticultura" OR "cooperativa") when:30d'
    ),
    "clima": (
        '("El Niño" OR "La Niña" OR "INMET") "Minas Gerais" when:21d'
    ),
}

NOISE_WORDS = (
    "podcast",
    "vídeo ao vivo",
    "ao vivo:",
    "loteria",
    "horóscopo",
    "novela",
    "futebol",
    "bbb",
)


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
    normalized = re.sub(r"\s+", " ", no_tags).strip()
    return normalized


def normalize_key(text: str) -> str:
    low = clean_text(text).lower()
    low = re.sub(r"[^a-z0-9áéíóúâêôãõç ]+", "", low)
    return re.sub(r"\s+", " ", low).strip()[:90]


def split_title_and_source(raw_title: str, raw_source: str) -> tuple[str, str]:
    title = clean_text(raw_title)
    source = clean_text(raw_source)
    if " - " in title:
        head, tail = title.rsplit(" - ", 1)
        if len(head) >= 18 and 2 <= len(tail) <= 45:
            title = head.strip()
            if not source:
                source = tail.strip()
    return title, source or "Portal em português"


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


def fetch_rss_items(query: str, timeout: int = 12) -> list[dict]:
    url = build_rss_url(query)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
    except Exception as exc:
        print(f"[aviso] Falha ao consultar RSS ({query[:40]}...): {exc}", file=sys.stderr)
        return []

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        print(f"[aviso] XML inválido no RSS: {exc}", file=sys.stderr)
        return []

    items = []
    for node in root.findall(".//item"):
        raw_title = node.findtext("title") or ""
        raw_link = (node.findtext("link") or "").strip()
        raw_desc = node.findtext("description") or ""
        raw_pub = node.findtext("pubDate") or ""
        source_node = node.find("source")
        raw_source = source_node.text if source_node is not None and source_node.text else ""

        title, source = split_title_and_source(raw_title, raw_source)
        desc = clean_text(raw_desc)
        # O Google News costuma repetir o título + fonte na description; limpa duplicação simples.
        if desc.startswith(title):
            desc = desc[len(title):].lstrip(" -–—:·")
        if source and desc.endswith(source):
            desc = desc[: -len(source)].rstrip(" -–—:·")
        if len(desc) < 25:
            desc = f"Matéria publicada em português por {source} sobre o tema."

        if len(title) < 22 or not raw_link.startswith(("https://", "http://")):
            continue
        title_low = title.lower()
        if any(noise in title_low for noise in NOISE_WORDS):
            continue

        date_str, ts = format_pubdate(raw_pub)
        items.append(
            {
                "title": title,
                "source": source,
                "desc": desc[:320].rstrip(),
                "url": raw_link,
                "date": date_str,
                "ts": ts,
            }
        )

    items.sort(key=lambda x: x["ts"], reverse=True)
    return items


def classify_mercado_badge(title: str) -> tuple[str, str]:
    low = title.lower()
    if any(k in low for k in ("el niño", "el nino", "la niña", "la nina", "inmet", "chuva", "seca", "clima")):
        return "🌦️ Clima MG", "badge-warn"
    if "milho" in low:
        return "🌽 Milho", "badge-info"
    if any(k in low for k in ("mamão", "mamao", "abacate", "fruta", "ceasa")):
        return "🍈 Frutas / CEASA", "badge-ok"
    return "📈 Mercado MG", "badge-ok"


def classify_jornal_meta(title: str, desc: str) -> tuple[str, str, list[str], str]:
    text = f"{title} {desc}".lower()
    tags = ["brasil"]
    if any(k in text for k in ("cisterna", "água", "agua", "irrigação", "irrigacao", "gotejamento", "seca", "nascente")):
        tags.append("agua")
        return (
            "💧 Brasil • Água e Solo",
            "badge-info",
            tags,
            "Guardar água da chuva e proteger o solo com palhada segura a produção quando aperta o calor ou a seca.",
        )
    if any(k in text for k in ("mamão", "mamao", "abacate", "fruticultura", "fruta")):
        return (
            "🍈 Brasil • Frutas",
            "badge-ok",
            tags,
            "Em sítios menores, cuidar do ponto de colheita e da seleção da fruta ajuda a conseguir preço melhor na feira e no atacado.",
        )
    if "milho" in text:
        return (
            "🌽 Brasil • Milho",
            "badge-info",
            tags,
            "Aproveitar janelas de tempo certo para adubação e colheita evita perdas e melhora o rendimento do milho na propriedade.",
        )
    if any(k in text for k in ("cooperativa", "feira", "associação", "associacao", "venda direta")):
        return (
            "🤝 Brasil • Venda e União",
            "badge-ok",
            tags,
            "Somar volume com vizinhos ou vender direto em feiras locais fortalece o ganho do pequeno produtor.",
        )
    if any(k in text for k in ("emater", "mudas", "pronaf", "crédito", "credito", "embrapa")):
        return (
            "🌱 Minas / Brasil • Apoio",
            "badge-ok",
            tags,
            "Vale conferir no escritório da Emater-MG em Divinópolis se programas parecidos, mudas ou orientações técnicas estão disponíveis.",
        )
    return (
        "🌱 Brasil • Agricultura Familiar",
        "badge-ok",
        tags,
        "Soluções simples testadas por outros pequenos produtores costumam render bem quando adaptadas à rotina do sítio.",
    )


def merge_mercado(existing: list[dict], fresh: list[dict]) -> tuple[list[dict], int]:
    seen_titles = {normalize_key(item.get("title", "")) for item in existing}
    seen_urls = {item.get("url", "") for item in existing}
    added = []
    for item in fresh:
        tk = normalize_key(item["title"])
        if tk in seen_titles or item["url"] in seen_urls:
            continue
        badge, badge_cls = classify_mercado_badge(item["title"])
        added.append(
            {
                "badge": badge,
                "badgeClass": badge_cls,
                "meta": f"{item['date']} • {item['source']}",
                "title": item["title"],
                "summary": item["desc"],
                "url": item["url"],
                "lang": "pt",
            }
        )
        seen_titles.add(tk)
        seen_urls.add(item["url"])
        if len(added) >= 3:
            break

    if not added:
        return existing[:MAX_MERCADO], 0
    return (added + existing)[:MAX_MERCADO], len(added)


def make_slug(text: str) -> str:
    slug = normalize_key(text).replace(" ", "-")
    slug = re.sub(r"[^a-z0-9-]+", "", slug)[:32].strip("-")
    return slug or f"historia-{int(datetime.now(BRT).timestamp())}"


def merge_jornal(existing: list[dict], fresh: list[dict]) -> tuple[list[dict], int]:
    seen_titles = {normalize_key(item.get("title", "")) for item in existing}
    seen_urls = {item.get("url", "") for item in existing}
    added = []
    for item in fresh:
        tk = normalize_key(item["title"])
        if tk in seen_titles or item["url"] in seen_urls:
            continue
        badge, badge_cls, tags, takeaway = classify_jornal_meta(item["title"], item["desc"])
        added.append(
            {
                "id": f"rss-{make_slug(item['title'])}",
                "tags": tags,
                "badge": badge,
                "badgeClass": badge_cls,
                "date": f"{item['date']} • {item['source']}",
                "title": item["title"],
                "body": item["desc"],
                "details": [
                    f"Esta notícia foi selecionada automaticamente em {item['date']} a partir da fonte brasileira {item['source']}, com foco em práticas úteis para pequenos produtores.",
                    "Para conferir dados completos, datas locais e fotos, toque no botão da fonte original logo abaixo.",
                ],
                "takeaway": takeaway,
                "url": item["url"],
                "source_lang": "pt",
            }
        )
        seen_titles.add(tk)
        seen_urls.add(item["url"])
        if len(added) >= 2:
            break

    if not added:
        return existing[:MAX_JORNAL], 0

    # Preserva pelo menos 2 histórias "mundo" curadas no final se existirem, garantindo variedade.
    curated_world = [s for s in existing if "mundo" in (s.get("tags") or [])]
    others = [s for s in existing if "mundo" not in (s.get("tags") or [])]
    keep_world = curated_world[:2]
    slots_for_others = max(0, MAX_JORNAL - len(added) - len(keep_world))
    merged = (added + others[:slots_for_others] + keep_world)[:MAX_JORNAL]
    return merged, len(added)


def validate_edition(data: dict) -> None:
    for key in ("updated_at", "edicao_label", "enso", "mercado", "jornal"):
        if key not in data:
            raise ValueError(f"Campo obrigatório ausente em edicao.json: {key}")
    if not isinstance(data["mercado"], list) or not data["mercado"]:
        raise ValueError("mercado deve ser uma lista não vazia")
    if not isinstance(data["jornal"], list) or not data["jornal"]:
        raise ValueError("jornal deve ser uma lista não vazia")
    if not isinstance(data["enso"].get("steps"), list) or len(data["enso"]["steps"]) < 1:
        raise ValueError("enso.steps deve ser uma lista não vazia")


def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza data/edicao.json via RSS pt-BR.")
    parser.add_argument("--dry-run", action="store_true", help="Não grava no disco.")
    args = parser.parse_args()

    if not EDITION_PATH.exists():
        print(f"[erro] Arquivo base não encontrado: {EDITION_PATH}", file=sys.stderr)
        return 1

    edition = json.loads(EDITION_PATH.read_text(encoding="utf-8"))
    validate_edition(edition)

    mercado_fresh = fetch_rss_items(FEEDS["mercado"]) + fetch_rss_items(FEEDS["clima"])
    jornal_fresh = fetch_rss_items(FEEDS["jornal"])

    mercado_fresh.sort(key=lambda x: x["ts"], reverse=True)

    new_mercado, added_mercado = merge_mercado(edition["mercado"], mercado_fresh)
    new_jornal, added_jornal = merge_jornal(edition["jornal"], jornal_fresh)

    now_brt = datetime.now(BRT)
    changed = (added_mercado > 0) or (added_jornal > 0)

    if changed:
        edition["mercado"] = new_mercado
        edition["jornal"] = new_jornal
        edition["updated_at"] = now_brt.isoformat(timespec="seconds")
        edition["edicao_label"] = f"Semana de {now_brt.strftime('%d/%m/%Y')}"

    validate_edition(edition)

    print(
        f"[resumo] RSS obtidos: mercado/clima={len(mercado_fresh)}, jornal={len(jornal_fresh)} | "
        f"adicionados: mercado={added_mercado}, jornal={added_jornal} | "
        f"alterado={changed} | dry_run={args.dry_run}"
    )

    if args.dry_run:
        return 0

    if changed:
        EDITION_PATH.write_text(
            json.dumps(edition, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(f"[ok] Atualizado {EDITION_PATH} ({edition['edicao_label']})")
    else:
        print("[ok] Nenhuma notícia nova válida; edição atual preservada intacta.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
