import argparse
import csv
import html
import json
import re
import sqlite3
import subprocess
import sys
import threading
import time
import webbrowser
import xml.etree.ElementTree as ET
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

import resume


ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "jobs.db"
IST = timezone(timedelta(hours=5, minutes=30))
LOCK = threading.Lock()
RUN = {"running": False, "error": ""}
STATUSES = {"new", "saved", "applied", "rejected"}
NCR = re.compile(r"\b(?:gurgaon|gurugram|delhi|ghaziabad|faridabad|ncr)\b", re.I)
NOIDA = re.compile(r"\b(?:noida|gautam buddha nagar|gautam budh nagar)\b", re.I)
BANGALORE = re.compile(r"\b(?:bangalore|bengaluru|bangaluru)\b", re.I)
ROLE_PATTERNS = {
    "Product": r"product (?:analyst|manage\w+|owner|ops|operations|intern\w*|design\w*|(?:user )?research)|\bapm\b",
    "Data & Analytics": r"data (?:analy\w+|engineer\w*|intern\w*)|business analy\w+|\banalytics\b|\bbi (?:analy\w+|developer)\b|operations analyst",
    "AI & ML": r"machine learning|data scien\w+|artificial intelligence|\b(?:ai|ml|genai)\b",
    "Cloud & DevOps": r"\bcloud\b|dev\s?ops|cloudops|platform engineer\w*|site reliability|\bsre\b|infrastructure engineer\w*",
    "Backend & Software": r"back[ -]?end|software (?:engineer\w*|develop\w*|intern\w*)|api develop\w*|full[ -]?stack|production support|(?:python|java) develop\w*",
    "Growth & Strategy": r"founder.?s office|\bgrowth\b|\bstrategy\b|operations (?:intern\w*|associate)|business operations",
}
SKILLS = ("Python", "SQL", "Excel", "Power BI", "Tableau", "Figma", "Machine Learning", "REST API", "FastAPI", "Java", "Docker", "Kubernetes", "Helm", "CI/CD", "Azure", "Prometheus", "Analytics", "Dashboards", "Product", "Strategy")


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def clean(value):
    parser = Text()
    parser.feed(html.unescape(str(value or "")))
    return " ".join(" ".join(parser.parts).split())


def now():
    return datetime.now(IST).isoformat(timespec="seconds")


@contextmanager
def connect():
    DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB, timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def init():
    with connect() as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY, source TEXT NOT NULL, company TEXT NOT NULL,
                title TEXT NOT NULL, location TEXT NOT NULL, area TEXT NOT NULL,
                url TEXT UNIQUE NOT NULL, identity TEXT UNIQUE NOT NULL,
                description TEXT NOT NULL, posted TEXT NOT NULL, first_seen TEXT NOT NULL,
                last_seen TEXT NOT NULL, category TEXT NOT NULL, level TEXT NOT NULL,
                score INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'new', notes TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS sources (
                name TEXT PRIMARY KEY, checked_at TEXT NOT NULL, state TEXT NOT NULL,
                matched INTEGER NOT NULL, detail TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        """)


def timestamp(value):
    try:
        if isinstance(value, (int, float)):
            return datetime.fromtimestamp(value / 1000, timezone.utc).isoformat()
        return datetime.fromisoformat(value.replace("Z", "+00:00")).isoformat() if value else ""
    except (ValueError, OverflowError, OSError):
        return ""


def location_areas(location):
    return [name for name, pattern in (("Noida", NOIDA), ("Rest of NCR", NCR), ("Bangalore", BANGALORE))
            if pattern.search(location)]


def make_job(company, title, location, url, description="", posted="", commitment=""):
    title, location, description = clean(title), clean(location), clean(description)
    if not title or not url or urlsplit(url).scheme != "https" or not urlsplit(url).hostname:
        return None
    # Only employer-supplied location fields qualify a job for NCR.
    areas = location_areas(location)
    if not areas:
        return None
    area = areas[0]
    role = title.lower()
    if re.search(r"\b(?:talent acquisition|recruit(?:er|ment|ing)|human resources|hr)\b", role):
        return None
    category = next((name for name, pattern in ROLE_PATTERNS.items() if re.search(pattern, role)), "Other")
    is_intern = re.search(r"\bintern(?:ship)?\b", f"{role} {commitment}", re.I)
    senior = re.search(r"\b(?:senior|sr|lead|principal|staff|director|head|vice president)\b|\b(?:deputy|assistant|general) manager\b|\b(?:ii|iii|iv|l2|l3|dm|am|agm)\b", role)
    if is_intern:
        level = "Internship"
    elif senior or re.search(r"\b(?:mid[ -]senior|senior|director|executive)\b", commitment, re.I) or re.search(r"\bmanager\b", role) and not re.search(r"\bassociate product manager\b", role):
        return None
    elif re.search(r"(?<![\d-])\b(?:[3-9]|[1-9]\d)\s*(?:\+|(?:-|–|to)\s*\d+)?\s*years?", commitment, re.I) and not re.search(r"\b[012]\s*(?:-|–|to)\s*\d+\s*years?", commitment, re.I):
        return None
    elif (re.search(r"\b(?:graduates?|fresher|junior|trainee|apprentice|entry[ -]level|early career|associate product manager)\b", f"{role} {commitment}", re.I)
          or re.search(r"\bi\b(?=\s*(?:$|[-,(]))", role)
          or re.search(r"(?<!\d)[01]\s*(?:-|–|to)\s*[12]\s*years?", f"{commitment} {description}", re.I)):
        level = "Entry level"
    elif category != "Other":
        level = "Check experience"
    else:
        return None
    if category == "Other" and not re.search(r"\b(?:ai|software|design|engineer\w*|tech\w*|research|business|data|computer)\b", role):
        return None
    score = (30 if category != "Other" else 12) + {"Internship": 30, "Entry level": 26, "Check experience": 7}[level]
    score += 15 if area == "Noida" else 8
    score += min(20, sum(4 for skill in SKILLS if re.search(r"(?<!\w)" + re.escape(skill) + r"(?!\w)", f"{title} {description}", re.I)))
    posted = timestamp(posted)
    if posted and 0 <= (datetime.now(IST).date() - datetime.fromisoformat(posted).date()).days <= 14:
        score += 5
    canonical = urlsplit(url)._replace(fragment="").geturl()
    normalized = lambda s: " ".join(re.findall(r"\w+", s.casefold()))
    identity = "|".join(map(normalized, (company, title, location)))
    return (company, company, title, location, area, canonical, identity, description[:16000], posted, category, level, score)


def get_json(url):
    if sys.platform == "darwin":
        # The system client uses macOS trust settings, unlike some Python installs.
        result = subprocess.run(
            ["/usr/bin/curl", "--disable", "--silent", "--show-error", "--compressed", "--max-time", "30",
             "--proto", "=https", "--user-agent", "NCRJobTracker/1.0 (personal job search)",
             "--header", "Accept: application/json", "--write-out", "\n%{http_code}", url],
            capture_output=True, check=False,
        )
        if result.returncode:
            raise OSError(result.stderr.decode(errors="replace").strip())
        body, _, status = result.stdout.rpartition(b"\n")
        code = int(status)
        if code != 200:
            raise HTTPError(url, code, "", None, None)
        return json.loads(body)
    req = Request(url, headers={"User-Agent": "NCRJobTracker/1.0 (personal job search)", "Accept": "application/json"})
    with urlopen(req, timeout=20) as response:
        return json.load(response)


def records(source):
    kind, board = source["type"], quote(source["board"], safe="")
    if kind == "lever":
        for item in get_json(f"https://api.lever.co/v0/postings/{board}?mode=json"):
            meta = item.get("categories", {})
            locations = meta.get("allLocations") or [meta.get("location", "")]
            yield item.get("text"), " / ".join(filter(None, locations)), item.get("hostedUrl"), item.get("descriptionPlain"), item.get("createdAt"), meta.get("commitment", "")
    elif kind == "greenhouse":
        for item in get_json(f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs?content=true")["jobs"]:
            yield item.get("title"), (item.get("location") or {}).get("name"), item.get("absolute_url"), item.get("content"), item.get("first_published", ""), ""
    elif kind == "ashby":
        for item in get_json(f"https://api.ashbyhq.com/posting-api/job-board/{board}")["jobs"]:
            if item.get("isListed") is False:
                continue
            locations = [item.get("location")] + [x.get("location") for x in item.get("secondaryLocations", [])]
            yield item.get("title"), " / ".join(filter(None, locations)), item.get("jobUrl"), item.get("descriptionPlain"), item.get("publishedAt"), item.get("employmentType", "")
    elif kind == "workable":
        for item in get_json(f"https://apply.workable.com/api/v1/widget/accounts/{board}?details=true")["jobs"]:
            places = [", ".join(filter(None, (loc.get("city"), loc.get("region"), loc.get("country"))))
                      for loc in item.get("locations", []) if not loc.get("hidden")]
            if not item.get("locations"):
                places = [", ".join(filter(None, (item.get("city"), item.get("state"), item.get("country"))))]
            description = " ".join(str(item.get(key) or "") for key in ("description", "requirements"))
            commitment = " ".join(str(item.get(key) or "") for key in ("employment_type", "experience"))
            yield item.get("title"), " / ".join(filter(None, places)), item.get("url"), description, item.get("published_on"), commitment
    elif kind == "smartrecruiters":
        offset = 0
        while True:
            params = urlencode({"country": "in", "limit": 100, "offset": offset})
            page = get_json(f"https://api.smartrecruiters.com/v1/companies/{board}/postings?{params}")
            for item in page["content"]:
                loc = item.get("location") or {}
                level = item.get("experienceLevel") or {}
                employment = item.get("typeOfEmployment") or {}
                expected = next((field.get("valueLabel", "") for field in item.get("customField", [])
                                 if field.get("fieldLabel") == "Total Experience Expected"), "")
                job_id = item.get("id")
                yield item.get("name"), ", ".join(filter(None, (loc.get("city"), loc.get("region")))), f"https://jobs.smartrecruiters.com/{board}/{job_id}" if job_id else "", "", item.get("releasedDate"), f"{level.get('label', '')} {employment.get('label', '')} {expected}"
            offset += len(page["content"])
            if not page["content"] or offset >= page["totalFound"]:
                break
            if offset >= 500:
                raise ValueError("Feed exceeded the page limit; saved jobs were left unchanged.")
            time.sleep(0.5)
    else:
        raise ValueError("Unknown source format")


def fetch(source):
    try:
        jobs = [job for row in records(source) if (job := make_job(source["company"], *row))]
        return source["company"], jobs, "OK", ""
    except HTTPError as exc:
        state = "Unavailable" if exc.code in (401, 403, 429) else "Could not check"
        return source["company"], [], state, f"Source returned HTTP {exc.code}."
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        return source["company"], [], "Could not check", str(exc)[:180]


def run_refresh():
    try:
        sources = json.loads((ROOT / "sources.json").read_text())
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(pool.map(fetch, sources))
        checked = now()
        with connect() as db:
            for name, jobs, state, detail in results:
                if state == "OK":
                    db.execute("UPDATE jobs SET active=0 WHERE source=?", (name,))
                    for job in jobs:
                        same = db.execute("SELECT id, identity FROM jobs WHERE url=? OR identity=? ORDER BY (url=?) DESC", (job[5], job[6], job[5])).fetchall()
                        old = same[0] if same else None
                        if len(same) > 1:
                            # Keep the established records when a provider reuses a URL.
                            job = (*job[:6], old["identity"], *job[7:])
                        if old:
                            db.execute("""UPDATE jobs SET source=?, company=?, title=?, location=?, area=?,
                                url=?, identity=?, description=?, posted=?, category=?, level=?, score=?,
                                last_seen=?, active=1 WHERE id=?""", (*job, checked, old["id"]))
                        else:
                            db.execute("""INSERT INTO jobs (source,company,title,location,area,url,identity,
                                description,posted,category,level,score,first_seen,last_seen)
                                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (*job, checked, checked))
                db.execute("REPLACE INTO sources VALUES (?,?,?,?,?)", (name, checked, state, len(jobs), detail))
            db.execute("REPLACE INTO settings VALUES ('last_refresh',?)", (checked,))
        return results
    except Exception as exc:
        with LOCK:
            RUN["error"] = str(exc)[:200]
        return []
    finally:
        with LOCK:
            RUN["running"] = False


def start_refresh():
    with LOCK:
        if RUN["running"]:
            return False
        RUN.update(running=True, error="")
    threading.Thread(target=run_refresh, daemon=True).start()
    return True


def snapshot():
    with connect() as db:
        jobs = [dict(row) for row in db.execute("SELECT * FROM jobs WHERE active OR status IN ('saved','applied') ORDER BY first_seen DESC, id DESC")]
        sources = [dict(row) for row in db.execute("SELECT * FROM sources ORDER BY name")]
        checked = db.execute("SELECT value FROM settings WHERE key='last_refresh'").fetchone()
        stored = db.execute("SELECT value FROM settings WHERE key='resume_profile'").fetchone()
    profile = json.loads(stored[0]) if stored else None
    for job in jobs:
        job["areas"] = location_areas(job["location"])
        if profile:
            job["resume_score"], job["resume_matches"] = resume.rank(job, profile)
    with LOCK:
        state = RUN.copy()
    return dict(jobs=jobs, sources=sources, resume=profile, checked=checked[0] if checked else "", today=now()[:10], **state)


def daily():
    while True:
        with connect() as db:
            checked = db.execute("SELECT value FROM settings WHERE key='last_refresh'").fetchone()
        if not checked or checked[0][:10] != now()[:10]:
            start_refresh()
        time.sleep(60)


class Handler(BaseHTTPRequestHandler):
    def send(self, status, content, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)

    def json(self, status, data):
        self.send(status, json.dumps(data).encode(), "application/json")

    def do_GET(self):
        if not self.allowed_host():
            self.json(403, {"error": "Request not allowed"})
            return
        path = urlsplit(self.path).path
        files = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"), "/app.js": ("app.js", "text/javascript"), "/icon.svg": ("icon.svg", "image/svg+xml")}
        if path in files:
            name, content_type = files[path]
            self.send(200, (ROOT / "web" / name).read_bytes(), content_type + "; charset=utf-8")
        elif path == "/api/jobs":
            self.json(200, snapshot())
        else:
            self.json(404, {"error": "Not found"})

    def allowed_host(self):
        allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        return self.headers.get("Host") in allowed

    def do_POST(self):
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        if not self.allowed_host() or origin and origin != f"http://{host}":
            self.json(403, {"error": "Request not allowed"})
            return
        if self.path == "/api/resume" and self.headers.get_content_type() == "application/octet-stream":
            if origin != f"http://{host}":
                self.json(403, {"error": "Request not allowed"})
                return
            self.upload_resume()
            return
        if self.headers.get_content_type() != "application/json":
            self.json(403, {"error": "Request not allowed"})
            return
        if self.path == "/api/resume/remove":
            with connect() as db:
                db.execute("DELETE FROM settings WHERE key='resume_profile'")
            self.json(200, {"removed": True})
            return
        if self.path == "/api/refresh":
            self.json(202, {"started": start_refresh()})
            return
        match = re.fullmatch(r"/api/jobs/(\d{1,12})", self.path)
        if not match:
            self.json(404, {"error": "Not found"})
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 32000:
                raise ValueError
            data = json.loads(self.rfile.read(size))
            status, notes = data.get("status"), data.get("notes")
            if status not in STATUSES or not isinstance(notes, str) or len(notes) > 4000:
                raise ValueError
        except (ValueError, AttributeError, TypeError):
            self.json(400, {"error": "Invalid job update"})
            return
        with connect() as db:
            count = db.execute("UPDATE jobs SET status=?, notes=? WHERE id=?", (status, notes, int(match[1]))).rowcount
        self.json(200 if count else 404, {"updated": bool(count)})

    def upload_resume(self):
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            size = 0
        if not 0 < size <= resume.MAX_BYTES:
            self.json(400, {"error": "Choose a non-empty resume under 5 MB."})
            return
        try:
            self.connection.settimeout(15)
            text = resume.read_resume(self.headers.get("X-Resume-Type", ""), self.rfile.read(size))
            profile = resume.profile_from_text(text, ROLE_PATTERNS)
        except (zipfile.BadZipFile, ET.ParseError, KeyError, OSError, subprocess.TimeoutExpired, UnicodeError):
            self.json(400, {"error": "Could not read this file. Try a text-based PDF, DOCX or UTF-8 TXT file."})
            return
        except ValueError as exc:
            self.json(400, {"error": str(exc)})
            return
        with connect() as db:
            db.execute("REPLACE INTO settings VALUES ('resume_profile',?)", (json.dumps(profile),))
        self.json(200, {"resume": profile})

    def log_message(self, *_):
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", choices=["dashboard", "scrape", "source-status", "export"], default="dashboard")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    init()
    if args.command == "scrape":
        results = run_refresh()
        for name, jobs, state, detail in results:
            print(f"{name}: {state}; {len(jobs)} matched {detail}")
        if not any(row[2] == "OK" for row in results):
            raise SystemExit(RUN["error"] or "No live sources could be checked.")
    elif args.command == "source-status":
        for source in snapshot()["sources"]:
            print(f"{source['name']}: {source['state']} | {source['matched']} matches | {source['checked_at']} {source['detail']}")
    elif args.command == "export":
        fields = ["title", "company", "location", "category", "level", "score", "posted", "first_seen", "url", "status", "notes"]
        path = DB.parent / "jobs.csv"
        with path.open("w", newline="", encoding="utf-8-sig") as out:
            writer = csv.DictWriter(out, fieldnames=fields)
            writer.writeheader()
            for job in snapshot()["jobs"]:
                writer.writerow({field: "'" + value if isinstance(value := job[field], str) and value.lstrip().startswith(("=", "+", "-", "@")) else value for field in fields})
        print(path)
    else:
        try:
            server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
        except OSError as exc:
            import errno
            if exc.errno != errno.EADDRINUSE:
                raise
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        with server:
            threading.Thread(target=daily, daemon=True).start()
            url = f"http://127.0.0.1:{server.server_port}"
            print(f"NCR Job Tracker: {url}", flush=True)
            if args.open:
                webbrowser.open(url)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
