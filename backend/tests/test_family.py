"""Invite links, account deletion, export, moments, special days, photos, timeline."""
from __future__ import annotations

import io
import json
import zipfile

from test_legacy import STORY, client, join, make_persona, signup, wait_status  # noqa: F401 — fixtures/helpers

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82")


def persona_with_story(c):
    h = signup(c, "owner@example.com", "Asha")
    pid = make_persona(c, h).json()["id"]
    rid = c.post(f"/api/legacy/personas/{pid}/recordings", headers=h, data={"title": "Railway days", "transcript": STORY}).json()["id"]
    wait_status(c, h, rid, {"ready"})
    return h, pid


# ── Invites ──────────────────────────────────────────────────────────────────

def test_invite_link_is_the_only_way_in_and_is_single_use(client):
    h = signup(client, "owner@example.com", "Asha")
    pid = make_persona(client, h).json()["id"]
    # Someone pre-registers with the invited address: they get nothing.
    squatter = signup(client, "mum@example.com", "Not Mum")
    inv = client.post(f"/api/legacy/personas/{pid}/members", headers=h,
                      json={"email": "mum@example.com", "role": "listener", "relationship": "daughter"}).json()
    assert client.get("/api/legacy/personas", headers=squatter).json() == []
    assert client.get(f"/api/legacy/personas/{pid}", headers=squatter).status_code == 404

    info = client.get(f"/api/legacy/invites/{inv['invite_token']}").json()
    assert info == {"persona_name": "Ramesh Kulkarni", "role": "listener", "relationship": "daughter",
                    "invited_by": "Asha", "already_joined": False}

    real = signup(client, "mum.real@example.com", "Mum")
    assert client.post(f"/api/legacy/invites/{inv['invite_token']}/accept", headers=real).status_code == 200
    assert [p["id"] for p in client.get("/api/legacy/personas", headers=real).json()] == [pid]
    # Single use: the link is gone afterwards.
    assert client.post(f"/api/legacy/invites/{inv['invite_token']}/accept", headers=squatter).status_code == 404
    members = client.get(f"/api/legacy/personas/{pid}/members", headers=h).json()
    assert {m["email"] for m in members} == {"owner@example.com", "mum.real@example.com"}

    assert client.post(f"/api/legacy/invites/nope/accept", headers=real).status_code == 404
    assert client.post(f"/api/legacy/invites/{inv['invite_token']}/accept").status_code == 401


def test_invite_without_email_and_reissue(client):
    h = signup(client, "owner@example.com", "Asha")
    pid = make_persona(client, h).json()["id"]
    inv = client.post(f"/api/legacy/personas/{pid}/members", headers=h, json={"role": "editor", "relationship": "son"}).json()
    assert inv["email"].endswith("@invite.local")
    new = client.post(f"/api/legacy/personas/{pid}/members/{inv['email']}/invite-link", headers=h).json()["token"]
    assert client.get(f"/api/legacy/invites/{inv['invite_token']}").status_code == 404  # old link revoked
    son = signup(client, "son@example.com", "Son")
    assert client.post(f"/api/legacy/invites/{new}/accept", headers=son).status_code == 200
    assert client.get(f"/api/legacy/personas/{pid}", headers=son).json()["role"] == "editor"
    assert client.post(f"/api/legacy/personas/{pid}/members/son@example.com/invite-link", headers=h).status_code == 409
    # Removing a pending member kills their link.
    inv2 = client.post(f"/api/legacy/personas/{pid}/members", headers=h, json={"email": "x@example.com"}).json()
    client.delete(f"/api/legacy/personas/{pid}/members/x@example.com", headers=h)
    assert client.get(f"/api/legacy/invites/{inv2['invite_token']}").status_code == 404


# ── Account deletion ─────────────────────────────────────────────────────────

def test_delete_account(client):
    h = signup(client, "owner@example.com", "Asha")
    shared = make_persona(client, h).json()["id"]
    solo = make_persona(client, h, name="Solo Dadi").json()["id"]
    son = join(client, h, shared, "son@example.com", "Son", "editor")

    assert client.post("/api/legacy/auth/delete-account", headers=h, json={"password": "wrong"}).status_code == 401
    r = client.post("/api/legacy/auth/delete-account", headers=h, json={"password": "correct horse"})
    assert r.status_code == 409 and "Ramesh Kulkarni" in r.json()["detail"]

    client.patch(f"/api/legacy/personas/{shared}/members/son@example.com", headers=h, json={"role": "owner"})
    assert client.post("/api/legacy/auth/delete-account", headers=h, json={"password": "correct horse"}).status_code == 200
    assert client.get("/api/legacy/auth/me", headers=h).status_code == 401
    assert client.post("/api/legacy/auth/login", json={"email": "owner@example.com", "password": "correct horse"}).status_code == 401
    assert [p["id"] for p in client.get("/api/legacy/personas", headers=son).json()] == [shared]
    assert client.get(f"/api/legacy/personas/{solo}", headers=son).status_code == 404
    # The address can be used again for a new account.
    signup(client, "owner@example.com", "Asha again")


# ── Export ───────────────────────────────────────────────────────────────────

def test_export_zip(client):
    h, pid = persona_with_story(client)
    client.post(f"/api/legacy/personas/{pid}/photos", headers=h, data={"caption": "At the station", "year": "1972"},
                files={"file": ("p.png", PNG, "image/png")})
    cid = client.post(f"/api/legacy/personas/{pid}/conversations", headers=h).json()["conversation_id"]
    client.post(f"/api/legacy/conversations/{cid}/messages", headers=h, json={"text": "Tell me about the railway"})
    other = join(client, h, pid, "kid@example.com", "Kid")
    cid2 = client.post(f"/api/legacy/personas/{pid}/conversations", headers=other).json()["conversation_id"]
    client.post(f"/api/legacy/conversations/{cid2}/messages", headers=other, json={"text": "secret question"})

    r = client.get(f"/api/legacy/personas/{pid}/export", headers=h)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = z.namelist()
    assert {"README.txt", "person.json", "memories.md", "memories.json", "photos/captions.json"} <= set(names)
    assert any(n.startswith("transcripts/001-Railway-days") for n in names)
    assert any(n.startswith("photos/001-At-the-station") for n in names)
    assert json.loads(z.read("person.json"))["consents"][0]["kind"] == "persona_creation"
    convs = [n for n in names if n.startswith("my-conversations/")]
    assert len(convs) == 1 and "secret question" not in z.read(convs[0]).decode()
    assert client.get(f"/api/legacy/personas/{pid}/export", headers=signup(client, "z@example.com", "Z")).status_code == 404


# ── Moments ──────────────────────────────────────────────────────────────────

def _ask(c, h, pid, text):
    cid = c.post(f"/api/legacy/personas/{pid}/conversations", headers=h).json()["conversation_id"]
    lines = [json.loads(l) for l in c.post(f"/api/legacy/conversations/{cid}/messages", headers=h, json={"text": text}).text.splitlines()]
    return next(l["turn_id"] for l in lines if l["type"] == "meta")


def test_moments(client):
    h, pid = persona_with_story(client)
    kid = join(client, h, pid, "kid@example.com", "Kid")
    turn = _ask(client, h, pid, "Tell me about the railway station")
    assert client.post("/api/legacy/moments", headers=kid, json={"turn_id": turn}).status_code == 404  # not their conversation
    m = client.post("/api/legacy/moments", headers=h, json={"turn_id": turn, "note": "Dadaji's train story"}).json()
    assert client.post("/api/legacy/moments", headers=h, json={"turn_id": turn}).json()["already_saved"] is True

    seen = client.get(f"/api/legacy/personas/{pid}/moments", headers=kid).json()
    assert len(seen) == 1 and seen[0]["question"] == "Tell me about the railway station" and seen[0]["saved_by"] == "Asha"
    assert seen[0]["can_delete"] is False
    assert client.delete(f"/api/legacy/moments/{m['id']}", headers=kid).status_code == 403
    assert client.delete(f"/api/legacy/moments/{m['id']}", headers=h).status_code == 200


# ── Special days ─────────────────────────────────────────────────────────────

def test_occasions(client):
    h, pid = persona_with_story(client)
    kid = join(client, h, pid, "kid@example.com", "Kid")
    kid_id = client.get("/api/legacy/auth/me", headers=kid).json()["id"]
    mem = client.get(f"/api/legacy/personas/{pid}/memories", headers=h).json()[0]

    base = f"/api/legacy/personas/{pid}/occasions"
    assert client.post(base, headers=h, json={"title": "x", "month": 2, "day": 30, "message": "hi"}).status_code == 400
    assert client.post(base, headers=h, json={"title": "x", "month": 5, "day": 1}).status_code == 400  # nothing to say
    assert client.post(base, headers=kid, json={"title": "x", "month": 5, "day": 1, "message": "m"}).status_code == 403
    bday = client.post(base, headers=h, json={"title": "Ravi's birthday", "month": 3, "day": 14, "for_user_id": kid_id,
                                              "memory_id": mem["id"], "message": "Happy birthday, beta."}).json()
    assert bday["memory"]["id"] == mem["id"]
    client.post(base, headers=h, json={"title": "Anniversary", "month": 3, "day": 14, "message": "For everyone"})
    client.post(base, headers=h, json={"title": "Secret for Asha", "month": 3, "day": 14,
                                       "for_user_id": client.get("/api/legacy/auth/me", headers=h).json()["id"], "message": "x"})

    today = client.get("/api/legacy/me/today?date=2027-03-14", headers=kid).json()
    assert sorted(o["title"] for o in today) == ["Anniversary", "Ravi's birthday"]
    assert today[0]["persona_name"] == "Ramesh Kulkarni"
    assert client.get("/api/legacy/me/today?date=2027-03-15", headers=kid).json() == []
    assert len(client.get(base, headers=kid).json()) == 2 and len(client.get(base, headers=h).json()) == 3
    assert client.delete(f"/api/legacy/occasions/{bday['id']}", headers=h).status_code == 200


# ── Photos & timeline ────────────────────────────────────────────────────────

def test_photos_and_timeline(client):
    h, pid = persona_with_story(client)
    kid = join(client, h, pid, "kid@example.com", "Kid")
    base = f"/api/legacy/personas/{pid}/photos"
    assert client.post(base, headers=kid, files={"file": ("p.png", PNG, "image/png")}).status_code == 403
    assert client.post(base, headers=h, files={"file": ("p.txt", b"x", "text/plain")}).status_code == 400
    ph = client.post(base, headers=h, data={"caption": "Wedding", "year": "1974"}, files={"file": ("p.png", PNG, "image/png")}).json()
    undated = client.post(base, headers=h, files={"file": ("q.png", PNG, "image/png")}).json()
    assert client.get(f"/api/legacy/photos/{ph['id']}/file", headers=kid).content == PNG
    assert client.patch(f"/api/legacy/photos/{undated['id']}", headers=h, json={"year": 1988, "caption": "Diwali"}).json()["year"] == 1988
    assert [p["caption"] for p in client.get(base, headers=kid).json()] == ["Wedding", "Diwali"]

    tl = client.get(f"/api/legacy/personas/{pid}/timeline", headers=kid).json()
    assert tl["born"] == 1950
    decades = [d["decade"] for d in tl["decades"]]
    assert 1970 in decades and 1980 in decades and decades == sorted(decades, key=lambda d: (d is None, d or 0))
    assert sum(len(d["items"]) for d in tl["decades"]) == len(client.get(f"/api/legacy/personas/{pid}/memories", headers=h).json()) + 2

    assert client.delete(f"/api/legacy/photos/{ph['id']}", headers=kid).status_code == 403
    assert client.delete(f"/api/legacy/photos/{ph['id']}", headers=h).status_code == 200
    assert client.get(f"/api/legacy/photos/{ph['id']}/file", headers=h).status_code == 404


def test_timeline_year_guessing():
    from legacy.family import _year_of
    assert _year_of("1960s", None) == 1960
    assert _year_of("early 1975", None) == 1975
    assert _year_of("when he was 12", 1950) == 1962
    assert _year_of("childhood in Nashik", 1950) == 1956
    assert _year_of("childhood", None) is None
    assert _year_of("", 1950) is None


# ── Question of the week ─────────────────────────────────────────────────────

def test_question_of_the_week(client):
    h = signup(client, "owner@example.com", "Asha")
    pid = make_persona(client, h, passed=None).json()["id"]
    token = client.post(f"/api/legacy/personas/{pid}/story-link", headers=h).json()["token"]
    w1 = client.get(f"/api/legacy/story/{token}/weekly?date=2027-01-04").json()["weekly"]
    assert w1["question"] and w1["week"] == "2027-W01" and w1["answered"] is False
    # Stable within a week, changes the next week.
    assert client.get(f"/api/legacy/story/{token}/weekly?date=2027-01-10").json()["weekly"]["id"] == w1["id"]
    assert client.get(f"/api/legacy/story/{token}/weekly?date=2027-01-11").json()["weekly"]["id"] != w1["id"]
    # Family sees the same question.
    assert client.get(f"/api/legacy/personas/{pid}/weekly?date=2027-01-04", headers=h).json()["weekly"]["id"] == w1["id"]

    url = f"/api/legacy/story/{token}/weekly"
    assert client.post(url, data={"question_id": w1["id"] + 1, "date": "2027-01-04", "text": "x"}).status_code == 409
    assert client.post(url, data={"question_id": w1["id"], "date": "2027-01-04"}).status_code == 400
    r = client.post(url, data={"question_id": w1["id"], "date": "2027-01-04", "text": "I was born in Nashik in 1950."})
    assert r.status_code == 200 and r.json()["title"].startswith("Question of the week")
    rec = client.get(f"/api/legacy/recordings/{r.json()['id']}", headers=h)
    assert rec.status_code == 200
    # Answering this (real) week's question marks it answered.
    now = client.get(url).json()["weekly"]
    assert now["answered"] is False
    client.post(url, data={"question_id": now["id"], "text": "We lived near the station."})
    assert client.get(url).json()["weekly"]["answered"] is True


def test_timeline_reads_years_from_memory_text():
    from legacy.family import _first_year
    assert _first_year("In 1972 I joined the railways", 1948) == 1972
    assert _first_year("Born in 1890 grandfather; I married in 1974", 1948) == 1974  # outside lifetime skipped
    assert _first_year("no years here", 1948) is None
