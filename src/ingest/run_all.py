"""Run every structured-data job; one failing job never stops the others.

Usage: python -m src.ingest.run_all [--backfill]
Exit code 1 only if every job failed (so the workflow still commits partial data).
"""
import sys
import traceback
from datetime import date

from src.common.store import log_run
from src.ingest import ffiec, macro, sec, thirteenf


def main(backfill: bool = False) -> int:
    results = {}

    def job(name, fn):
        try:
            r = fn()
            status = "skipped" if "skipped" in r else ("partial" if r.get("errors") else "ok")
            results[name] = status
            log_run(name, status, str(r), r.get("new_rows", 0))
            print(f"[{status:7}] {name}: {r}")
        except Exception as e:  # noqa: BLE001
            results[name] = "fail"
            log_run(name, "fail", f"{type(e).__name__}: {e}")
            print(f"[fail   ] {name}: {type(e).__name__}: {e}")
            traceback.print_exc(limit=2)

    years = [date.today().year - 1, date.today().year] if backfill else None
    job("treasury", lambda: macro.treasury(years))
    job("fx", macro.fx)
    job("bank_y9c", ffiec.y9c)  # reads hand-downloaded zips; skipped when none
    job("eia_nuclear", lambda: macro.eia_nuclear(days_back=730 if backfill else 30))
    try:
        http = sec.client()
    except Exception as e:  # noqa: BLE001
        http = None
        for n in ("cik_map", "filings", "events", "fundamentals", "holdings_13f"):
            results[n] = "fail"
            log_run(n, "fail", str(e))
        print(f"[fail   ] sec: {e}")
    if http:
        job("cik_map", lambda: sec.cik_map(http))
        job("filings", lambda: sec.filings(http))
        job("late_filing_texts", lambda: sec.late_filing_texts(http))
        job("events", sec.events_from_filings)
        job("fundamentals", lambda: sec.fundamentals(http))
        job("fundamentals_gapfill", sec.fundamentals_gapfill)
        job("class_shares", sec.class_shares)
        job("custom_capex", sec.custom_capex)
        job("holdings_13f", lambda: thirteenf.holdings(http))
    ok = [k for k, v in results.items() if v in ("ok", "partial")]
    print("summary:", results)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(backfill="--backfill" in sys.argv))
