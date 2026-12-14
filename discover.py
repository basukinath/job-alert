#!/usr/bin/env python3
"""Find which candidate companies have open jobs in India, and add them to data/config.json.

Reads data/candidates.json ({"greenhouse": [...slugs], "lever": [...], "ashby": [...],
"smartrecruiters": [...], "workday": [...careers URLs]}) plus the built-in directory of
job_alert.py, checks each board's public job feed, and keeps every company that has at least
one job located in India (or remote in India). Writes data/discovery.md with the results.
Standard library only. Run on GitHub Actions: python discover.py
"""
import json
import os
import re
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
DIRECTORY_URL = "https://raw.githubusercontent.com/perryvegehan/job-alert/main/companies.json"

INDIA = re.compile(r"\b(india|hyderabad|secunderabad|bengaluru|bangalore|pune|mumbai|chennai|gurgaon|"
                   r"gurugram|noida|delhi|kolkata|ahmedabad|jaipur|kochi|trivandrum|"
                   r"thiruvananthapuram|coimbatore|indore|chandigarh|mohali|vadodara)\b", re.I)
HYD = re.compile(r"\b(hyderabad|secunderabad|telangana)\b", re.I)
JAVA = re.compile(r"\b(java|spring|backend|back-end|back end|software engineer|software developer|sde)\b", re.I)


def get(url, data=None):
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": UA, "Accept": "application/json",
        **({"Content-Type": "application/json"} if data else {})})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def summarize(jobs):
    """jobs: list of (title, location_text). Returns counts."""
    india = [(t, l) for t, l in jobs if INDIA.search(l or "")]
    return {
        "total": len(jobs),
        "india": len(india),
        "hyd": sum(1 for t, l in india if HYD.search(l or "")),
        "java_india": sum(1 for t, l in india if JAVA.search(t or "")),
    }


def check_greenhouse(slug):
    d = get(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs")
    jobs = [(j.get("title"), (j.get("location") or {}).get("name", "")) for j in d.get("jobs", [])]
    name = slug
    try:
        name = get(f"https://boards-api.greenhouse.io/v1/boards/{slug}").get("name") or slug
    except Exception:
        pass
    return name, f"https://job-boards.greenhouse.io/{slug}", summarize(jobs)


def check_lever(slug):
    d = get(f"https://api.lever.co/v0/postings/{slug}?mode=json")
    jobs = []
    for j in d:
        cats = j.get("categories") or {}
        locs = " ; ".join([cats.get("location") or ""] + list(cats.get("allLocations") or []))
        jobs.append((j.get("text"), locs + " " + (j.get("country") or "")))
    return slug, f"https://jobs.lever.co/{slug}", summarize(jobs)


def check_ashby(slug):
    d = get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
    jobs = []
    for j in d.get("jobs", []):
        locs = [j.get("location") or ""] + [s.get("location") or "" for s in j.get("secondaryLocations") or []]
        addr = ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or ""
        jobs.append((j.get("title"), " ; ".join(locs) + " " + addr))
    return slug, f"https://jobs.ashbyhq.com/{slug}", summarize(jobs)


def check_smartrecruiters(slug):
    jobs, offset, name = [], 0, slug
    while offset < 1000:
        d = get(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset={offset}")
        content = d.get("content", [])
        for j in content:
            loc = j.get("location") or {}
            name = (j.get("company") or {}).get("name") or name
            jobs.append((j.get("name"), " ".join(str(loc.get(k) or "") for k in ("city", "region", "country"))
                         + (" india" if (loc.get("country") or "").lower() == "in" else "")))
        if len(content) < 100:
            break
        offset += 100
    if not jobs:
        raise ValueError("no postings")
    return name, f"https://jobs.smartrecruiters.com/{slug}", summarize(jobs)


def check_workday(url):
    m = re.match(r"https://([^.]+)\.(wd\d+)\.myworkday(?:jobs|site)\.com/(?:[a-z]{2}-[A-Z]{2}/)?([^/?#]+)", url)
    if not m:
        raise ValueError("not a Workday careers URL")
    tenant, wd, site = m.groups()
    api = f"https://{tenant}.{wd}.myworkdayjobs.com/wday/cxs/{tenant}/{site}/jobs"
    body = json.dumps({"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "india"}).encode()
    d = get(api, body)
    posts = d.get("jobPostings", [])
    jobs = [(p.get("title"), p.get("locationsText") or "") for p in posts]
    s = summarize(jobs)
    s["total"] = d.get("total", len(posts))
    s["india"] = max(s["india"], d.get("total", 0) if posts else 0)
    return tenant, url, s


CHECKERS = {"greenhouse": check_greenhouse, "lever": check_lever, "ashby": check_ashby,
            "smartrecruiters": check_smartrecruiters, "workday": check_workday}


def directory_candidates():
    """Candidates from job_alert.py's built-in directory, as (ats, key, display name)."""
    out = []
    try:
        entries = get(DIRECTORY_URL)["companies"]
    except Exception as e:
        print(f"(directory download failed: {e})")
        return out
    for c in entries:
        urls = c.get("urls") or ([c["url"]] if c.get("url") else [])
        for u in urls:
            m = re.search(r"greenhouse\.io/([^/?#]+)", u) and ("greenhouse", re.search(r"greenhouse\.io/([^/?#]+)", u).group(1))
            m = m or (re.search(r"jobs\.lever\.co/([^/?#]+)", u) and ("lever", re.search(r"jobs\.lever\.co/([^/?#]+)", u).group(1)))
            m = m or (re.search(r"jobs\.ashbyhq\.com/([^/?#]+)", u) and ("ashby", re.search(r"jobs\.ashbyhq\.com/([^/?#]+)", u).group(1)))
            m = m or (re.search(r"smartrecruiters\.com/([^/?#]+)", u) and ("smartrecruiters", re.search(r"smartrecruiters\.com/([^/?#]+)", u).group(1)))
            m = m or ("myworkday" in u and ("workday", u))
            if m:
                out.append((m[0], m[1], c["name"]))
    return out


def main():
    cand = json.load(open(os.path.join(DATA, "candidates.json")))
    todo = {}  # (ats, key) -> display name or None
    for ats in CHECKERS:
        for key in cand.get(ats, []):
            todo.setdefault((ats, key), None)
    for ats, key, name in directory_candidates():
        todo[(ats, key)] = name

    cfg_path = os.path.join(DATA, "config.json")
    cfg = json.load(open(cfg_path))
    have_urls = {u.rstrip("/").lower() for c in cfg["companies"]
                 for u in (c.get("urls") or [c.get("url") or ""]) if u}
    have_names = {c["name"].lower() for c in cfg["companies"]}

    def run(item):
        (ats, key), name = item
        try:
            got_name, url, s = CHECKERS[ats](key)
            if not name and got_name == key:
                got_name = key.replace("-", " ").replace("_", " ").title()
            return ats, key, name or got_name, url, s, None
        except Exception as e:
            return ats, key, name or key, None, None, str(e)[:80]

    non_wd = [i for i in todo.items() if i[0][0] != "workday"]
    wd = [i for i in todo.items() if i[0][0] == "workday"]
    results = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        results += list(ex.map(run, non_wd))
    for i in wd:  # Workday rate-limits: one at a time, slowly
        results.append(run(i))
        time.sleep(4)

    added, rows, failed = [], [], []
    for ats, key, name, url, s, err in results:
        if err:
            failed.append(f"| {name} | {ats} | {err} |")
            continue
        rows.append((s["hyd"], s["java_india"], s["india"], name, ats, s["total"]))
        if s["india"] > 0 and url.rstrip("/").lower() not in have_urls and name.lower() not in have_names:
            cfg["companies"].append({"name": name, "url": url, "careers": ""})
            have_urls.add(url.rstrip("/").lower())
            have_names.add(name.lower())
            added.append(name)

    json.dump(cfg, open(cfg_path, "w"), indent=2)
    rows.sort(reverse=True)
    with open(os.path.join(DATA, "discovery.md"), "w") as f:
        f.write(f"# Discovery results\n\nChecked {len(results)} boards. Added {len(added)} new companies "
                f"with India jobs. Watching {len(cfg['companies'])} companies in total.\n\n")
        f.write("| Company | Site | Hyderabad jobs | Java/backend jobs in India | India jobs | All jobs |\n|---|---|---|---|---|---|\n")
        for hyd, jv, ind, name, ats, total in rows:
            f.write(f"| {name} | {ats} | {hyd} | {jv} | {ind} | {total} |\n")
        f.write("\n## Could not be read (wrong slug, no board, or blocked)\n\n| Company | Site | Error |\n|---|---|---|\n")
        f.write("\n".join(failed) + "\n")
    print(f"Checked {len(results)}; added {len(added)}: {', '.join(added)}")
    print(f"Failed {len(failed)}. Watching {len(cfg['companies'])} companies.")


if __name__ == "__main__":
    sys.exit(main())
