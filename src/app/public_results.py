"""Read company disclosures independently of the synthetic planning dataset."""

import csv
from datetime import date
from urllib.parse import urlsplit

from src.sfe.config import REPO_ROOT

EXAMPLES = REPO_ROOT / "Data" / "examples"
MARKETS = ["North America", "Emerging Markets", "India", "Europe"]


def public_results():
    """Return comparable fiscal quarters. Keep the original INR millions until display."""
    with (EXAMPLES / "sources.csv").open(encoding="utf-8", newline="") as stream:
        sources = {r["source_id"]: r for r in csv.DictReader(stream)}
    with (EXAMPLES / "earnings.csv").open(encoding="utf-8", newline="") as stream:
        rows = sorted(csv.DictReader(stream), key=lambda r: r["quarter_start"])

    quarters = []
    previous = None
    for row in rows:
        start = date.fromisoformat(row["quarter_start"])
        index = start.year * 4 + (start.month - 1) // 3
        if (
            start.day != 1
            or start.month not in (1, 4, 7, 10)
            or (previous is not None and index != previous + 1)
        ):
            raise ValueError("Expected consecutive quarters in the public results.")
        previous = index
        source = sources[row["source_id"]]
        url = urlsplit(source["url"])
        if url.scheme != "https" or url.hostname != "www.drreddys.com":
            raise ValueError("Invalid earnings release link.")
        amounts = {key: int(row[key]) for key in [*MARKETS, "global_generics", "consolidated"]}
        difference = sum(amounts[m] for m in MARKETS) - amounts["global_generics"]
        if (
            abs(difference) > 1
            or amounts["global_generics"] + int(row["psai"]) + int(row["others"])
            != amounts["consolidated"]
        ):
            raise ValueError(f"Check published subtotals for {row['fiscal']}.")
        quarters.append(
            dict(
                fiscal=row["fiscal"].replace("FY", " FY"),
                start=start.isoformat(),
                period=f"{start:%b}–{start.replace(month=start.month + 2):%b %Y}",
                values=amounts,
                source=source["url"],
                release=source["release"],
                difference=difference,
            )
        )
    return {"markets": MARKETS, "quarters": quarters}
