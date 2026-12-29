#!/usr/bin/env python3
"""Atualizador diário do data/jornal_diario.json para o Painel da Roça (stdlib pura).

Usa RSS diretos de veículos brasileiros com lide real em pt-BR, deduplicação com
siglas normalizadas (ONU, EUA, STF, MG, PF, CBF...) e filtro de tom para leitura leve.
"""

from __future__ import annotations

import argparse
import gzip
import html
import json
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DAILY_PATH = ROOT_DIR / "data" / "jornal_diario.json"
BRT = timezone(timedelta(hours=-3))

USER_AGENT = "Mozilla/5.0 (compatible; PainelDaRoca/4.0; +https://raphaelvitoi.github.io/roca/)"
ITEMS_PER_SECTION = 3
MAX_LEAD_LEN = 230

# Ruído editorial e clickbait
NOISE_WORDS = (
    "bbb", "big brother", "novela", "fofoca", "horoscopo", "loteria", "mega-sena",
    "quina", "aposta", " bet ", " bets ", "palpite", "onde assistir", "escalacao provavel",
    "ao vivo:", "video ao vivo", "influenciador", "tiktok", "famosos", "celebridade",
    "podcast", "quiz", "processo seletivo", "concurso publico", "edital",
    "abre vagas", "vagas abertas", "inscricoes abertas", "promocao", "cupom",
    "bolao", "resumo do capitulo", "quem sai",
)

# Filtro de tom: evita manchetes criminais/violentas pesadas na abertura da manhã
HEAVY_TONE_WORDS = (
    "ameaca de morte", "ameacas de morte", "ameaca contra", "ameacas contra",
    "acionou a pf", "aciona pf", "acionou pf", "assassinat", "homicid",
    "estupro", "chacina", "latrocinio", "feminicidio", "suicidio", "sequestro",
    "tiroteio", "abuso sexual", "pedofilia", "tortura", "esquartej",
    "baleado", "morto a tiros", "morta a tiros", "preso por matar", "corpo encontrado",
    "cadaver", "execucao", "linchamento", "faccao criminosa", "massacre",
)

STOPWORDS = {
    "com", "por", "dos", "das", "uma", "uns", "umas", "nao", "que", "nos", "nas",
    "seu", "sua", "seus", "suas", "sao", "foi", "vai", "ter", "sem", "mas", "nem",
    "ate", "ele", "ela", "eles", "elas", "aos", "pelo", "pela", "pelos", "pelas",
    "sobre", "apos", "como", "mais", "menos", "entre", "para", "diz", "tem", "ser",
    "ver", "dia", "ano", "anos", "dias", "hoje", "veja", "abre", "nova", "novo",
    "novas", "novos", "esta", "este", "essa", "esse", "sera", "pode", "ainda",
    "muito", "muita", "todo", "toda", "todos", "todas", "contra", "brasil", "mundo",
    "fazer", "feito", "agora", "antes", "depois", "durante", "segundo", "afirma",
}

SHORT_ACRONYMS = {"mg", "pf", "sp", "rj", "ue", "bc", "pt", "pl", "df", "rs", "ba", "pr", "sc", "go", "mt", "ms"}

# Feeds diretos que entregam lide real em <description>
SECTIONS_CONFIG = [
    {
        "id": "agricultura",
        "label": "Agricultura",
        "emoji": "🌾",
        "badge": "🌾 Agricultura",
        "badgeClass": "badge-ok",
        "sources": [
            {"name": "Globo Rural", "url": "https://globorural.globo.com/rss/globorural/", "scope": "Brasil", "target": 1},
            {"name": "Canal Rural", "url": "https://www.canalrural.com.br/feed/", "scope": "Brasil", "target": 1},
            {"name": "Compre Rural", "url": "https://www.comprerural.com/feed/", "scope": "Brasil", "target": 1},
        ],
    },
    {
        "id": "politica",
        "label": "Política",
        "emoji": "🏛️",
        "badge": "🏛️ Política",
        "badgeClass": "badge-info",
        "sources": [
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/politica/feed.xml", "scope": "Brasil", "target": 1},
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml", "scope": "Brasil", "target": 1},
            {"name": "G1 Política", "url": "https://g1.globo.com/rss/g1/politica/", "scope": "Brasil", "target": 0},
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/internacional/feed.xml", "scope": "Exterior", "target": 1},
            {"name": "BBC News Brasil", "url": "https://feeds.bbci.co.uk/portuguese/rss.xml", "scope": "Exterior", "target": 0},
        ],
    },
    {
        "id": "futebol",
        "label": "Futebol",
        "emoji": "⚽",
        "badge": "⚽ Futebol",
        "badgeClass": "badge-ok",
        "sources": [
            {"name": "ge", "url": "https://ge.globo.com/rss/ge/futebol/", "scope": "", "target": 2},
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/esportes/feed.xml", "scope": "", "target": 1},
        ],
    },
    {
        "id": "geopolitica",
        "label": "Geopolítica",
        "emoji": "🌍",
        "badge": "🌍 Geopolítica",
        "badgeClass": "badge-warn",
        "sources": [
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/internacional/feed.xml", "scope": "Mundo", "target": 1},
            {"name": "G1 Mundo", "url": "https://g1.globo.com/rss/g1/mundo/", "scope": "Mundo", "target": 1},
            {"name": "BBC News Brasil", "url": "https://feeds.bbci.co.uk/portuguese/rss.xml", "scope": "Mundo", "target": 1},
        ],
    },
    {
        "id": "curiosidades",
        "label": "Curiosidades",
        "emoji": "💡",
        "badge": "💡 Curiosidades",
        "badgeClass": "badge-info",
        "sources": [
            {"name": "G1 Natureza", "url": "https://g1.globo.com/rss/g1/natureza/", "scope": "", "target": 1},
            {"name": "G1 Ciência e Saúde", "url": "https://g1.globo.com/rss/g1/ciencia-e-saude/", "scope": "", "target": 1},
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/pesquisa-e-inovacao/feed.xml", "scope": "", "target": 1},
        ],
    },
]


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def clean_html_text(raw: str) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    # Remove scripts, styles e figuras inteiras antes de limpar tags restantes
    no_blocks = re.sub(r"<(script|style|figure)[^>]*>.*?</\1>", " ", unescaped, flags=re.IGNORECASE | re.DOTALL)
    no_tags = re.sub(r"<[^>]+>", " ", no_blocks)
    return re.sub(r"\s+", " ", no_tags).strip()


def trim_lead(text: str, max_len: int = MAX_LEAD_LEN) -> str:
    clean = (text or "").strip()
    if not clean:
        return ""
    if len(clean) <= max_len:
        return clean
    chunk = clean[:max_len]
    # Prefere cortar no fim de frase se estiver depois de 55% do limite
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


def token_set(text: str) -> set[str]:
    norm = strip_accents(clean_html_text(text)).lower()
    raw_tokens = re.findall(r"[a-z0-9]{2,}", norm)
    out = set()
    for tok in raw_tokens:
        if len(tok) >= 3 and tok not in STOPWORDS:
            out.add(tok)
        elif len(tok) == 2 and tok in SHORT_ACRONYMS:
            out.add(tok)
    return out


def is_similar_to_any(text: str, existing_sets: list[set[str]]) -> bool:
    cand = token_set(text)
    if len(cand) < 2:
        return False
    for ref in existing_sets:
        if not ref:
            continue
        inter = cand & ref
        n_inter = len(inter)
        if n_inter >= 4:
            return True
        if n_inter >= 3 and (n_inter / min(len(cand), len(ref))) >= 0.35:
            return True
        if n_inter >= 2 and (n_inter / min(len(cand), len(ref))) >= 0.55:
            return True
    return False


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


def is_blocked(title: str, desc: str) -> bool:
    low = f" {strip_accents(title + ' ' + desc).lower()} "
    if any(w in low for w in NOISE_WORDS):
        return True
    if any(w in low for w in HEAVY_TONE_WORDS):
        return True
    return False


def extract_clean_lead(title: str, raw_desc: str, source_name: str) -> str:
    desc = clean_html_text(raw_desc)
    if not desc:
        return ""
    # Remove rodapé padrão de RSS WordPress ("O post ... apareceu primeiro em ...")
    desc = re.sub(r"\s*O post\b.*$", "", desc, flags=re.IGNORECASE).strip()
    # Remove legendas/lixo comuns no início de RSS da Globo (ex.: "Foto: ...")
    desc = re.sub(r"^(Foto|Crédito|Vídeo|Imagem)\s*:[^.]*\.\s*", "", desc, flags=re.IGNORECASE).strip()
    # Se começar repetindo o título exatamente, remove
    if desc.lower().startswith(title.lower()):
        desc = desc[len(title):].lstrip(" -–—:·.")
    # Descarta lides de minuto-a-minuto de jogo ("Aos 43 min do 2º tempo...")
    if re.match(r"^Aos\s+\d+\s+min", desc, flags=re.IGNORECASE):
        return ""
    # Descarta se for idêntico ao título ou muito curto
    if len(desc) < 35:
        return ""
    if normalize_key(desc)[:45] == normalize_key(title)[:45] and len(desc) < len(title) + 25:
        return ""
    if source_name and desc.endswith(source_name):
        desc = desc[: -len(source_name)].rstrip(" -–—:·")
    return trim_lead(desc)


def fetch_direct_feed(source_name: str, url: str, timeout: int = 10) -> list[dict]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            if resp.headers.get("Content-Encoding", "").lower() == "gzip" or data[:2] == b"\x1f\x8b":
                data = gzip.decompress(data)
    except Exception as exc:
        print(f"[aviso] Falha RSS direto {source_name} ({url}): {exc}", file=sys.stderr)
        return []

    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        print(f"[aviso] XML inválido em {source_name}: {exc}", file=sys.stderr)
        return []

    items = []
    for node in root.findall(".//item")[:40]:
        title = clean_html_text(node.findtext("title") or "")
        link = (node.findtext("link") or "").strip()
        raw_desc = node.findtext("description") or ""
        raw_pub = node.findtext("pubDate") or ""

        if len(title) < 22 or not link.startswith(("https://", "http://")):
            continue
        lead = extract_clean_lead(title, raw_desc, source_name)
        if is_blocked(title, lead):
            continue
        # Ignora itens com menos de 1 dia? Não — ordena por data e prefere itens com lide real
        date_str, ts = format_pubdate(raw_pub)
        items.append(
            {
                "title": title,
                "source": source_name,
                "summary": lead,
                "url": link,
                "date": date_str,
                "ts": ts,
                "has_lead": 1 if lead else 0,
            }
        )

    # Prioriza itens com lide real e mais recentes
    items.sort(key=lambda x: (x["has_lead"], x["ts"]), reverse=True)
    return items


def load_previous() -> dict[str, list[dict]]:
    if not DAILY_PATH.exists():
        return {}
    try:
        raw = json.loads(DAILY_PATH.read_text(encoding="utf-8"))
        return {
            sec["id"]: sec["items"]
            for sec in raw.get("sections", [])
            if sec.get("id") and isinstance(sec.get("items"), list)
        }
    except Exception:
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza data/jornal_diario.json com RSS diretos.")
    parser.add_argument("--dry-run", action="store_true", help="Não grava no disco.")
    args = parser.parse_args()

    prev_map = load_previous()
    feed_cache: dict[str, list[dict]] = {}
    global_seen_titles: set[str] = set()
    global_seen_urls: set[str] = set()
    global_token_sets: list[set[str]] = []

    sections_out = []
    total_fresh = 0
    total_with_lead = 0

    for cfg in SECTIONS_CONFIG:
        picked: list[dict] = []
        pool_fallback: list[tuple[str, dict]] = []

        for src in cfg["sources"]:
            if src["url"] not in feed_cache:
                feed_cache[src["url"]] = fetch_direct_feed(src["name"], src["url"])
            fetched = feed_cache[src["url"]]
            target = src["target"]
            taken_here = 0

            for item in fetched:
                tk = normalize_key(item["title"])
                if tk in global_seen_titles or item["url"] in global_seen_urls:
                    continue
                sig_text = f"{item['title']} {item['summary']}"
                if is_similar_to_any(sig_text, global_token_sets):
                    continue
                # Em Futebol, filtra esportes olímpicos fora de futebol no feed geral da Agência Brasil
                if cfg["id"] == "futebol" and item["source"] == "Agência Brasil":
                    norm_fut = strip_accents(sig_text).lower()
                    if not any(k in norm_fut for k in ("futebol", "brasileirao", "selecao", "libertadores", "copa", "gol", "tecnico", "jogador", "clube", "cbf")):
                        continue
                # Em Política Exterior / Geopolítica, exige contexto internacional ou político
                if cfg["id"] == "geopolitica" and item["source"] == "BBC News Brasil":
                    norm_geo = strip_accents(sig_text).lower()
                    if not any(k in norm_geo for k in ("onu", "eua", "trump", "china", "russia", "ucrania", "cuba", "europa", "guerra", "governo", "presidente", "eleicoes", "acordo", "direito internacional")):
                        continue
                candidate = {
                    "id": f"{cfg['id']}-{make_slug(item['title'])}",
                    "title": item["title"],
                    "summary": item["summary"],  # "" se não houver lide real — zero texto-padrão
                    "source": item["source"],
                    "date": item["date"],
                    "scope": src["scope"],
                    "url": item["url"],
                }
                if taken_here < target and len(picked) < ITEMS_PER_SECTION:
                    picked.append(candidate)
                    global_seen_titles.add(tk)
                    global_seen_urls.add(item["url"])
                    global_token_sets.append(token_set(sig_text))
                    taken_here += 1
                    total_fresh += 1
                    if candidate["summary"]:
                        total_with_lead += 1
                else:
                    pool_fallback.append((tk, candidate))

        # Completa a editoria com os melhores candidatos restantes (preferindo quem tem lide)
        pool_fallback.sort(key=lambda pair: 1 if pair[1]["summary"] else 0, reverse=True)
        for tk, candidate in pool_fallback:
            if len(picked) >= ITEMS_PER_SECTION:
                break
            if tk in global_seen_titles or candidate["url"] in global_seen_urls:
                continue
            sig_text = f"{candidate['title']} {candidate['summary']}"
            if is_similar_to_any(sig_text, global_token_sets):
                continue
            picked.append(candidate)
            global_seen_titles.add(tk)
            global_seen_urls.add(candidate["url"])
            global_token_sets.append(token_set(sig_text))
            total_fresh += 1
            if candidate["summary"]:
                total_with_lead += 1

        # Fallback seguro com itens anteriores que tenham lide e não sejam bloqueados
        for prev_item in prev_map.get(cfg["id"], []):
            if len(picked) >= ITEMS_PER_SECTION:
                break
            tk = normalize_key(prev_item.get("title", ""))
            url = prev_item.get("url", "")
            if tk in global_seen_titles or url in global_seen_urls:
                continue
            if is_similar_to_any(prev_item.get("title", ""), global_token_sets):
                continue
            if is_blocked(prev_item.get("title", ""), prev_item.get("summary", "")):
                continue
            # Limpa texto-padrão legado se existir
            clean_prev = dict(prev_item)
            if clean_prev.get("summary", "").startswith("Destaque de "):
                clean_prev["summary"] = ""
            picked.append(clean_prev)
            global_seen_titles.add(tk)
            global_seen_urls.add(url)
            global_token_sets.append(token_set(clean_prev.get("title", "")))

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
    print(f"[resumo] Jornal do Dia: fresh={total_fresh} com_lide={total_with_lead} | {counts} | dry_run={args.dry_run}")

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
