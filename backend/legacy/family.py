"""Family features around a legacy: invite links, account deletion, full export,
saved moments, special-day messages, photos and the timeline.

Mounted under /api/legacy next to the core routes (see main.py).
"""
from __future__ import annotations

import io
import json
import re
import secrets
import tempfile
import zipfile
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from . import auth, db
from .auth import CurrentUser, require_role
from .retrieval import load_memories, public_memory
from .storage import get_storage, make_key

router = APIRouter(prefix="/api/legacy", tags=["digital-legacy-family"])

IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
PLACEHOLDER_DOMAIN = "@invite.local"  # pending invite created without an email address


def _persona(persona_id: str) -> dict:
    p = db.one("SELECT * FROM personas WHERE id = ?", (persona_id,))
    if not p:
        raise HTTPException(404, "Persona not found")
    return p


# ── Invite links ─────────────────────────────────────────────────────────────

def new_invite(persona_id: str, email: str, created_by: str) -> str:
    """(Re)issue the single-use invite token for a pending membership row."""
    db.execute("DELETE FROM invites WHERE persona_id = ? AND email = ?", (persona_id, email))
    token = secrets.token_urlsafe(24)
    db.insert("invites", {"token": token, "persona_id": persona_id, "email": email,
                          "created_by": created_by, "created_at": db.now()})
    return token


def placeholder_email() -> str:
    return f"pending-{secrets.token_hex(6)}{PLACEHOLDER_DOMAIN}"


def _invite_or_404(token: str) -> tuple[dict, dict]:
    inv = db.one("SELECT * FROM invites WHERE token = ?", (token,))
    m = inv and db.one("SELECT * FROM persona_members WHERE persona_id = ? AND email = ?", (inv["persona_id"], inv["email"]))
    if not inv or not m:
        raise HTTPException(404, "This invite link isn't valid any more. Ask the family member who sent it for a new one.")
    return inv, m


@router.get("/invites/{token}")
def view_invite(token: str):
    """What the invite is for — shown before the visitor signs in and accepts."""
    inv, m = _invite_or_404(token)
    p = _persona(inv["persona_id"])
    inviter = db.one("SELECT name FROM users WHERE id = ?", (m["invited_by"],)) if m["invited_by"] else None
    return {"persona_name": p["name"], "role": m["role"], "relationship": m["relationship"],
            "invited_by": inviter["name"] if inviter else None, "already_joined": m["user_id"] is not None}


@router.post("/invites/{token}/accept")
def accept_invite(token: str, user: dict = CurrentUser):
    inv, m = _invite_or_404(token)
    pid = inv["persona_id"]
    if m["user_id"] is not None and m["user_id"] != user["id"]:
        raise HTTPException(409, "This invite has already been used by someone else.")
    mine = db.one("SELECT email, user_id FROM persona_members WHERE persona_id = ? AND (user_id = ? OR email = ?)",
                  (pid, user["id"], user["email"]))
    with db.tx() as c:
        if mine and mine["email"] != m["email"]:
            # Already has (or was separately invited by email to) this legacy: keep that row, drop this invite.
            c.execute("UPDATE persona_members SET user_id = ? WHERE persona_id = ? AND email = ?", (user["id"], pid, mine["email"]))
            c.execute("DELETE FROM persona_members WHERE persona_id = ? AND email = ? AND user_id IS NULL", (pid, m["email"]))
        else:
            c.execute("UPDATE persona_members SET user_id = ?, email = ? WHERE persona_id = ? AND email = ?",
                      (user["id"], user["email"], pid, m["email"]))
        c.execute("DELETE FROM invites WHERE persona_id = ? AND email = ?", (pid, m["email"]))
    return {"persona_id": pid}


@router.post("/personas/{persona_id}/members/{email}/invite-link")
def reissue_invite(persona_id: str, email: str, user: dict = CurrentUser):
    require_role(persona_id, user, "owner")
    m = db.one("SELECT user_id FROM persona_members WHERE persona_id = ? AND email = ?", (persona_id, email.lower()))
    if not m:
        raise HTTPException(404, "Member not found")
    if m["user_id"]:
        raise HTTPException(409, "This person has already joined")
    return {"token": new_invite(persona_id, email.lower(), user["id"])}


# ── Account deletion ─────────────────────────────────────────────────────────

class DeleteAccountBody(BaseModel):
    password: str = Field(min_length=1, max_length=200)


@router.post("/auth/delete-account")
def delete_account(body: DeleteAccountBody, user: dict = CurrentUser):
    """Delete the account. Legacies only this user can manage must be handed over or deleted first;
    legacies with no other members are deleted with the account. Content contributed to shared
    legacies stays with the family, credited to "Former member"."""
    u = db.one("SELECT * FROM users WHERE id = ?", (user["id"],))
    if not u or not auth.verify_password(body.password, u["password_hash"]):
        raise HTTPException(401, "Password is incorrect")
    owned = db.all_rows(
        """SELECT p.id, p.name,
                  (SELECT count(*) FROM persona_members o WHERE o.persona_id = p.id AND o.role = 'owner' AND o.user_id != ?) AS other_owners,
                  (SELECT count(*) FROM persona_members x WHERE x.persona_id = p.id AND x.user_id IS NOT NULL AND x.user_id != ?) AS others
           FROM personas p JOIN persona_members m ON m.persona_id = p.id
           WHERE m.user_id = ? AND m.role = 'owner'""",
        (user["id"], user["id"], user["id"]),
    )
    blocking = [o["name"] for o in owned if o["other_owners"] == 0 and o["others"] > 0]
    if blocking:
        raise HTTPException(409, "You're the only owner of: " + ", ".join(blocking) +
                            ". Make another family member an owner (Family tab) or delete that legacy first.")
    from .routes import delete_persona  # local import: routes imports this module's router via main
    for o in owned:
        if o["other_owners"] == 0:
            delete_persona(o["id"], user)
    anon = f"deleted-{user['id'][:12]}@deleted.invalid"
    with db.tx() as c:
        c.execute("DELETE FROM conversations WHERE user_id = ?", (user["id"],))
        c.execute("DELETE FROM persona_members WHERE user_id = ?", (user["id"],))
        c.execute("DELETE FROM occasions WHERE for_user_id = ?", (user["id"],))
        c.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
        c.execute("UPDATE users SET email = ?, name = 'Former member', password_hash = ? WHERE id = ?",
                  (anon, "!deleted", user["id"]))
    return {"ok": True}


# ── Export everything as a zip ───────────────────────────────────────────────

def _safe(name: str, fallback: str = "item") -> str:
    s = re.sub(r"[^\w\- ]+", "", name or "").strip().replace(" ", "-")[:60]
    return s or fallback


def _ext(key: str, mime: Optional[str]) -> str:
    m = re.search(r"\.([A-Za-z0-9]{1,5})$", key or "")
    if m:
        return m.group(1).lower()
    return {"audio/mpeg": "mp3", "audio/wav": "wav", "audio/mp4": "m4a", "audio/webm": "webm", "image/png": "png",
            "image/webp": "webp"}.get(mime or "", "bin")


@router.get("/personas/{persona_id}/export")
def export_legacy(persona_id: str, user: dict = CurrentUser):
    """Everything about this legacy in one zip: recordings, transcripts, memories, life story,
    biography, photos, saved moments — plus the requesting member's own conversations."""
    require_role(persona_id, user, "listener")
    p = _persona(persona_id)
    store = get_storage()
    tmp = tempfile.NamedTemporaryFile(suffix=".zip", delete=False)
    tmp.close()
    with zipfile.ZipFile(tmp.name, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.txt", (
            f"Digital legacy of {p['name']}\nExported {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC by {user['name']}.\n\n"
            "person.json        — who they were (as written by the family) and consent records\n"
            "memories.md/json   — memories found in the recordings, with their own words\n"
            "recordings/        — original audio files, untouched\n"
            "transcripts/       — what was said in each recording\n"
            "life-story/        — biography and life-story notes\n"
            "photos/            — family photos and captions\n"
            "moments.md         — answers the family saved from conversations\n"
            "my-conversations/  — your own conversations (other members' stay private)\n"
            "\nAnything spoken by the AI recreation is AI-generated, not the real person.\n"))
        consents = db.all_rows(
            "SELECT c.kind, c.relationship, c.statement, c.accepted_at, u.name AS given_by FROM consents c "
            "JOIN users u ON u.id = c.user_id WHERE c.persona_id = ? ORDER BY c.accepted_at", (persona_id,))
        z.writestr("person.json", json.dumps({
            "name": p["name"], "born": p["born"], "passed": p["passed"], "bio": p["bio"], "language": p["language"],
            "how_they_spoke": db.jload(p["style_profile"], {}), "consents": consents}, indent=2, ensure_ascii=False))

        mems = [public_memory(m) for m in load_memories(persona_id)]
        z.writestr("memories.json", json.dumps(mems, indent=2, ensure_ascii=False))
        md = [f"# Memories of {p['name']}\n"]
        for m in mems:
            md.append(f"## {m['title']}" + (f" ({m['time_period']})" if m["time_period"] else ""))
            md.append(m["summary"])
            if m["excerpt"]:
                md.append(f"> “{m['excerpt']}”")
            if m.get("recording_title"):
                md.append(f"_From: {m['recording_title']}_")
            md.append("")
        z.writestr("memories.md", "\n".join(md))

        for i, r in enumerate(db.all_rows("SELECT * FROM recordings WHERE persona_id = ? ORDER BY created_at", (persona_id,)), 1):
            base = f"{i:03d}-{_safe(r['title'], 'recording')}"
            if r["transcript_text"]:
                z.writestr(f"transcripts/{base}.txt", f"{r['title']}\n{r['recorded_on'] or ''}\n\n{r['transcript_text']}")
            if r["storage_key"]:
                try:
                    z.write(store.local_path(r["storage_key"]), f"recordings/{base}.{_ext(r['storage_key'], r['mime_type'])}")
                except Exception:  # noqa: BLE001 — a missing file shouldn't spoil the export
                    z.writestr(f"recordings/{base}.MISSING.txt", "This audio file could not be found in storage.")

        bio = db.one("SELECT content_md, created_at FROM biographies WHERE persona_id = ? AND status = 'ready' "
                     "ORDER BY created_at DESC LIMIT 1", (persona_id,))
        if bio:
            z.writestr("life-story/biography.md", bio["content_md"])
        ls = db.one("SELECT * FROM life_story WHERE persona_id = ?", (persona_id,))
        if ls:
            z.writestr("life-story/notes.json", json.dumps(
                {k: ls[k] for k in ls.keys() if k not in ("persona_id",)}, indent=2, ensure_ascii=False, default=str))

        if p["photo_key"]:
            try:
                z.write(store.local_path(p["photo_key"]), f"photos/portrait.{_ext(p['photo_key'], None)}")
            except Exception:  # noqa: BLE001
                pass
        captions = []
        for i, ph in enumerate(db.all_rows("SELECT * FROM photos WHERE persona_id = ? ORDER BY year, created_at", (persona_id,)), 1):
            fname = f"photos/{i:03d}-{_safe(ph['caption'], 'photo')}.{_ext(ph['storage_key'], ph['mime_type'])}"
            try:
                z.write(store.local_path(ph["storage_key"]), fname)
                captions.append({"file": fname, "caption": ph["caption"], "year": ph["year"]})
            except Exception:  # noqa: BLE001
                pass
        if captions:
            z.writestr("photos/captions.json", json.dumps(captions, indent=2, ensure_ascii=False))

        moments = db.all_rows("SELECT m.*, u.name AS saved_by_name FROM moments m LEFT JOIN users u ON u.id = m.saved_by "
                              "WHERE m.persona_id = ? ORDER BY m.created_at", (persona_id,))
        if moments:
            z.writestr("moments.md", "\n".join(
                f"## {m['question'] or 'Saved answer'}\n{m['text']}\n\n_Saved by {m['saved_by_name'] or 'a family member'} "
                f"on {m['created_at'][:10]} · AI-generated from recorded memories_\n" for m in moments))

        for conv in db.all_rows("SELECT id, started_at FROM conversations WHERE persona_id = ? AND user_id = ? ORDER BY started_at",
                                (persona_id, user["id"])):
            turns = db.all_rows(f"SELECT role, text FROM conversation_turns WHERE conversation_id = ? "
                                f"ORDER BY created_at, {db.order_tiebreak()}", (conv["id"],))
            if len(turns) > 1:
                body = "\n\n".join(f"**{'You' if t['role'] == 'user' else p['name'] + ' (AI)'}:** {t['text']}" for t in turns)
                z.writestr(f"my-conversations/{conv['started_at'][:19].replace(':', '-')}.md", body)

    fname = f"{_safe(p['name'], 'legacy')}-legacy-{datetime.now(timezone.utc):%Y%m%d}.zip"
    return FileResponse(tmp.name, media_type="application/zip", filename=fname,
                        headers={"Cache-Control": "private, no-store"},
                        background=BackgroundTask(lambda: __import__("os").unlink(tmp.name)))


# ── Saved moments ────────────────────────────────────────────────────────────

class MomentBody(BaseModel):
    turn_id: str = Field(min_length=1, max_length=64)
    note: str = Field(default="", max_length=500)


def _moment_out(m: dict) -> dict:
    return {"id": m["id"], "question": m["question"], "text": m["text"], "note": m["note"],
            "saved_by": m.get("saved_by_name"), "mine": False, "created_at": m["created_at"],
            "source_ids": db.jload(m["source_ids"], [])}


@router.post("/moments")
def save_moment(body: MomentBody, user: dict = CurrentUser):
    """Save one of the AI recreation's answers (from your own conversation) for the whole family."""
    t = db.one("""SELECT t.*, c.persona_id, c.user_id, c.id AS cid FROM conversation_turns t
                  JOIN conversations c ON c.id = t.conversation_id WHERE t.id = ?""", (body.turn_id,))
    if not t or t["user_id"] != user["id"] or t["role"] != "persona":
        raise HTTPException(404, "Answer not found")
    require_role(t["persona_id"], user, "listener")
    existing = db.one("SELECT id FROM moments WHERE persona_id = ? AND text = ? AND saved_by = ?",
                      (t["persona_id"], t["text"], user["id"]))
    if existing:
        return {"id": existing["id"], "already_saved": True}
    q = db.one("""SELECT text FROM conversation_turns WHERE conversation_id = ? AND role = 'user' AND created_at <= ?
                  ORDER BY created_at DESC LIMIT 1""", (t["cid"], t["created_at"]))
    mid = db.new_id()
    db.insert("moments", {"id": mid, "persona_id": t["persona_id"], "question": (q["text"] if q else "")[:500],
                          "text": t["text"], "source_ids": t["source_ids"] or "[]", "note": body.note.strip(),
                          "saved_by": user["id"], "created_at": db.now()})
    return {"id": mid, "already_saved": False}


@router.get("/personas/{persona_id}/moments")
def list_moments(persona_id: str, user: dict = CurrentUser):
    role = require_role(persona_id, user, "listener")
    rows = db.all_rows("""SELECT m.*, u.name AS saved_by_name FROM moments m LEFT JOIN users u ON u.id = m.saved_by
                          WHERE m.persona_id = ? ORDER BY m.created_at DESC""", (persona_id,))
    out = []
    for r in rows:
        o = _moment_out(r)
        o["mine"] = r["saved_by"] == user["id"]
        o["can_delete"] = o["mine"] or role == "owner"
        out.append(o)
    return out


@router.delete("/moments/{moment_id}")
def delete_moment(moment_id: str, user: dict = CurrentUser):
    m = db.one("SELECT * FROM moments WHERE id = ?", (moment_id,))
    if not m:
        raise HTTPException(404, "Moment not found")
    role = require_role(m["persona_id"], user, "listener")
    if m["saved_by"] != user["id"] and role != "owner":
        raise HTTPException(403, "Only the person who saved it, or an owner, can remove it")
    db.execute("DELETE FROM moments WHERE id = ?", (moment_id,))
    return {"ok": True}


# ── Special days ─────────────────────────────────────────────────────────────

class OccasionBody(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    month: int = Field(ge=1, le=12)
    day: int = Field(ge=1, le=31)
    for_user_id: Optional[str] = Field(default=None, max_length=64)
    memory_id: Optional[str] = Field(default=None, max_length=64)
    message: str = Field(default="", max_length=2000)


def _occasion_out(o: dict) -> dict:
    mem = None
    if o.get("memory_id"):
        m = db.one("SELECT id, title, summary, excerpt, recording_id, start_sec, end_sec FROM memories WHERE id = ?", (o["memory_id"],))
        if m:
            mem = dict(m)
    return {"id": o["id"], "persona_id": o["persona_id"], "title": o["title"], "month": o["month"], "day": o["day"],
            "for_user_id": o["for_user_id"], "for_name": o.get("for_name"), "message": o["message"], "memory": mem,
            "created_by": o.get("created_by_name"), "created_at": o["created_at"]}


@router.get("/personas/{persona_id}/occasions")
def list_occasions(persona_id: str, user: dict = CurrentUser):
    role = require_role(persona_id, user, "listener")
    rows = db.all_rows("""SELECT o.*, f.name AS for_name, c.name AS created_by_name FROM occasions o
                          LEFT JOIN users f ON f.id = o.for_user_id LEFT JOIN users c ON c.id = o.created_by
                          WHERE o.persona_id = ? ORDER BY o.month, o.day""", (persona_id,))
    # Listeners only see days meant for them or the whole family (no spoilers for others).
    if role == "listener":
        rows = [r for r in rows if r["for_user_id"] in (None, user["id"])]
    return [_occasion_out(r) for r in rows]


@router.post("/personas/{persona_id}/occasions")
def add_occasion(persona_id: str, body: OccasionBody, user: dict = CurrentUser):
    require_role(persona_id, user, "editor")
    try:
        datetime(2024, body.month, body.day)  # leap year: allows 29 Feb
    except ValueError:
        raise HTTPException(400, "That date doesn't exist")
    if body.for_user_id and not db.one("SELECT 1 FROM persona_members WHERE persona_id = ? AND user_id = ?",
                                       (persona_id, body.for_user_id)):
        raise HTTPException(400, "That person isn't a member of this legacy")
    if body.memory_id and not db.one("SELECT 1 FROM memories WHERE id = ? AND persona_id = ?", (body.memory_id, persona_id)):
        raise HTTPException(400, "Memory not found")
    if not body.memory_id and not body.message.strip():
        raise HTTPException(400, "Pick one of their memories or write a message")
    oid = db.new_id()
    db.insert("occasions", {"id": oid, "persona_id": persona_id, "title": body.title.strip(), "month": body.month,
                            "day": body.day, "for_user_id": body.for_user_id or None, "memory_id": body.memory_id or None,
                            "message": body.message.strip(), "created_by": user["id"], "created_at": db.now()})
    return _occasion_out(db.one("SELECT * FROM occasions WHERE id = ?", (oid,)))


@router.delete("/occasions/{occasion_id}")
def delete_occasion(occasion_id: str, user: dict = CurrentUser):
    o = db.one("SELECT persona_id FROM occasions WHERE id = ?", (occasion_id,))
    if not o:
        raise HTTPException(404, "Not found")
    require_role(o["persona_id"], user, "editor")
    db.execute("DELETE FROM occasions WHERE id = ?", (occasion_id,))
    return {"ok": True}


@router.get("/me/today")
def todays_occasions(date: str = "", user: dict = CurrentUser):
    """Special days falling on the visitor's local date (YYYY-MM-DD from the browser)."""
    m = re.match(r"^\d{4}-(\d{2})-(\d{2})$", date)
    if m:
        month, day = int(m.group(1)), int(m.group(2))
    else:
        now = datetime.now(timezone.utc)
        month, day = now.month, now.day
    rows = db.all_rows(
        """SELECT o.*, p.name AS persona_name, f.name AS for_name, c.name AS created_by_name FROM occasions o
           JOIN personas p ON p.id = o.persona_id
           JOIN persona_members pm ON pm.persona_id = o.persona_id AND pm.user_id = ?
           LEFT JOIN users f ON f.id = o.for_user_id LEFT JOIN users c ON c.id = o.created_by
           WHERE o.month = ? AND o.day = ? AND (o.for_user_id IS NULL OR o.for_user_id = ?)""",
        (user["id"], month, day, user["id"]),
    )
    return [{**_occasion_out(r), "persona_name": r["persona_name"]} for r in rows]


# ── Photos ───────────────────────────────────────────────────────────────────

def _photo_out(ph: dict) -> dict:
    return {"id": ph["id"], "caption": ph["caption"], "year": ph["year"], "memory_id": ph["memory_id"],
            "uploaded_by": ph.get("uploaded_by_name"), "created_at": ph["created_at"]}


@router.get("/personas/{persona_id}/photos")
def list_photos(persona_id: str, user: dict = CurrentUser):
    require_role(persona_id, user, "listener")
    return [_photo_out(r) for r in db.all_rows(
        """SELECT ph.*, u.name AS uploaded_by_name FROM photos ph LEFT JOIN users u ON u.id = ph.uploaded_by
           WHERE ph.persona_id = ? ORDER BY ph.year IS NULL, ph.year, ph.created_at""", (persona_id,))]


@router.post("/personas/{persona_id}/photos")
def add_photo(persona_id: str, file: UploadFile = File(...), caption: str = Form("", max_length=500),
              year: Optional[int] = Form(None, ge=1800, le=2100), memory_id: Optional[str] = Form(None, max_length=64),
              user: dict = CurrentUser):
    require_role(persona_id, user, "editor")
    _persona(persona_id)
    if file.content_type not in IMAGE_TYPES:
        raise HTTPException(400, "Photos must be JPEG, PNG or WebP")
    if memory_id and not db.one("SELECT 1 FROM memories WHERE id = ? AND persona_id = ?", (memory_id, persona_id)):
        raise HTTPException(400, "Memory not found")
    key = make_key(persona_id, "photos", file.filename or "photo.jpg")
    try:
        get_storage().put(key, file.file)
    except ValueError as exc:
        raise HTTPException(413, str(exc))
    pid = db.new_id()
    db.insert("photos", {"id": pid, "persona_id": persona_id, "storage_key": key, "mime_type": file.content_type,
                         "caption": caption.strip(), "year": year, "memory_id": memory_id or None,
                         "uploaded_by": user["id"], "created_at": db.now()})
    return _photo_out(db.one("SELECT * FROM photos WHERE id = ?", (pid,)))


class PhotoPatch(BaseModel):
    caption: Optional[str] = Field(default=None, max_length=500)
    year: Optional[int] = Field(default=None, ge=1800, le=2100)


@router.patch("/photos/{photo_id}")
def edit_photo(photo_id: str, body: PhotoPatch, user: dict = CurrentUser):
    ph = db.one("SELECT * FROM photos WHERE id = ?", (photo_id,))
    if not ph:
        raise HTTPException(404, "Photo not found")
    require_role(ph["persona_id"], user, "editor")
    fields = body.model_dump(exclude_unset=True)
    if fields:
        db.update("photos", "id", photo_id, fields)
    return _photo_out(db.one("SELECT * FROM photos WHERE id = ?", (photo_id,)))


@router.get("/photos/{photo_id}/file")
def photo_file(photo_id: str, user: dict = CurrentUser):
    ph = db.one("SELECT * FROM photos WHERE id = ?", (photo_id,))
    if not ph:
        raise HTTPException(404, "Photo not found")
    require_role(ph["persona_id"], user, "listener")
    return FileResponse(get_storage().local_path(ph["storage_key"]), media_type=ph["mime_type"],
                        headers={"Cache-Control": "private, max-age=3600"})


@router.delete("/photos/{photo_id}")
def delete_photo(photo_id: str, user: dict = CurrentUser):
    ph = db.one("SELECT * FROM photos WHERE id = ?", (photo_id,))
    if not ph:
        raise HTTPException(404, "Photo not found")
    require_role(ph["persona_id"], user, "editor")
    get_storage().delete(ph["storage_key"])
    db.execute("DELETE FROM photos WHERE id = ?", (photo_id,))
    return {"ok": True}


# ── Timeline ─────────────────────────────────────────────────────────────────

_YEAR = re.compile(r"\b(1[89]\d\d|20\d\d)s?\b")
_AGE = re.compile(r"\b(?:age|aged|when (?:i|he|she) was)\s+(\d{1,2})\b", re.I)
_LIFE_STAGE = {"childhood": 6, "child": 6, "school": 10, "teen": 15, "college": 19, "university": 19, "wedding": 25,
               "marriage": 25, "married": 25}


def _year_of(time_period: str, born: Optional[int]) -> Optional[int]:
    if not time_period:
        return None
    m = _YEAR.search(time_period)
    if m:
        return int(m.group(1))
    if born:
        a = _AGE.search(time_period)
        if a:
            return born + int(a.group(1))
        low = time_period.lower()
        for word, age in _LIFE_STAGE.items():
            if word in low:
                return born + age
    return None


def _first_year(text: str, born: Optional[int]) -> Optional[int]:
    """First plausible 4-digit year in free text (within their lifetime when we know it)."""
    for m in _YEAR.finditer(text or ""):
        y = int(m.group(1))
        if not born or born <= y <= born + 110:
            return y
    return None


@router.get("/personas/{persona_id}/timeline")
def timeline(persona_id: str, user: dict = CurrentUser):
    """Memories and photos grouped by decade (best guess from each memory's time period)."""
    require_role(persona_id, user, "listener")
    p = _persona(persona_id)
    bm = _YEAR.search(p["born"] or "")
    born = int(bm.group(1)) if bm else None
    groups: dict[Optional[int], dict] = {}

    def bucket(year: Optional[int]) -> dict:
        dec = (year // 10) * 10 if year else None
        return groups.setdefault(dec, {"decade": dec, "items": []})

    for m in load_memories(persona_id):
        # Prefer the extracted time period; otherwise an explicit year in the memory itself ("In 1972 I…").
        y = _year_of(m["time_period"], born) or _first_year(f"{m['title']} {m['summary']} {m['excerpt']}", born)
        bucket(y)["items"].append({"kind": "memory", "year": y, "memory": public_memory(m)})
    for ph in db.all_rows("SELECT * FROM photos WHERE persona_id = ?", (persona_id,)):
        bucket(ph["year"])["items"].append({"kind": "photo", "year": ph["year"], "photo": _photo_out(ph)})
    out = sorted((g for k, g in groups.items() if k is not None), key=lambda g: g["decade"])
    for g in out:
        g["items"].sort(key=lambda i: (i["year"] or 0, i["kind"]))
    if None in groups:
        out.append(groups[None])
    return {"born": born, "decades": out}


@router.get("/personas/{persona_id}/member-ids")
def member_ids(persona_id: str, user: dict = CurrentUser):
    """Joined members (for choosing who a special-day message is for)."""
    require_role(persona_id, user, "editor")
    return db.all_rows(
        """SELECT u.id, u.name, m.relationship FROM persona_members m JOIN users u ON u.id = m.user_id
           WHERE m.persona_id = ? ORDER BY u.name""", (persona_id,))
