import math
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .analyzer import CATEGORIES, VALID_SEVERITIES, analyze_report
from .auth import COOKIE_NAME, create_session, destroy_session, session_valid, verify_password
from .db import BASE_DIR, OPEN_STATUSES, STATUSES, UPLOAD_DIR, connect, get_db, init_db, query_all, query_one
from .duplicates import find_similar_reports

DEPARTMENTS = list(dict.fromkeys(CATEGORIES.values()))

app = FastAPI(title="CivicFix", docs_url=None, redoc_url=None)
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
UPLOAD_DIR.mkdir(exist_ok=True)
app.mount("/uploads", StaticFiles(directory=str(UPLOAD_DIR)), name="uploads")

ALLOWED_PHOTO_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
MAX_PHOTO_BYTES = 10 * 1024 * 1024


@app.on_event("startup")
def startup() -> None:
    init_db()


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def fmt_dt(value: str | None) -> str:
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(value)
        return dt.strftime("%b %d, %Y %H:%M")
    except ValueError:
        return value


templates.env.filters["dt"] = fmt_dt


def db_conn():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


Db = Depends(db_conn)


# ---------------------------------------------------------------- public pages


@app.get("/")
def home(request: Request):
    stats = {
        "total": query_one("SELECT COUNT(*) c FROM reports")["c"],
        "resolved": query_one("SELECT COUNT(*) c FROM reports WHERE status = 'Resolved'")["c"],
        "open": query_one(
            "SELECT COUNT(*) c FROM reports WHERE status IN (%s)"
            % ",".join("?" * len(OPEN_STATUSES)),
            tuple(OPEN_STATUSES),
        )["c"],
    }
    return templates.TemplateResponse(request, "index.html", {"stats": stats})


@app.get("/track")
def track_page(request: Request, code: str = ""):
    report = None
    events = []
    searched = bool(code.strip())
    if searched:
        row = query_one("SELECT * FROM reports WHERE code = ?", (code.strip().upper(),))
        if row:
            report = dict(row)
            events = query_all(
                "SELECT * FROM events WHERE report_id = ? AND is_public = 1 ORDER BY created_at",
                (row["id"],),
            )
            events = [dict(e) for e in events]
    return templates.TemplateResponse(
        request, "track.html",
        {"report": report, "events": events, "searched": searched, "code": code},
    )


# ---------------------------------------------------------------- public api


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/reports")
async def create_report(
    description: str = Form(...),
    address: str = Form(""),
    latitude: str = Form(""),
    longitude: str = Form(""),
    contact_name: str = Form(""),
    contact_email: str = Form(""),
    contact_phone: str = Form(""),
    photo: UploadFile | None = File(None),
):
    description = description.strip()
    if len(description) < 10:
        return JSONResponse(status_code=400, content={"ok": False, "error": "Description must be at least 10 characters."})
    if len(description) > 4000:
        description = description[:4000]

    lat = _parse_coord(latitude)
    lng = _parse_coord(longitude)
    if (latitude.strip() and lat is None) or (longitude.strip() and lng is None):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Invalid coordinates."})
    if (lat is None) != (lng is None):
        return JSONResponse(status_code=400, content={"ok": False, "error": "Provide both latitude and longitude."})

    photo_path = ""
    if photo and photo.filename:
        ext = Path(photo.filename).suffix.lower()
        if ext not in ALLOWED_PHOTO_EXTS:
            return JSONResponse(status_code=400, content={"ok": False, "error": f"Photo type {ext or '(none)'} not allowed."})
        contents = await photo.read()
        if len(contents) > MAX_PHOTO_BYTES:
            return JSONResponse(status_code=400, content={"ok": False, "error": "Photo exceeds 10 MB limit."})
        photo_path = f"{uuid.uuid4().hex}{ext}"
        (UPLOAD_DIR / photo_path).write_bytes(contents)

    analysis = analyze_report(description, address, photo_provided=bool(photo_path))
    suggestions = find_similar_reports(description, lat, lng, address)

    now = _now_iso()
    code = _new_code()

    suggested_dup_id = suggestions[0]["id"] if suggestions and suggestions[0]["score"] >= 0.72 else None
    suggested_dup_score = suggestions[0]["score"] if suggestions else None

    with get_db() as conn:
        cur = conn.execute(
            """INSERT INTO reports (
                code, created_at, updated_at, status, category, department, severity,
                severity_score, description, address, latitude, longitude,
                contact_name, contact_email, contact_phone, photo_path,
                ai_summary, ai_source, suggested_duplicate_of, suggested_duplicate_score
            ) VALUES (?, ?, ?, 'Submitted', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                code, now, now, analysis["category"], analysis["department"], analysis["severity"],
                analysis["severity_score"], description, address.strip(), lat, lng,
                contact_name.strip(), contact_email.strip(), contact_phone.strip(), photo_path,
                analysis["summary"], analysis["source"], suggested_dup_id, suggested_dup_score,
            ),
        )
        report_id = cur.lastrowid
        if analysis["provider"] == "heuristics":
            provenance = "auto-analysis (rule-based)"
        else:
            provenance = f"AI triage via {analysis['provider']}"
            if analysis.get("fallback_used"):
                provenance += " after failover"
        detail = f"Report created via resident portal ({provenance})."
        conn.execute(
            "INSERT INTO events (report_id, created_at, kind, actor, detail) VALUES (?, ?, 'created', 'resident', ?)",
            (report_id, now, detail),
        )
        if suggested_dup_id is not None:
            dup = query_one("SELECT code FROM reports WHERE id = ?", (suggested_dup_id,))
            if dup:
                conn.execute(
                    "INSERT INTO events (report_id, created_at, kind, actor, detail) VALUES (?, ?, 'duplicate_flag', 'system', ?)",
                    (report_id, now, f"Auto-flagged as possible duplicate of {dup['code']} (similarity {suggested_dup_score:.0%})."),
                )

    return {
        "ok": True,
        "code": code,
        "track_url": f"/track?code={quote(code)}",
        "analysis": analysis,
        "duplicate_suggestions": suggestions,
    }


@app.get("/api/reports/{code}")
def get_report(code: str):
    row = query_one("SELECT * FROM reports WHERE code = ?", (code.strip().upper(),))
    if not row:
        return JSONResponse(status_code=404, content={"ok": False, "error": "Report not found."})
    r = dict(row)
    for key in ("contact_name", "contact_email", "contact_phone", "latitude", "longitude"):
        r.pop(key, None)
    events = query_all(
        "SELECT created_at, kind, actor, detail FROM events WHERE report_id = ? AND is_public = 1 ORDER BY created_at",
        (row["id"],),
    )
    r["events"] = [dict(e) for e in events]
    return {"ok": True, "report": r}


# ---------------------------------------------------------------- admin auth


@app.get("/admin/login")
def admin_login_page(request: Request):
    if _is_admin(request):
        return RedirectResponse("/admin", status_code=303)
    return templates.TemplateResponse(request, "admin/login.html", {"error": ""})


@app.post("/admin/login")
def admin_login(request: Request, password: str = Form("")):
    if not verify_password(password):
        return templates.TemplateResponse(request, "admin/login.html", {"error": "Incorrect password."}, status_code=401)
    token = create_session()
    resp = RedirectResponse("/admin", status_code=303)
    resp.set_cookie(COOKIE_NAME, token, httponly=True, samesite="lax", max_age=7 * 24 * 3600)
    return resp


@app.post("/admin/logout")
def admin_logout(request: Request):
    destroy_session(request.cookies.get(COOKIE_NAME))
    resp = RedirectResponse("/", status_code=303)
    resp.delete_cookie(COOKIE_NAME)
    return resp


def _is_admin(request: Request) -> bool:
    return session_valid(request.cookies.get(COOKIE_NAME))


# ---------------------------------------------------------------- admin pages


@app.get("/admin")
def admin_dashboard(
    request: Request,
    status: str = "",
    category: str = "",
    severity: str = "",
    q: str = "",
    page: int = 1,
):
    if not _is_admin(request):
        return RedirectResponse("/admin/login", status_code=303)

    where, params = [], []
    if status in STATUSES:
        where.append("status = ?")
        params.append(status)
    if category in CATEGORIES:
        where.append("category = ?")
        params.append(category)
    if severity in VALID_SEVERITIES:
        where.append("severity = ?")
        params.append(severity)
    if q.strip():
        term = f"%{q.strip()}%"
        where.append("(code LIKE ? OR description LIKE ? OR address LIKE ? OR category LIKE ? OR department LIKE ?)")
        params += [term] * 5
    clause = ("WHERE " + " AND ".join(where)) if where else ""

    per_page = 25
    total = query_one(f"SELECT COUNT(*) c FROM reports {clause}", tuple(params))["c"]
    total_pages = max(math.ceil(total / per_page), 1)
    page = min(max(page, 1), total_pages)

    rows = query_all(
        f"SELECT * FROM reports {clause} ORDER BY created_at DESC LIMIT ? OFFSET ?",
        (*params, per_page, (page - 1) * per_page),
    )

    open_ph = ",".join("?" * len(OPEN_STATUSES))
    stats = {
        "total": query_one("SELECT COUNT(*) c FROM reports")["c"],
        "open": query_one(f"SELECT COUNT(*) c FROM reports WHERE status IN ({open_ph})", tuple(OPEN_STATUSES))["c"],
        "critical_open": query_one(
            f"SELECT COUNT(*) c FROM reports WHERE severity = 'Critical' AND status IN ({open_ph})",
            tuple(OPEN_STATUSES),
        )["c"],
        "by_status": {s: 0 for s in STATUSES},
        "by_category": [],
        "daily": [],
        "avg_resolution_days": None,
    }
    for r in query_all("SELECT status, COUNT(*) c FROM reports GROUP BY status"):
        stats["by_status"][r["status"]] = r["c"]
    cat_rows = query_all(
        "SELECT category, COUNT(*) c FROM reports GROUP BY category ORDER BY c DESC"
    )
    stats["by_category"] = [dict(r) for r in cat_rows]
    resolved_row = query_one(
        "SELECT AVG(julianday(updated_at) - julianday(created_at)) a FROM reports WHERE status = 'Resolved'"
    )
    if resolved_row and resolved_row["a"] is not None:
        stats["avg_resolution_days"] = round(resolved_row["a"], 1)

    today = datetime.now(timezone.utc).date()
    daily_counts = {}
    start = today - timedelta(days=13)
    for r in query_all("SELECT substr(created_at, 1, 10) d, COUNT(*) c FROM reports GROUP BY d"):
        try:
            d = datetime.fromisoformat(r["d"]).date()
        except ValueError:
            continue
        daily_counts[d] = r["c"]
    max_daily = 0
    for i in range(14):
        day = start + timedelta(days=i)
        count = daily_counts.get(day, 0)
        max_daily = max(max_daily, count)
        stats["daily"].append({"day": day.strftime("%m/%d"), "count": count})

    dup_flagged = query_all(
        """SELECT r.id, r.code, r.suggested_duplicate_of, r.suggested_duplicate_score, o.code AS orig_code
           FROM reports r JOIN reports o ON o.id = r.suggested_duplicate_of
           WHERE r.duplicate_of IS NULL AND r.status NOT IN ('Resolved', 'Rejected')
           ORDER BY r.suggested_duplicate_score DESC LIMIT 5"""
    )

    qs = {k: v for k, v in {"status": status, "category": category, "severity": severity, "q": q}.items() if v}
    return templates.TemplateResponse(
        request, "admin/dashboard.html",
        {
            "reports": rows,
            "stats": stats,
            "statuses": STATUSES,
            "categories": list(CATEGORIES),
            "severities": VALID_SEVERITIES,
            "filters": {"status": status, "category": category, "severity": severity, "q": q},
            "dup_flagged": dup_flagged,
            "page": page,
            "total_pages": total_pages,
            "total": total,
            "query_string": "&".join(f"{k}={quote(str(v))}" for k, v in qs.items()),
        },
    )


@app.get("/admin/reports/{report_id}")
def admin_report_detail(request: Request, report_id: int):
    if not _is_admin(request):
        return RedirectResponse("/admin/login", status_code=303)
    row = query_one("SELECT * FROM reports WHERE id = ?", (report_id,))
    if not row:
        return RedirectResponse("/admin", status_code=303)
    report = dict(row)
    events = [
        dict(e)
        for e in query_all(
            "SELECT * FROM events WHERE report_id = ? ORDER BY created_at", (report_id,)
        )
    ]
    suggestions = find_similar_reports(
        row["description"], row["latitude"], row["longitude"], row["address"], exclude_id=row["id"]
    )
    duplicates_of_this = query_all(
        "SELECT id, code, status, created_at FROM reports WHERE duplicate_of = ?", (row["id"],)
    )
    original = None
    if row["duplicate_of"]:
        original = query_one(
            "SELECT id, code, status FROM reports WHERE id = ?", (row["duplicate_of"],)
        )
    return templates.TemplateResponse(
        request, "admin/report_detail.html",
        {
            "r": report,
            "events": events,
            "suggestions": suggestions,
            "duplicates_of_this": duplicates_of_this,
            "original": dict(original) if original else None,
            "statuses": STATUSES,
            "departments": DEPARTMENTS,
        },
    )


@app.post("/admin/reports/{report_id}/update")
def admin_update_report(
    request: Request,
    report_id: int,
    status: str = Form(""),
    department: str = Form(""),
):
    if not _is_admin(request):
        return RedirectResponse("/admin/login", status_code=303)
    row = query_one("SELECT * FROM reports WHERE id = ?", (report_id,))
    if not row:
        return RedirectResponse("/admin", status_code=303)

    now = _now_iso()
    with get_db() as conn:
        if status and status != row["status"] and status in STATUSES:
            conn.execute(
                "UPDATE reports SET status = ?, updated_at = ? WHERE id = ?", (status, now, report_id)
            )
            conn.execute(
                "INSERT INTO events (report_id, created_at, kind, actor, detail) VALUES (?, ?, 'status', 'admin', ?)",
                (report_id, now, f"Status changed from '{row['status']}' to '{status}'."),
            )
        if department and department != row["department"]:
            dept = department if department in DEPARTMENTS else department.strip()
            conn.execute(
                "UPDATE reports SET department = ?, updated_at = ? WHERE id = ?", (dept, now, report_id)
            )
            conn.execute(
                "INSERT INTO events (report_id, created_at, kind, actor, detail) VALUES (?, ?, 'assignment', 'admin', ?)",
                (report_id, now, f"Assigned to {dept}."),
            )
    return RedirectResponse(f"/admin/reports/{report_id}", status_code=303)


@app.post("/admin/reports/{report_id}/notes")
def admin_add_note(
    request: Request,
    report_id: int,
    note: str = Form(""),
    is_public: str = Form(""),
):
    if not _is_admin(request):
        return RedirectResponse("/admin/login", status_code=303)
    note = note.strip()
    if note:
        with get_db() as conn:
            conn.execute(
                "INSERT INTO events (report_id, created_at, kind, actor, detail, is_public) VALUES (?, ?, 'note', 'admin', ?, ?)",
                (report_id, _now_iso(), note, 1 if is_public else 0),
            )
            conn.execute("UPDATE reports SET updated_at = ? WHERE id = ?", (_now_iso(), report_id))
    return RedirectResponse(f"/admin/reports/{report_id}", status_code=303)


@app.post("/admin/reports/{report_id}/set-duplicate")
def admin_set_duplicate(
    request: Request,
    report_id: int,
    duplicate_of: str = Form(""),
):
    if not _is_admin(request):
        return RedirectResponse("/admin/login", status_code=303)
    now = _now_iso()
    with get_db() as conn:
        if duplicate_of.strip():
            try:
                target_id = int(duplicate_of)
            except ValueError:
                return RedirectResponse(f"/admin/reports/{report_id}", status_code=303)
            if target_id != report_id:
                target = query_one("SELECT code FROM reports WHERE id = ?", (target_id,))
                if target:
                    conn.execute(
                        "UPDATE reports SET duplicate_of = ?, status = 'Rejected', updated_at = ? WHERE id = ?",
                        (target_id, now, report_id),
                    )
                    conn.execute(
                        "INSERT INTO events (report_id, created_at, kind, actor, detail) VALUES (?, ?, 'duplicate', 'admin', ?)",
                        (report_id, now, f"Confirmed as duplicate of {target['code']}; closed."),
                    )
        else:
            conn.execute(
                "UPDATE reports SET duplicate_of = NULL, updated_at = ? WHERE id = ?", (now, report_id)
            )
    return RedirectResponse(f"/admin/reports/{report_id}", status_code=303)


# ---------------------------------------------------------------- helpers


def _parse_coord(raw: str) -> float | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    if not (-180 <= value <= 180):
        return None
    return value


def _new_code() -> str:
    while True:
        code = f"CF-{secrets.token_hex(3).upper()}"
        if not query_one("SELECT 1 FROM reports WHERE code = ?", (code,)):
            return code


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
