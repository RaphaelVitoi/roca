#!/usr/bin/env python3
"""Atualizador diário do data/jornal_diario.json para o Painel da Roça (stdlib pura).

Regras editoriais:
- Apenas RSS diretos ATIVOS com lide real em pt-BR (sem feeds congelados).
- Corte rígido de idade máxima (5 dias nas editorias diárias, 14 dias em Curiosidades).
- Limpeza robusta de legendas de foto/vídeo da Globo (<figure>, <figcaption>, <img>, linhas com |, créditos).
- Separação limpa: Política = pauta nacional (Brasil); Geopolítica = exterior (Mundo).
- Deduplicação global com siglas e gentílicos (Cuba/cubana, EUA/americano, Rússia/russo...).
- Filtro de tom para evitar manchetes criminais pesadas na abertura da manhã.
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
DAILY_PATH = ROOT_DIR / "data" / "jornal_diario.json"
BRT = timezone(timedelta(hours=-3))

USER_AGENT = "Mozilla/5.0 (compatible; PainelDaRoca/4.1; +https://raphaelvitoi.github.io/roca/)"
ITEMS_PER_SECTION = 3
MAX_LEAD_LEN = 230

NOISE_WORDS = (
    "bbb", "big brother", "novela", "fofoca", "horoscopo", "loteria", "mega-sena",
    "quina", "aposta", " bet ", " bets ", "palpite", "onde assistir", "escalacao provavel",
    "ao vivo:", "video ao vivo", "influenciador", "tiktok", "famosos", "celebridade",
    "podcast", "quiz", "processo seletivo", "concurso publico", "edital",
    "abre vagas", "vagas abertas", "inscricoes abertas", "promocao", "cupom",
    "bolao", "resumo do capitulo", "quem sai", "pelas capas de pesquisa fapesp",
)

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

CONFLICT_KEYS = {"cuba", "ucrania", "russia", "eua", "israel", "gaza", "ira", "venezuela", "taiwan"}

# Normalização de gentílicos/raízes comuns para evitar repetição do mesmo evento
DEMONYM_ROOTS = (
    ("cuban", "cuba"),
    ("ucranian", "ucrania"),
    ("american", "eua"),
    ("chines", "china"),
    ("russ", "russia"),
    ("argentin", "argentina"),
    ("israelens", "israel"),
    ("iranian", "ira"),
    ("venezuelan", "venezuela"),
    ("palestin", "palestina"),
)

# Feeds diretos ATIVOS com lide real (G1 Natureza e G1 Ciência e Saúde removidos por congelamento em 2024)
SECTIONS_CONFIG = [
    {
        "id": "agricultura",
        "label": "Agricultura",
        "emoji": "🌾",
        "badge": "🌾 Agricultura",
        "badgeClass": "badge-ok",
        "max_age_days": 5,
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
        "max_age_days": 5,
        "sources": [
            # Apenas pauta nacional em Política (exterior fica em Geopolítica para zero sobreposição)
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/politica/feed.xml", "scope": "Brasil", "target": 1},
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/economia/feed.xml", "scope": "Brasil", "target": 1},
            {"name": "G1 Política", "url": "https://g1.globo.com/rss/g1/politica/", "scope": "Brasil", "target": 1},
        ],
    },
    {
        "id": "futebol",
        "label": "Futebol",
        "emoji": "⚽",
        "badge": "⚽ Futebol",
        "badgeClass": "badge-ok",
        "max_age_days": 5,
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
        "max_age_days": 5,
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
        "max_age_days": 14,
        "sources": [
            {"name": "Pesquisa FAPESP", "url": "https://revistapesquisa.fapesp.br/feed/", "scope": "", "target": 1},
            {"name": "G1 Meio Ambiente", "url": "https://g1.globo.com/rss/g1/meio-ambiente/", "scope": "", "target": 1},
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/meio-ambiente/feed.xml", "scope": "", "target": 1},
            {"name": "Agência Brasil", "url": "https://agenciabrasil.ebc.com.br/rss/pesquisa-e-inovacao/feed.xml", "scope": "", "target": 0},
            {"name": "BBC News Brasil", "url": "https://feeds.bbci.co.uk/portuguese/rss.xml", "scope": "", "target": 0},
        ],
    },
]

FOREIGN_TERMS = ("cuba", "cuban", "onu", "ucrania", "russia", "eua", "trump", "venezuela", "ira", "israel", "gaza")
SCIENCE_CURIOSITY_TERMS = (
    "ciencia", "cientist", "descobert", "especie", "animal", "animais", "natureza",
    "pesquisa", "floresta", "clima", "agua", "oceano", "estrela", "planeta", "espaco",
    "astronomia", "arqueolog", "historia", "planta", "arvore", "saude", "bicho", "ave",
    "inseto", "energia", "meio ambiente", "amazonia", "pantanal", "cerrado", "anvisa",
)

CREDIT_RE = re.compile(
    r"(/([A-Z]{2,}|AFP|Reuters|AP|BBC|NSC|COB|EBC|Agência\s+Brasil|Divulgação)|Direitos\s+Reservados)",
    flags=re.IGNORECASE,
)
CAPTION_DATE_END_RE = re.compile(
    r",\s*em\s+\d{1,2}\s+de\s+(janeiro|fevereiro|março|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)\s+de\s+\d{4}\.?$",
    flags=re.IGNORECASE,
)
PHOTO_START_RE = re.compile(
    r"^(Foto|Crédito|Credito|Vídeo|Video|Imagem|Confira|Assista|Veja|Aos\s+\d+\s+min)\b",
    flags=re.IGNORECASE,
)
MONTH_NAMES = r"(janeiro|fevereiro|março|marco|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro)"


def strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def clean_html_text(raw: str) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    no_blocks = re.sub(r"<(script|style|figure|figcaption)[^>]*>.*?</\1>", " ", unescaped, flags=re.IGNORECASE | re.DOTALL)
    no_tags = re.sub(r"<[^>]+>", " ", no_blocks)
    return re.sub(r"\s+", " ", no_tags).strip()


def trim_lead(text: str, max_len: int = MAX_LEAD_LEN) -> str:
    clean = (text or "").strip()
    if not clean:
        return ""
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


def normalize_token(tok: str) -> str:
    for prefix, canonical in DEMONYM_ROOTS:
        if tok.startswith(prefix):
            return canonical
    return tok


def token_set(text: str) -> set[str]:
    norm = strip_accents(clean_html_text(text)).lower()
    raw_tokens = re.findall(r"[a-z0-9]{2,}", norm)
    out = set()
    for tok in raw_tokens:
        tok = normalize_token(tok)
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
        # Evita duas matérias seguidas sobre o mesmo conflito/crise bilateral (ex.: EUA + Cuba)
        if len(inter & CONFLICT_KEYS) >= 2:
            return True
    return False


def make_slug(text: str) -> str:
    slug = normalize_key(text).replace(" ", "-")
    slug = re.sub(r"[^a-z0-9-]+", "", slug)[:32].strip("-")
    return slug or f"nota-{int(datetime.now(BRT).timestamp())}"


def parse_pubdate(raw_date: str) -> tuple[str, float]:
    if not raw_date:
        return "", 0.0
    try:
        dt = parsedate_to_datetime(raw_date)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt_brt = dt.astimezone(BRT)
        return dt_brt.strftime("%d/%m/%Y"), dt.timestamp()
    except Exception:
        return "", 0.0


def is_blocked(title: str, desc: str) -> bool:
    low = f" {strip_accents(title + ' ' + desc).lower()} "
    if any(w in low for w in NOISE_WORDS):
        return True
    if any(w in low for w in HEAVY_TONE_WORDS):
        return True
    return False


def is_caption_line(line: str, source_name: str) -> bool:
    s = line.strip()
    if len(s) < 20:
        return True
    if "|" in s:
        return True
    if PHOTO_START_RE.search(s):
        return True
    if CREDIT_RE.search(s) and len(s) < 180:
        return True
    if CAPTION_DATE_END_RE.search(s):
        return True
    # Padrão típico de legenda de foto da Globo ("Fulano posa em ..., em 23 de dezembro de 2026")
    if source_name.startswith(("G1", "ge", "Globo")) and re.search(rf"em\s+\d{{1,2}}\s+de\s+{MONTH_NAMES}\s+de\s+\d{{4}}", s, flags=re.IGNORECASE):
        if len(s) < 175:
            return True
    return False


def extract_clean_lead(title: str, raw_desc: str, source_name: str) -> str:
    if not raw_desc:
        return ""
    unescaped = html.unescape(raw_desc)
    # Remove blocos de mídia inteiros antes de converter quebras em \n
    no_media = re.sub(r"<(script|style|figure|figcaption)[^>]*>.*?</\1>", "\n", unescaped, flags=re.IGNORECASE | re.DOTALL)
    no_imgs = re.sub(r"<img\b[^>]*>", "\n", no_media, flags=re.IGNORECASE)
    # Converte separadores HTML de parágrafo/linha em \n para isolar legendas da Globo
    with_breaks = re.sub(r"<\s*(br|/p|/div)\s*/?\s*>", "\n", no_imgs, flags=re.IGNORECASE)
    stripped = re.sub(r"<[^>]+>", " ", with_breaks)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in stripped.splitlines()]
    lines = [ln for ln in lines if ln]

    cleaned_lines = []
    title_norm = normalize_key(title)[:45]
    for ln in lines:
        # Remove rodapé padrão do WordPress
        ln = re.sub(r"\s*O post\b.*$", "", ln, flags=re.IGNORECASE).strip()
        if not ln:
            continue
        if ln.lower().startswith(title.lower()):
            ln = ln[len(title):].lstrip(" -–—:·.")
        if not ln:
            continue
        if is_caption_line(ln, source_name):
            continue
        if source_name and ln.endswith(source_name):
            ln = ln[: -len(source_name)].rstrip(" -–—:·")
        if normalize_key(ln)[:45] == title_norm and len(ln) < len(title) + 25:
            continue
        # Remove crédito solto no início de linha após corte de foto (ex.: "Fulano/Agência ")
        ln = re.sub(r"^[A-ZÀ-Ý][a-zà-ÿ]+(\s+[A-ZÀ-Ý][a-zà-ÿ]+)?/[A-Z]{2,}\s+", "", ln).strip()
        if len(ln) >= 35:
            cleaned_lines.append(ln)

    if not cleaned_lines:
        return ""

    lead = cleaned_lines[0]
    if len(lead) < 60 and len(cleaned_lines) > 1:
        lead = f"{lead} {cleaned_lines[1]}"
    return trim_lead(lead)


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
        date_str, ts = parse_pubdate(raw_pub)
        if ts <= 0:
            continue
        lead = extract_clean_lead(title, raw_desc, source_name)
        if is_blocked(title, lead):
            continue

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

    items.sort(key=lambda x: (x["has_lead"], x["ts"]), reverse=True)
    return items


def fits_section(section_id: str, source_name: str, title: str, summary: str) -> bool:
    norm = strip_accents(f"{title} {summary}").lower()
    if section_id == "politica":
        # Política fica restrita à pauta nacional (zero sobreposição com Geopolítica)
        if any(f in norm for f in FOREIGN_TERMS):
            return False
    elif section_id == "futebol" and source_name == "Agência Brasil":
        if not any(k in norm for k in ("futebol", "brasileirao", "selecao", "libertadores", "copa", "gol", "tecnico", "jogador", "clube", "cbf")):
            return False
    elif section_id == "geopolitica" and source_name == "BBC News Brasil":
        if not any(k in norm for k in ("onu", "eua", "trump", "china", "russia", "ucrania", "cuba", "europa", "guerra", "governo", "presidente", "eleicoes", "acordo", "direito internacional")):
            return False
    elif section_id == "curiosidades" and source_name == "BBC News Brasil":
        if not any(k in norm for k in SCIENCE_CURIOSITY_TERMS):
            return False
    return True


def is_fresh(ts: float, now_ts: float, max_age_days: int) -> bool:
    if ts <= 0:
        return False
    return (now_ts - ts) <= (max_age_days * 86400)


def main() -> int:
    parser = argparse.ArgumentParser(description="Atualiza data/jornal_diario.json com RSS diretos ativos.")
    parser.add_argument("--dry-run", action="store_true", help="Não grava no disco.")
    args = parser.parse_args()

    now_brt = datetime.now(BRT)
    now_ts = now_brt.timestamp()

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
        max_age = cfg["max_age_days"]

        for src in cfg["sources"]:
            if src["url"] not in feed_cache:
                feed_cache[src["url"]] = fetch_direct_feed(src["name"], src["url"])
            fetched = feed_cache[src["url"]]
            target = src["target"]
            taken_here = 0

            for item in fetched:
                if not is_fresh(item["ts"], now_ts, max_age):
                    continue
                if not fits_section(cfg["id"], item["source"], item["title"], item["summary"]):
                    continue
                tk = normalize_key(item["title"])
                if tk in global_seen_titles or item["url"] in global_seen_urls:
                    continue
                sig_text = f"{item['title']} {item['summary']}"
                if is_similar_to_any(sig_text, global_token_sets):
                    continue
                candidate = {
                    "id": f"{cfg['id']}-{make_slug(item['title'])}",
                    "title": item["title"],
                    "summary": item["summary"],  # "" se não houver lide limpo — zero texto-padrão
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
