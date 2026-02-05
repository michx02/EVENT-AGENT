from db import init_db, event_exists, upsert_event
from scraper import scrape_events
from verifier import verify_event

def run():
    init_db()
    scraped = scrape_events()

    inserted = 0
    verified_added = 0

    for e in scraped:
        is_new = not event_exists(e["id"])

        # verify (handles SSL errors internally and won't crash)
        v = verify_event(e)

        # ALWAYS store it so you can see everything
        upsert_event(v)

        if is_new:
            inserted += 1
            if v.get("verified"):
                verified_added += 1

    print(f"Stored {inserted} new scraped events (verified among new: {verified_added}).")

if __name__ == "__main__":
    run()
