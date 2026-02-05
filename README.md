# 🗓️ Event Agent — DB-Grounded AI Event Discovery using Web Scraping

## ▶️ How to Run

### 1. Environment setup
Ensure Python **3.9+** is installed.

Install dependencies:
```bash
pip install -r requirements.txt
```

Set your OpenAI API key:
```bash
export OPENAI_API_KEY="sk-xxxxxxxxxxxxxxxx"
```

(macOS/Linux — Windows users can use `setx OPENAI_API_KEY ...`)

---

### 2. Scrape and build the database
This step:
- scrapes events
- verifies them safely
- populates `events.db`

```bash
python3 main.py
```

---

### 3. Run the interactive agent
Query events using natural language:

```bash
python3 agent_cli.py
```

Example prompts:
- `events in paris`
- `events in NYC in 2025`
- `AI meetups in SF`
- `any conferences in Paris?`

---

### 4. Inspect the database manually (optional)

```bash
sqlite3 events.db
.headers on
.mode column
SELECT title, date_iso, location FROM events;
```

---

## 🚀 Overview

Event Agent is a **local, database-backed event discovery system** that scrapes real-world event listings, verifies them safely, and allows users to query events using natural language — **without hallucinations**.

The database is the **single source of truth**.  
AI assists verification and query interpretation, but **never invents data**.

---

## 🧠 Design Philosophy

> **AI assists decisions. Code enforces truth.**

Key principles:
- Deterministic parsing before AI inference
- AI output is JSON-only and schema-constrained
- No AI-written SQL
- No AI-generated facts
- All failures are logged and auditable

---

## 🏗 Architecture

```
Website (HTML)
   ↓
Scraper (requests + BeautifulSoup)
   ↓
Deterministic parsing (title, location, base date)
   ↓
Event page fetch
   ↓
Deterministic date extraction (JSON-LD / <time>)
   ↓
AI verification (is_event, cancelled, organizer)
   ↓
SQLite database (events.db)
   ↓
User Agent (NLP → filters → SQL → results)
```

---

## 📦 Features

### Scraping
- Initial source: `thealliance.ai/events`
- Designed for multi-source extension
- Stable event IDs prevent duplicates
- Resilient to broken links and partial failures

### Verification (AI-assisted, controlled)
The AI model (*GPT-4.1-nano*) is used **only** to determine:
- Whether a page represents a real event
- Whether the event is cancelled
- Organizer name (if present)

Verification rules:
- Page must be fetchable
- AI confidence must exceed a threshold
- Otherwise the event is stored as **unverified**, not discarded

### Deterministic Date Handling
Dates are extracted **without AI** when possible:
- JSON-LD (`application/ld+json`, `@type: Event`)
- `<time datetime="...">` tags

This avoids:
- incorrect years
- defaulting to today’s date
- hallucinated timelines

### Database-Grounded Agent
The agent workflow:
1. Convert user text → structured filters (JSON)
2. Build **parameterized SQL**
3. Query the database
4. Format results using AI **without adding new facts**

If the database has no matches, the agent explicitly says so.

---

## 🗄 Database Schema (Simplified)

Each event record includes:
- `id` (stable hash)
- `title`
- `link`
- `website_source`
- `date_iso`
- `location`
- `verified`
- `cancelled`
- `organizer`
- `verification_error`
- `first_seen`
- `last_seen`

Unverified events are preserved for auditability.

---

## 🧪 Example Agent Session

```text
You: events in paris?

Agent:
1. AI Alliance Meetup Paris @ AI Action Summit – Feb 5, 2025, Paris (France)
2. AI Agent Meetup Paris #1 – Jun 12, 2025, Paris, France
3. AI Agent Meetup Paris #2 – Sep 29, 2025, Paris, France
4. AI Action Summit – Feb 10, 2026, Paris, France
```

Optional debug mode can print:
- Parsed filters
- Generated SQL
- Query parameters
- Number of rows returned

This makes the system fully explainable.

---

## ⚠️ Known Limitations

### Geographic abstraction
- Locations are stored as city-level strings
- Queries like “events in Europe” require region mapping

### Date availability
- Some pages hide dates behind JavaScript or bot protection
- These events may have missing or less precise dates

### Verification gaps
- SSL errors or blocked pages prevent verification
- Such events are stored but excluded from default results

### Semantic breadth
- Keyword matching is intentionally conservative
- No embeddings or fuzzy search (by design)

---

## 🔐 Security & Safety Notes

- SSL verification is **not bypassed**
- `verify=False` is intentionally avoided
- External websites are treated as untrusted
- All AI output is parsed, validated, and constrained

---

## 🧭 Future Improvements

- Region-aware queries (Europe, Asia, etc.)
- Multi-source scraping (Meetup, Eventbrite, Luma)
- Time-of-day filtering
- Optional embeddings for semantic discovery
- Web UI or API
- Re-verification of failed events with fallback models

---

## 🧠 Key Takeaway

This project demonstrates how to build **AI-assisted systems responsibly**:

- AI is not the authority
- Data is auditable
- Failures are explicit
- Results are reproducible

> **The goal is not to be clever — it’s to be correct.**
