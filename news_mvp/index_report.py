"""Offline G3 weekly report. No API, state database or submission client."""
import argparse
from datetime import date, datetime, timedelta, timezone
import json
import math
from pathlib import Path

from . import index_policy as policy

COHORT = Path(__file__).resolve().parents[1] / "data/index_cohort.json"
GROUP_SIZES = {"services_guides": 10, "news_new": 5, "news_established": 5,
               "noindex_controls": 5, "listings": 5}
UNKNOWN = "unknown"


def load_cohort():
    data = json.loads(COHORT.read_text(encoding="utf-8"))
    samples = data["samples"]
    news = data["offered_news"]
    guides = set(data["guides"])
    controls = set(samples["noindex_controls"])
    groups = data["performance_groups"]
    sample_paths = [path for paths in samples.values() for path in paths]
    if (data["origin"] != policy.ORIGIN or len(news) != 405 or len(set(news)) != 405
            or not all(policy.ARTICLE.fullmatch(path) for path in news)
            or set(news) & policy.NOINDEX_PATHS or len(guides) != 33
            or data["services"] != ["/junavahti/"]
            or data["excluded_count"] != policy.REVIEWED_COUNT
            or data["excluded_sha256"] != policy.REVIEWED_SHA256
            or {key: len(rows) for key, rows in samples.items()} != GROUP_SIZES
            or len(set(sample_paths)) != 30 or not all(policy.ROUTE.fullmatch(p) for p in sample_paths)
            or not controls <= policy.NOINDEX_PATHS
            or samples["news_new"] != news[:5] or samples["news_established"] != news[-5:]
            or not set(samples["services_guides"]) <= guides | set(data["services"])
            or set(groups["seasonal"] + groups["ongoing_services"]) != set(samples["services_guides"])
            or set(groups["seasonal"]) & set(groups["ongoing_services"])):
        raise ValueError("Invalid frozen G3 inventory or sample")
    return data


def inspect(root, cohort, inspections):
    """Keep local observations distinct from HTTP and Search Console evidence."""
    sitemap = policy.sitemap_paths(root)
    rows = []
    for group, paths in cohort["samples"].items():
        for path in paths:
            indexed = group != "noindex_controls"
            file = policy.page_file(root, path)
            html = policy.read_signals(file) if file else None
            expected = policy.ORIGIN + path
            evidence = inspections.get(path, {})
            status = evidence.get("served_status")
            if status is not None and (type(status) is not int or not 100 <= status <= 599):
                raise ValueError("Invalid served HTTP status")
            observed = {"local_html": "present" if file else "missing",
                        "sitemap": path in sitemap, "canonicals": html.canonicals if html else None,
                        "robots": html.robots if html else None, "googlebot": html.googlebot if html else None,
                        "served_status": status if status is not None else UNKNOWN}
            for key in ("selected_canonical", "last_crawl", "indexing_reason"):
                value = evidence.get(key)
                if value is not None and (not isinstance(value, str) or not value.strip()):
                    raise ValueError("Malformed inspection evidence")
                observed[key] = value or UNKNOWN
            local_ok = bool(html and html.canonicals == [expected] and html.excluded != indexed
                            and (path in sitemap) == indexed
                            and not html.directives & {"none", "nofollow"}
                            and (indexed or "follow" in html.directives and "index" not in html.directives))
            rows.append({"group": group, "path": path,
                         "intended": {"status": 200, "canonical": expected, "sitemap": indexed,
                                      "robots": "index,follow" if indexed else "noindex,follow"},
                         "observed": observed, "local_match": local_ok})
    if set(inspections) - {row["path"] for row in rows}:
        raise ValueError("Inspection outside the fixed cohort")
    offered = {path for path in sitemap if path.startswith("/uutiset/")}
    guides = {path for path in sitemap if path.startswith("/oppaat/") and path != "/oppaat/"}
    inventory = {"offered_news": len(offered), "guides": len(guides),
                 "junavahti_in_sitemap": "/junavahti/" in sitemap,
                 "news_added": sorted(offered - set(cohort["offered_news"])),
                 "news_removed": sorted(set(cohort["offered_news"]) - offered),
                 "guides_added": sorted(guides - set(cohort["guides"])),
                 "guides_removed": sorted(set(cohort["guides"]) - guides),
                 "exclusions": len(policy.NOINDEX_PATHS),
                 "sitemap_exclusion_overlap": sorted(sitemap & policy.NOINDEX_PATHS)}
    return {"inventory": inventory, "samples": rows}


def _daily_records(days):
    """Only explicitly complete, final web-search days may enter a window."""
    records = {}
    for day in days:
        when = date.fromisoformat(day["date"])
        if when in records:
            raise ValueError("Duplicate daily export")
        records[when] = {}
        if day.get("final") is not True or day.get("complete") is not True:
            continue
        for key in ("pages", "brand_queries"):
            if key not in day:
                continue
            by_path = {}
            for row in day[key]:
                path = row["path"]
                impressions, clicks = row["impressions"], row["clicks"]
                position = row.get("position")
                if (not policy.ROUTE.fullmatch(path) or path in by_path
                        or type(impressions) is not int or type(clicks) is not int
                        or not 0 <= clicks <= impressions
                        or (impressions and (type(position) not in (int, float)
                                             or not math.isfinite(position) or position < 1))):
                    raise ValueError("Invalid or duplicate daily page metrics")
                by_path[path] = row
            records[when][key] = by_path
    return records


def _metrics(records, dates, group, paths):
    key = "brand_queries" if group == "brand_queries" else "pages"
    if any(key not in records.get(day, {}) for day in dates):
        return {"status": UNKNOWN, "reason": "incomplete_or_nonfinal_window"}
    rows = [row for day in dates for path, row in records[day][key].items()
            if paths is None or path in paths]
    if not rows:
        return {"status": UNKNOWN, "reason": "no_observed_rows"}
    impressions = sum(row["impressions"] for row in rows)
    weighted = sum(row["position"] * row["impressions"] for row in rows if row["impressions"])
    return {"status": "observed", "impressions": impressions,
            "days_with_rows": sum(any(paths is None or path in paths for path in records[day][key])
                                  for day in dates),
            "clicks": sum(row["clicks"] for row in rows),
            "pages_with_impressions": len({row["path"] for row in rows if row["impressions"]}),
            "pages_with_clicks": len({row["path"] for row in rows if row["clicks"]}),
            "average_position": round(weighted / impressions, 3) if impressions else None}


def comparisons(cohort, export, through):
    records = _daily_records(export.get("days", []))
    originals = set(export.get("original_reports", []))
    news = set(cohort["offered_news"])
    if not originals <= news:
        raise ValueError("Original report outside the fixed news inventory")
    groups = {key: set(paths) for key, paths in cohort["performance_groups"].items()}
    groups.update(original_reports=originals, other_news=news - originals,
                  other_guides=set(cohort["guides"]) - set(cohort["samples"]["services_guides"]),
                  brand_queries=None)

    def period(end, length):
        dates = [end - timedelta(days=i) for i in range(length)]
        return {"start": dates[-1].isoformat(), "end": end.isoformat(),
                "groups": {name: _metrics(records, dates, name, paths)
                           for name, paths in groups.items()}}

    def pair(end, length):
        return {"previous": period(end - timedelta(days=length), length),
                "current": period(end, length)}

    weekly = pair(through, 7)
    earlier = pair(through - timedelta(days=7), 7)
    # A review cue only. Require breadth and volume, with no fall in clicks.
    # Brand overlaps pages. Unclassified news may be seasonal.
    improved = []
    for name in ("ongoing_services", "original_reports"):
        weeks = [window["groups"][name] for window in
                 (earlier["previous"], weekly["previous"], weekly["current"])]
        if (all(row["status"] == "observed" and row["days_with_rows"] == 7 for row in weeks)
                and all(b["impressions"] > a["impressions"]
                        and b["pages_with_impressions"] > a["pages_with_impressions"]
                        and b["clicks"] >= a["clicks"] for a, b in zip(weeks, weeks[1:]))):
            improved.append(name)
    return {"faults_7_days": weekly, "previous_weekly_review": earlier,
            "recovery_28_days": pair(through, 28),
            "improved_both_weeks": improved,
            "expansion_review": "consider" if len(improved) >= 2 else "insufficient_evidence"}


def report(root, export=None, through=None):
    cohort = load_cohort()
    export = {} if export is None else export
    result = inspect(root, cohort, export.get("inspections", {}))
    result["observed_at_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    result["audit_date"] = cohort["audit_date"]
    result["sample_method"] = cohort["sample_method"]
    result["evidence"] = "Local files only unless explicit observations are provided in the offline export."
    result["review_days"] = [7, 28, 56]
    result["performance"] = (comparisons(cohort, export, through) if through else UNKNOWN)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("site", type=Path, help="Local public output directory")
    parser.add_argument("--export", type=Path, help="Offline inspection and final web-search JSON")
    parser.add_argument("--through", type=date.fromisoformat, help="Inclusive final day (YYYY-MM-DD)")
    args = parser.parse_args()
    export = json.loads(args.export.read_text(encoding="utf-8")) if args.export else {}
    if export.get("days") and not args.through:
        parser.error("--through is required with daily metrics")
    print(json.dumps(report(args.site, export, args.through), ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
