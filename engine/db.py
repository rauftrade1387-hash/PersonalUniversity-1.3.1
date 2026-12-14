import sqlite3, os, json, hashlib, shutil, datetime, logging, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _pick_data_dir():
    """Choose a WRITABLE data directory.

    On Android the app's Python payload lives inside the APK, which is read-only;
    mkdir there raises and the whole engine dies before it can serve a single
    request. So: explicit override first, then a writable app-private dir, and
    only then the portable ./store next to the code.
    """
    candidates = []
    if os.environ.get("PU_DATA_DIR"):
        candidates.append(Path(os.environ["PU_DATA_DIR"]))
    # portable store next to the code (desktop/Windows zip) — but only if the
    # install directory itself is writable, which it is not inside an APK.
    candidates.append(ROOT / "store")
    android_private = os.environ.get("ANDROID_PRIVATE")
    if android_private:
        candidates.append(Path(android_private) / "pu")
    for env in ("HOME", "USERPROFILE", "APPDATA"):
        v = os.environ.get(env)
        if v:
            candidates.append(Path(v) / "personal_university")
    candidates.append(Path.home() / "personal_university")
    errors = []
    for c in candidates:
        try:
            c.mkdir(parents=True, exist_ok=True)
            probe = c / ".write_test"
            probe.write_text("ok", encoding="utf-8")
            probe.unlink(missing_ok=True)
            return c
        except Exception as e:            # noqa: BLE001 - any OS error means "try next"
            errors.append(f"{c}: {type(e).__name__}")
    raise RuntimeError("no writable data directory: " + "; ".join(errors))


DATA = _pick_data_dir()
DB_PATH = DATA / "pu.db"
BACKUP_DIR = DATA / "backups"
try:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    _probe = BACKUP_DIR / ".w"
    _probe.write_text("ok", encoding="utf-8")
    _probe.unlink(missing_ok=True)
except OSError:
    # fall back to the data dir itself so backups never disappear entirely
    BACKUP_DIR = DATA
AUDIT = DATA / "audit.log"
logger = logging.getLogger("pu")


def use_data_dir(path):
    """Point every on-disk store at a directory the caller KNOWS is writable.

    The Android host calls this before serving, because the engine cannot infer
    app-private storage from its own __file__ (which lives in the APK).
    """
    global DATA, DB_PATH, BACKUP_DIR, AUDIT
    d = Path(path)
    d.mkdir(parents=True, exist_ok=True)
    probe = d / ".write_test"
    probe.write_text("ok", encoding="utf-8")
    probe.unlink(missing_ok=True)
    DATA = d
    DB_PATH = d / "pu.db"
    AUDIT = d / "audit.log"
    BACKUP_DIR = d / "backups"
    try:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        _p = BACKUP_DIR / ".w"
        _p.write_text("ok", encoding="utf-8")
        _p.unlink(missing_ok=True)
    except OSError:
        BACKUP_DIR = d
    _reset_logging()
    return str(d)


def _reset_logging():
    for h in list(logger.handlers):
        logger.removeHandler(h)
        try:
            h.close()
        except Exception:
            pass
    try:
        fh = logging.FileHandler(AUDIT, encoding="utf-8")
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
        logger.addHandler(fh)
    except Exception:
        logger.addHandler(logging.StreamHandler())
    logger.setLevel(logging.INFO)


_reset_logging()


def audit(event, level="INFO", **detail):
    """Never raise: logging must not be able to break a request."""
    try:
        logger.log(getattr(logging, level), f"{event} {json.dumps(detail, ensure_ascii=False)}")
    except Exception:
        pass


def connect():
    # A fresh connection per call: SQLite handles this efficiently and it means a
    # restore (which replaces the file on disk) is immediately visible everywhere.
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA synchronous=NORMAL")
    return con


def init_db(force=False):
    con = connect()
    schema = (ROOT / "engine" / "schema.sql").read_text(encoding="utf-8")
    if force:
        con.execute("PRAGMA foreign_keys=OFF")
        for t in ["exam_answers","grades","exams","assignments","study_days","sim_results",
                  "oral_sessions","resources","glossary","lexicon_local","audit_log","rewards",
                  "skills","courses","programs","enrollments","users"]:
            con.execute(f"DROP TABLE IF EXISTS {t}")
        con.commit()
        con.execute("PRAGMA foreign_keys=ON")
    con.executescript(schema)
    con.commit()
    con.close()
    seed()
    audit("db.init", force=force)


def seed():
    import sys
    sys.path.insert(0, str(ROOT))
    from data.curriculum import PROGRAMS, PROGRAM_COURSES
    from data.resources import SOURCES, GLOSSARY, FA_SOURCES
    con = connect()
    if con.execute("SELECT COUNT(*) FROM programs").fetchone()[0] > 0:
        con.close(); return
    with con:
        for p in PROGRAMS:
            con.execute("INSERT INTO programs VALUES(?,?,?,?,?,?)",
                        (p["id"], p["title_fa"], p["title_en"], p["country"], p["total_credits"], p["description"]))
        for pid, courses in PROGRAM_COURSES.items():
            for c in courses:
                src = c.get("src") or c["code"]
                sid, t, a, p, lang, year, typ, url, legal = SOURCES[src]
                rt = {"id": sid + "-" + c["code"][:6], "t": t, "a": a, "p": p, "lang": lang,
                      "year": year, "type": typ, "url": url, "legal_status": legal,
                      "access": "open" if legal in ("open", "public-domain") else "restricted",
                      "license": {"open": "مجوز باز (مطالعه/استفاده با شرط منبع)", "public-domain": "مالکیت عمومی",
                                  "copyright-restricted": "دارای حق‌نشر — خرید/کتابخانه"}[legal]}
                res = [rt]
                # attach a second source: official doc from same programme if exists
                con.execute("""INSERT INTO courses
                    (id,program_id,code,title_fa,title_en,semester_no,credits,level,prereqs,objectives,syllabus,resources,activities,assessment)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (pid + ":" + c["code"], pid, c["code"], c["fa"], c["en"], c["sem"], c["cr"],
                     "پیشرفته" if c["sem"] >= 4 else "مقدماتی",
                     json.dumps([pid + ":" + x for x in c.get("pre", [])], ensure_ascii=False),
                     json.dumps(c["obj"], ensure_ascii=False),
                     json.dumps(c["topics"], ensure_ascii=False),
                     json.dumps(res, ensure_ascii=False),
                     json.dumps(["مطالعه منبع اصلی", "کلاس استاد", "تمرین", "آزمون مرحله‌ای", "مطالعه موردی"], ensure_ascii=False),
                     json.dumps(c["assessment"], ensure_ascii=False)))
                con.execute("""INSERT OR REPLACE INTO resources
                    (id,course_id,title,author,publisher,lang,year,level,type,url,legal_status,access,download,translation,edition,checked_at,license)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (rt["id"], pid + ":" + c["code"], rt["t"], rt["a"], rt["p"], rt["lang"], rt["year"],
                     "پیشرفته" if c["sem"] >= 4 else "مقدماتی", rt["type"], rt["url"], rt["legal_status"],
                     rt["access"], "not-downloaded", "none", "1", datetime.date.today().isoformat(), rt["license"]))
        # Persian companion resource per course (real trilingual library)
        for code, (fid, ft, fa_, fp, ftyp, furl, flegal) in FA_SOURCES.items():
            owner = con.execute("SELECT id FROM courses WHERE code=? LIMIT 1", (code,)).fetchone()
            if not owner:
                continue
            acc = "open" if flegal in ("open", "public-domain") else "restricted"
            con.execute("""INSERT OR IGNORE INTO resources
                (id,course_id,title,author,publisher,lang,year,level,type,url,legal_status,access,download,translation,edition,checked_at,license)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (fid, owner[0], ft, fa_, fp, "fa", datetime.date.today().year,
                 "مقدماتی", ftyp, furl, flegal, acc, "not-downloaded", "none", "1",
                 datetime.date.today().isoformat(),
                 {"open": "مجوز باز", "public-domain": "مالکیت عمومی",
                  "copyright-restricted": "دارای حق‌نشر — خرید/کتابخانه"}[flegal]))
        for te, tf, ta, dom in GLOSSARY:
            con.execute("INSERT INTO glossary(term_en,term_fa,term_ar,domain) VALUES(?,?,?,?)", (te, tf, ta, dom))
    con.close()
    audit("db.seed")


def integrity():
    con = connect()
    r = con.execute("PRAGMA integrity_check").fetchone()[0]
    con.close()
    return r


def backup(label="manual"):
    ts = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    con = connect()
    path = BACKUP_DIR / f"pu-{ts}-{label}.db"
    dst = sqlite3.connect(path)
    with dst:
        con.backup(dst)
    dst.close(); con.close()
    h = hashlib.sha256(path.read_bytes()).hexdigest()
    (BACKUP_DIR / (path.name + ".sha256")).write_text(h)
    audit("backup", path=str(path), sha256=h)
    # prune: keep 10 newest
    for f in list_backups()[10:]:
        f.unlink(); (BACKUP_DIR / (f.name + ".sha256")).unlink(missing_ok=True)
    return {"path": str(path), "sha256": h}


def _verify_restore_shape(path):
    con = sqlite3.connect(path)
    need = {"users", "programs", "courses", "study_days", "exams"}
    have = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    con.close()
    missing = need - have
    if missing:
        raise ValueError(f"backup is not a valid Personal University database (missing {missing})")


def restore(path):
    """Restore ONLY from a backup this installation created, identified by file
    NAME inside BACKUP_DIR. The caller never supplies an arbitrary filesystem
    path, the name must match the backup naming scheme, and the SHA-256 sidecar
    written at backup time is mandatory (not optional)."""
    name = Path(str(path)).name
    if not re.fullmatch(r"pu-\d{8}-\d{6}-[a-z]+\.db", name):
        raise ValueError("only files created by the backup feature may be restored")
    p = (BACKUP_DIR / name).resolve()
    if p.parent != BACKUP_DIR.resolve():
        raise ValueError("path outside the backup directory")
    if not p.exists():
        raise FileNotFoundError(name)
    sidecar = BACKUP_DIR / (name + ".sha256")
    if not sidecar.exists():
        raise ValueError("backup has no checksum sidecar; refusing to restore")
    h = hashlib.sha256(p.read_bytes()).hexdigest()
    if h != sidecar.read_text().strip():
        raise ValueError("checksum mismatch — refusing to restore a modified backup")
    tmp = DB_PATH.with_suffix(".restore.tmp")
    for ext in ("-wal", "-shm"):
        Path(str(tmp) + ext).unlink(missing_ok=True)
    shutil.copyfile(p, tmp)
    try:
        chk = sqlite3.connect(tmp).execute("PRAGMA integrity_check").fetchone()[0]
        if chk != "ok":
            raise ValueError(f"integrity fail: {chk}")
        _verify_restore_shape(tmp)
    except sqlite3.DatabaseError as e:
        Path(str(tmp)).unlink(missing_ok=True)
        raise ValueError(f"not a valid database: {e}")
    except Exception:
        Path(str(tmp)).unlink(missing_ok=True)
        raise
    backup("prerestore")
    for ext in ("-wal", "-shm"):
        Path(str(DB_PATH) + ext).unlink(missing_ok=True)
    os.replace(tmp, DB_PATH)
    audit("restore", path=str(p))
    return {"restored": p.name}


def _stamp():
    return datetime.datetime.now().strftime("%Y%m%d-%H%M%S")


def list_backups():
    """Backups sorted by creation stamp, newest first (not by label text)."""
    def key(p):
        m = re.search(r"pu-(\d{8})-(\d{6})-", p.name)
        return (m.group(1) + m.group(2)) if m else ""
    return sorted(BACKUP_DIR.glob("pu-*.db"), key=key, reverse=True)


def export_backup(dest_dir=None):
    """Create a fresh backup of the LIVE database and copy it out for transfer.

    Export always snapshots current state first — exporting a stale pre-restore
    file would silently move old data to the other device."""
    b = backup("export")
    src = Path(b["path"])
    # Android app-private storage occasionally refuses a copy into a subfolder
    # (the same filesystem already holds the file via BACKUP_DIR). In that case
    # the backup itself IS the export: report it instead of failing the request.
    try:
        d = Path(dest_dir) if dest_dir else (DATA / "exports")
        d.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, d / src.name)
        shutil.copy2(BACKUP_DIR / (src.name + ".sha256"), d / (src.name + ".sha256"))
        out = d / src.name
    except (PermissionError, OSError) as e:
        audit("export.fallback", level="WARNING", error=str(e), path=str(src))
        out = src
    return {"file": str(out), "sha256": b["sha256"], "name": src.name,
            "in_place": out == src}


def import_backup(src_file):
    """Validate a backup made on ANOTHER device, then install it.

    The checksum sidecar is REQUIRED: a missing sidecar would let anyone hand us
    a doctored database, so absence is a hard failure, not a pass."""
    src = Path(src_file)
    if not src.is_file():
        raise FileNotFoundError(str(src))
    data = src.read_bytes()
    sidecar = src.with_name(src.name + ".sha256")
    if not sidecar.exists():
        raise ValueError("transfer file has no .sha256 sidecar; refusing an unverifiable backup")
    if hashlib.sha256(data).hexdigest() != sidecar.read_text().strip():
        raise ValueError("checksum mismatch — the transfer file was modified")
    tmp = BACKUP_DIR / f"_import-{_stamp()}.tmp"
    tmp.write_bytes(data)
    try:
        chk = sqlite3.connect(tmp).execute("PRAGMA integrity_check").fetchone()[0]
        if chk != "ok":
            raise ValueError("integrity fail")
        _verify_restore_shape(tmp)
    except sqlite3.DatabaseError as e:
        tmp.unlink(missing_ok=True)
        raise ValueError(f"not a valid database: {e}")
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    target = BACKUP_DIR / f"pu-{_stamp()}-imported.db"
    tmp.replace(target)
    (BACKUP_DIR / (target.name + ".sha256")).write_text(hashlib.sha256(target.read_bytes()).hexdigest())
    return restore(target.name)
