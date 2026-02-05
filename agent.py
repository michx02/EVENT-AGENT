import os
import json
import sqlite3
from datetime import datetime
from typing import Any, Dict, List, Optional

from openai import OpenAI
from pydantic import BaseModel, Field, ValidationError

DEBUG = True

DB_PATH = "events.db"
client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))

# -----------------------------
# Schema
# -----------------------------
class SearchFilters(BaseModel):
    keywords: List[str] = Field(default_factory=list)
    location: Optional[str] = None
    start_date: Optional[str] = None  # YYYY-MM-DD
    end_date: Optional[str] = None    # YYYY-MM-DD
    verified_only: bool = True
    exclude_cancelled: bool = True
    limit: int = 10
    sort: str = "date_asc"  # date_asc | date_desc


# -----------------------------
# Prompts
# -----------------------------
FILTER_SYSTEM_PROMPT = """
You convert user preferences about events into a JSON object used for database filtering.

Return JSON ONLY with:
{
  "keywords": [string, ...],
  "location": string or null,
  "start_date": "YYYY-MM-DD" or null,
  "end_date": "YYYY-MM-DD" or null,
  "verified_only": boolean,
  "exclude_cancelled": boolean,
  "limit": integer (1..25),
  "sort": "date_asc" or "date_desc"
}

Rules:
- Convert relative dates using today's date provided.
- If user says "this year", use Jan 1 to Dec 31 of the current year.
- If user says "next N months", set an appropriate start/end.
- If user doesn't give timeframe, leave start_date/end_date null.
- Default verified_only=true unless user explicitly requests unverified too.
- Default exclude_cancelled=true unless user asks to include cancelled.
- Keep limit <= 25.
- Output valid JSON only.
"""

ANSWER_SYSTEM_PROMPT = """
You are an event assistant. You must answer using ONLY the database rows provided.
Do not invent events, dates, or links.
If no rows are provided, say no matching events were found.
Be concise. List results with title, date, location, and link.
"""


# -----------------------------
# Helpers
# -----------------------------
def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _safe_int(n: Any, default: int, lo: int, hi: int) -> int:
    try:
        v = int(n)
        return max(lo, min(hi, v))
    except Exception:
        return default


def _location_variants(loc: Optional[str]) -> List[str]:
    """Expand common aliases so NYC matches New York, SF matches San Francisco, etc."""
    if not loc:
        return []

    l = loc.strip()
    if not l:
        return []

    low = l.lower()
    variants = {l}

    alias_map = {
        "nyc": ["New York", "New York, NY", "NYC"],
        "new york": ["New York", "New York, NY", "NYC"],
        "sf": ["San Francisco", "San Francisco, CA", "SF"],
        "san fran": ["San Francisco", "San Francisco, CA", "SF"],
        "bay area": ["San Francisco", "San Jose", "Oakland", "Mountain View"],
        "la": ["Los Angeles", "Los Angeles, CA"],
    }

    for key, vals in alias_map.items():
        if key in low:
            for v in vals:
                variants.add(v)

    # If user typed "Paris", also try "Paris (France)" seen in your DB
    if low == "paris":
        variants.add("Paris, France")
        variants.add("Paris (France)")

    return list(variants)


def _expand_keywords(keywords: List[str]) -> List[str]:
    """Add loose synonyms so 'conference' finds 'summit', etc."""
    out = []
    syn = {
        "conference": ["conference", "summit", "symposium", "congress"],
        "meetup": ["meetup", "meetups", "mixer", "hangout", "social"],
        "workshop": ["workshop", "bootcamp", "lab"],
    }
    for kw in keywords:
        k = (kw or "").strip()
        if not k:
            continue
        out.append(k)
        low = k.lower()
        if low in syn:
            out.extend(syn[low])
    # de-dupe while preserving order
    seen = set()
    deduped = []
    for k in out:
        kl = k.lower()
        if kl not in seen:
            seen.add(kl)
            deduped.append(k)
    return deduped


def _build_query(filters: SearchFilters):
    where = []
    params: List[Any] = []

    if filters.verified_only:
        where.append("verified = 1")

    if filters.exclude_cancelled:
        where.append("cancelled = 0")

    # Location: OR across variants
    loc_vars = _location_variants(filters.location)
    if loc_vars:
        loc_clauses = []
        for v in loc_vars:
            loc_clauses.append("location LIKE ?")
            params.append(f"%{v}%")
        where.append("(" + " OR ".join(loc_clauses) + ")")

    # Keywords: OR (not AND) and expand synonyms a bit
    kws = _expand_keywords(filters.keywords)
    if kws:
        kw_clauses = []
        for kw in kws[:10]:  # cap
            kw_clauses.append("title LIKE ?")
            params.append(f"%{kw}%")
        where.append("(" + " OR ".join(kw_clauses) + ")")

    # Date range (only apply to rows that have date_iso)
    if filters.start_date:
        where.append("(date_iso IS NOT NULL AND date_iso >= ?)")
        params.append(filters.start_date)

    if filters.end_date:
        where.append("(date_iso IS NOT NULL AND date_iso <= ?)")
        params.append(filters.end_date)

    where_sql = " AND ".join(where) if where else "1=1"
    order_sql = "ASC" if filters.sort == "date_asc" else "DESC"

    sql = f"""
    SELECT title, date_iso, location, link, website_source, cancelled, verified
    FROM events
    WHERE {where_sql}
    ORDER BY
      CASE WHEN date_iso IS NULL THEN 1 ELSE 0 END,
      date_iso {order_sql},
      title ASC
    LIMIT ?
    """
    params.append(filters.limit)
    return sql, params


def query_events(filters: SearchFilters) -> List[sqlite3.Row]:
    sql, params = _build_query(filters)

    if DEBUG:
        print("\n[DEBUG] SQL:")
        print(sql.strip())
        print("[DEBUG] Params:")
        print(params)

    conn = _conn()
    rows = conn.execute(sql, params).fetchall()
    conn.close()

    if DEBUG:
        print(f"[DEBUG] Rows returned: {len(rows)}\n")

    return rows



# -----------------------------
# LLM -> filters -> DB -> answer
# -----------------------------
def parse_user_to_filters(user_text: str) -> SearchFilters:
    today = datetime.now().date().isoformat()

    resp = client.responses.create(
        model="gpt-4.1-nano",
        temperature=0,
        input=[
            {"role": "system", "content": FILTER_SYSTEM_PROMPT},
            {"role": "user", "content": f"Today's date: {today}\nUser request: {user_text}"}
        ],
    )

    raw = resp.output_text.strip()
    data = json.loads(raw)
    data["limit"] = _safe_int(data.get("limit"), default=10, lo=1, hi=25)

    try:
        return SearchFilters(**data)
    except ValidationError:
        # fallback: keyword search only
        return SearchFilters(keywords=[user_text], limit=10)


def format_answer_db_only(user_text: str, rows: List[sqlite3.Row]) -> str:
    items = []
    for r in rows:
        items.append({
            "title": r["title"],
            "date": r["date_iso"],
            "location": r["location"],
            "link": r["link"],
            "source": r["website_source"],
            "cancelled": bool(r["cancelled"]),
            "verified": bool(r["verified"]),
        })

    resp = client.responses.create(
        model="gpt-4.1-nano",
        temperature=0,
        input=[
            {"role": "system", "content": ANSWER_SYSTEM_PROMPT},
            {"role": "user", "content": f"User request:\n{user_text}\n\nDatabase rows:\n{json.dumps(items, ensure_ascii=False)}"}
        ],
    )
    return resp.output_text.strip()


def ask_agent(user_text: str) -> str:
    filters = parse_user_to_filters(user_text)

    if DEBUG:
        print("\n[DEBUG] Parsed filters:")
        print(filters.model_dump())

    rows = query_events(filters)
    return format_answer_db_only(user_text, rows)
