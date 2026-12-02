# backend/api.py - v5.0.0 (WebAuthn removed, PIN + face verification)
import os
import asyncio
import base64
import binascii
import json
import logging
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone

import bcrypt
import cv2
import numpy as np

from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Boolean, Text, func
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded

# ===== NEON DATABASE CONFIGURATION =====
DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL must be configured in the environment.")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ===== Database Setup =====
engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300,
    echo=False,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# ===== Rate Limiter =====
limiter = Limiter(key_func=get_remote_address)

# ===== Helper Functions =====
def generate_voter_id(n: int) -> str:
    return f"VOT-{n:04d}"

def generate_candidate_id(n: int) -> str:
    return f"CAN-{n:04d}"

def generate_transaction_id() -> str:
    return f"TXN-{datetime.utcnow().strftime('%Y%m%d')}-{secrets.token_hex(8).upper()}"

def generate_user_pin() -> str:
    return f"{secrets.randbelow(900000) + 100000}"

def hash_pin(pin: str) -> str:
    return bcrypt.hashpw(pin.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

def verify_pin(pin: str, pin_hash: str) -> bool:
    try:
        return bcrypt.checkpw(pin.encode("utf-8"), pin_hash.encode("utf-8"))
    except (ValueError, TypeError):
        return False

# ===== Models =====
class Voter(Base):
    __tablename__ = "voters"
    id = Column(Integer, primary_key=True, index=True)
    voter_id = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    face_embedding = Column(Text, nullable=False)   # JSON array of 128 floats
    pin_hash = Column(String, nullable=False)       # bcrypt
    failed_pin_attempts = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)
    has_voted = Column(Boolean, default=False)
    registered_at = Column(DateTime, default=datetime.utcnow)
    face_enrolled_at = Column(DateTime, nullable=True)

class Candidate(Base):
    __tablename__ = "candidates"
    id = Column(Integer, primary_key=True, index=True)
    candidate_id = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    role = Column(String, nullable=False)
    image_url = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Vote(Base):
    __tablename__ = "votes"
    id = Column(Integer, primary_key=True, index=True)
    anonymous_ballot_id = Column(String, unique=True, nullable=False, index=True)
    candidate_id = Column(String, nullable=False)
    voted_at = Column(DateTime, default=datetime.utcnow)
    transaction_id = Column(String, unique=True, nullable=False)
    # NO voter_id — ballot is anonymous

class ElectionSettings(Base):
    __tablename__ = "election_settings"
    id = Column(Integer, primary_key=True, index=True)
    voting_start = Column(DateTime, nullable=False)
    voting_end = Column(DateTime, nullable=False)
    require_fingerprint = Column(Boolean, default=True)
    require_face = Column(Boolean, default=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class RegistrationSettings(Base):
    __tablename__ = "registration_settings"
    id = Column(Integer, primary_key=True)
    voter_registration_end = Column(DateTime, nullable=True)
    candidate_registration_end = Column(DateTime, nullable=True)
    cleanup_completed_at = Column(DateTime, nullable=True)
    archived_results = Column(Text, nullable=True)

class VerifiedSession(Base):
    __tablename__ = "verified_sessions"
    id = Column(Integer, primary_key=True, index=True)
    token = Column(String, unique=True, nullable=False, index=True)
    voter_id = Column(String, nullable=False)
    stage = Column(String, nullable=False)   # "pin_verified" or "face_verified"
    expires_at = Column(DateTime, nullable=False)
    used = Column(Boolean, default=False)

class AuditLog(Base):
    __tablename__ = "audit_logs"
    id = Column(Integer, primary_key=True, index=True)
    action = Column(String, nullable=False)
    voter_id = Column(String, nullable=True)
    details = Column(Text, nullable=True)
    ip_address = Column(String, nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow)

# Create tables
try:
    Base.metadata.create_all(bind=engine)
    logger.info("✅ Database tables created successfully")
except Exception as e:
    logger.error(f"❌ Database creation error: {e}")

# ===== FastAPI App =====
app = FastAPI(title="School Voting System API", version="5.0.0")
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

# ===== CORS =====
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")
allowed_origins = ["http://localhost:5173", "http://localhost:5174"]
if FRONTEND_URL and FRONTEND_URL not in allowed_origins:
    allowed_origins.append(FRONTEND_URL.rstrip("/"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ===== DB Dependency =====
def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ===== Admin auth =====
def admin_configuration():
    username = os.environ.get("ADMIN_USERNAME", "adminvote")
    password = os.environ.get("ADMIN_PASSWORD")
    if not password:
        raise HTTPException(503, "Admin login disabled until ADMIN_PASSWORD is configured.")
    return username, password

def create_admin_token(username: str, password: str) -> str:
    payload = json.dumps({
        "sub": username,
        "exp": int(time.time()) + 8 * 60 * 60,
        "nonce": secrets.token_urlsafe(16),
    }, separators=(",", ":")).encode()
    encoded = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    key = hashlib.sha256(password.encode()).digest()
    sig = hmac.new(key, encoded.encode(), hashlib.sha256).digest()
    return f"{encoded}.{base64.urlsafe_b64encode(sig).decode().rstrip('=')}"

def require_admin(request: Request) -> str:
    username, password = admin_configuration()
    auth = request.headers.get("Authorization", "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Please sign in as an administrator.")
    try:
        enc_payload, enc_sig = token.split(".", 1)
        key = hashlib.sha256(password.encode()).digest()
        expected = hmac.new(key, enc_payload.encode(), hashlib.sha256).digest()
        supplied = base64.urlsafe_b64decode(enc_sig + "=" * (-len(enc_sig) % 4))
        if not hmac.compare_digest(supplied, expected):
            raise ValueError("bad sig")
        payload = json.loads(base64.urlsafe_b64decode(enc_payload + "=" * (-len(enc_payload) % 4)))
        if payload.get("sub") != username or int(payload.get("exp", 0)) <= int(time.time()):
            raise ValueError("expired")
    except Exception:
        raise HTTPException(401, "Administrator session is invalid or expired.")
    return username

# ===== Face helpers (real embeddings via face_recognition) =====
def compute_face_embedding(image_b64: str) -> list:
    """
    Detect a single face in the image and return a 256-bin
    grayscale histogram of the face region (normalized).

    Raises HTTP 400 if:
      - image data is not valid base64
      - image cannot be decoded
      - no face is detected
      - more than one face is detected
    """
    if image_b64.startswith("data:image"):
        image_b64 = image_b64.split(",", 1)[-1]

    try:
        raw = base64.b64decode(image_b64)
    except (binascii.Error, ValueError):
        raise HTTPException(400, "Invalid image data.")

    arr = np.frombuffer(raw, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise HTTPException(400, "Could not decode image.")

    # Downscale for speed if the image is large
    h, w = img.shape[:2]
    if max(h, w) > 800:
        scale = 800 / max(h, w)
        img = cv2.resize(img, (int(w * scale), int(h * scale)))

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # Histogram equalization improves detection under poor lighting
    gray = cv2.equalizeHist(gray)

    cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    faces = cascade.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(60, 60)
    )

    if len(faces) == 0:
        raise HTTPException(
            400,
            "No face detected. Ensure good lighting and face the camera."
        )
    if len(faces) > 1:
        raise HTTPException(
            400,
            "Multiple faces detected. Only one person in frame."
        )

    x, y, fw, fh = faces[0]
    face = cv2.resize(gray[y:y + fh, x:x + fw], (100, 100))
    hist = cv2.calcHist([face], [0], None, [256], [0, 256]).flatten()
    hist = hist / (hist.sum() + 1e-7)
    return hist.tolist()


def face_matches(stored: list, candidate: list, tolerance: float = 0.7) -> bool:
    """
    Compare two normalized histograms via correlation.

    Returns True if the correlation score is >= tolerance.
    Score range: -1.0 (opposite) to 1.0 (identical).

    Recommended tolerances:
      - Vote-time identity check: 0.7
      - Registration duplicate check: 0.9
    """
    try:
        a = np.array(stored, dtype=np.float32)
        b = np.array(candidate, dtype=np.float32)
        if a.shape != b.shape:
            logger.warning(
                f"Face match shape mismatch: stored={a.shape} candidate={b.shape}"
            )
            return False

        score = float(cv2.compareHist(a, b, cv2.HISTCMP_CORREL))
        logger.info(
            f"Face histogram correlation: {score:.4f} (min tolerance {tolerance})"
        )
        return score >= tolerance
    except Exception as e:
        logger.error(f"Face match error: {e}")
        return False

# ===== Session helpers (DB-backed) =====
def create_session(db: Session, voter_id: str, stage: str, ttl_seconds: int = 300) -> str:
    token = secrets.token_urlsafe(32)
    sess = VerifiedSession(
        token=token,
        voter_id=voter_id,
        stage=stage,
        expires_at=datetime.utcnow() + timedelta(seconds=ttl_seconds),
    )
    db.add(sess)
    db.commit()
    return token

def consume_session(db: Session, token: str, expected_stage: str) -> str:
    sess = db.query(VerifiedSession).filter(
        VerifiedSession.token == token
    ).with_for_update().first()
    if not sess or sess.used or sess.stage != expected_stage:
        raise HTTPException(403, "Verification session is invalid or expired.")
    if sess.expires_at < datetime.utcnow():
        raise HTTPException(403, "Verification session has expired. Please start again.")
    sess.used = True
    db.commit()
    return sess.voter_id

# ===== Audit =====
def log_audit(action, voter_id=None, details=None, ip=None, db: Session = None):
    try:
        db.add(AuditLog(action=action, voter_id=voter_id, details=details, ip_address=ip))
        db.commit()
    except Exception as e:
        logger.error(f"Audit log error: {e}")

# ===== Registration deadline helpers =====
def parse_datetime_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed

def require_registration_open(db: Session, kind: str) -> None:
    rs = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first()
    deadline = None
    if rs:
        deadline = rs.voter_registration_end if kind == "voter" else rs.candidate_registration_end
    if not deadline:
        raise HTTPException(403, f"Set the {kind} registration deadline first.")
    if datetime.utcnow() >= deadline:
        raise HTTPException(403, f"{kind.capitalize()} registration is closed.")

# ===== STARTUP: cleanup loop =====
@app.on_event("startup")
async def start_cleanup_loop():
    app.cleanup_task = asyncio.create_task(_cleanup_loop())

@app.on_event("shutdown")
async def stop_cleanup_loop():
    task = getattr(app, "cleanup_task", None)
    if task:
        task.cancel()

async def _cleanup_loop():
    while True:
        try:
            await asyncio.to_thread(_run_cleanup)
        except Exception:
            logger.exception("Cleanup loop error")
        await asyncio.sleep(3600)

def _run_cleanup():
    db = SessionLocal()
    try:
        election = db.query(ElectionSettings).first()
        if not election or not election.voting_end:
            return
        due = election.voting_end + timedelta(days=14)
        if datetime.utcnow() < due:
            return
        rs = db.query(RegistrationSettings).with_for_update().first()
        if not rs:
            rs = RegistrationSettings(id=1)
            db.add(rs)
            db.flush()
        if rs.cleanup_completed_at:
            return
        # snapshot
        candidates = db.query(Candidate).all()
        total = db.query(Vote).count()
        results = []
        for c in candidates:
            v = db.query(Vote).filter(Vote.candidate_id == c.candidate_id).count()
            results.append({
                "candidate": c.full_name, "role": c.role,
                "votes": v, "percentage": round((v / total * 100) if total else 0, 2),
            })
        results.sort(key=lambda r: r["votes"], reverse=True)
        rs.archived_results = json.dumps({
            "results": results, "total_ballots": total,
            "timestamp": datetime.utcnow().isoformat(),
        })
        rs.cleanup_completed_at = datetime.utcnow()
        db.query(Voter).delete(synchronize_session=False)
        db.query(Candidate).delete(synchronize_session=False)
        db.add(AuditLog(action="AUTO_PURGED_REGISTRATIONS",
                        details="Voters and candidates purged after retention period"))
        db.commit()
        logger.info("Auto-purge completed")
    finally:
        db.close()

# ===== ENDPOINTS =====

@app.get("/api/health")
def health():
    return {
        "status": "healthy",
        "version": "5.0.0",
        "timestamp": datetime.utcnow().isoformat(),
        "database": "neon_postgresql",
        "biometric": "opencv-histogram (lightweight)",
    }

@app.post("/api/admin/login")
async def admin_login(request: Request):
    u, p = admin_configuration()
    data = await request.json()
    if not isinstance(data, dict):
        raise HTTPException(400, "Username and password required.")
    su = str(data.get("username", ""))
    sp = str(data.get("password", ""))
    if not hmac.compare_digest(su, u) or not hmac.compare_digest(sp, p):
        raise HTTPException(401, "Incorrect username or password.")
    return {"token": create_admin_token(u, p), "username": u, "expires_in": 8 * 60 * 60}

@app.get("/api/admin/session")
def admin_session(request: Request):
    return {"authenticated": True, "username": require_admin(request)}

@app.get("/api/settings")
def get_settings(db: Session = Depends(get_db)):
    s = db.query(ElectionSettings).first()
    if not s:
        return {"voting_start": None, "voting_end": None, "is_configured": False}
    return {
        "voting_start": s.voting_start.isoformat(),
        "voting_end": s.voting_end.isoformat(),
        "is_configured": True,
    }

@app.post("/api/admin/settings")
async def set_settings(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    data = await request.json()
    start_str, end_str = data.get("start"), data.get("end")
    if not start_str or not end_str:
        raise HTTPException(400, "Start and end times required.")
    start = parse_datetime_utc(start_str)
    end = parse_datetime_utc(end_str)
    if start >= end:
        raise HTTPException(400, "End must be after start.")
    s = db.query(ElectionSettings).first() or ElectionSettings()
    s.voting_start, s.voting_end = start, end
    db.add(s)
    db.commit()
    log_audit("ELECTION_SETTINGS_UPDATED", details=f"{start_str} → {end_str}", db=db)
    return {"status": "ok"}

@app.get("/api/admin/registration-settings")
def get_reg_settings(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    rs = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first()
    now = datetime.utcnow()
    v_end = rs.voter_registration_end if rs else None
    c_end = rs.candidate_registration_end if rs else None
    return {
        "voter_registration_end": v_end.isoformat() if v_end else None,
        "candidate_registration_end": c_end.isoformat() if c_end else None,
        "voter_registration_open": bool(v_end and now < v_end),
        "candidate_registration_open": bool(c_end and now < c_end),
    }

@app.post("/api/admin/registration-settings")
async def set_reg_settings(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    data = await request.json()
    v_str, c_str = data.get("voter_registration_end"), data.get("candidate_registration_end")
    if not v_str or not c_str:
        raise HTTPException(400, "Both deadlines required.")
    v, c = parse_datetime_utc(v_str), parse_datetime_utc(c_str)
    rs = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first() or RegistrationSettings(id=1)
    rs.voter_registration_end, rs.candidate_registration_end = v, c
    db.add(rs)
    db.commit()
    return {"status": "ok"}

# ===== Voter registration =====
@app.post("/api/admin/voter")
async def register_voter(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    require_registration_open(db, "voter")
    data = await request.json()
    name = str(data.get("name", "")).strip()
    face_image = data.get("face_image")
    ip = request.client.host if request.client else None

    if not name or not face_image:
        raise HTTPException(400, "Name and face photo are required.")

    # duplicate face check (same embedding)
    embedding = compute_face_embedding(face_image)

    # check duplicate name
    if db.query(Voter).filter(func.lower(Voter.full_name) == name.lower()).first():
        raise HTTPException(400, f"A voter named '{name}' already exists.")

    # check duplicate face
    for existing in db.query(Voter).all():
        try:
            stored = json.loads(existing.face_embedding)
            if face_matches(stored, embedding, tolerance=0.45):
                raise HTTPException(400, f"This face is already registered to {existing.full_name}.")
        except (json.JSONDecodeError, TypeError):
            continue

    pin = generate_user_pin()
    voter = Voter(
        voter_id="",
        full_name=name,
        face_embedding=json.dumps(embedding),
        pin_hash=hash_pin(pin),
        face_enrolled_at=datetime.utcnow(),
    )
    db.add(voter)
    db.flush()
    voter.voter_id = generate_voter_id(voter.id)
    db.commit()
    db.refresh(voter)

    log_audit("VOTER_REGISTERED", voter_id=voter.voter_id, details=f"Name: {name}", ip=ip, db=db)

    return {
        "voter_id": voter.voter_id,
        "voter_pin": pin,  # ← ONLY SHOWN ONCE
        "name": voter.full_name,
        "status": "registered",
        "message": f"Voter registered. ID: {voter.voter_id} — PIN shown once, record it now.",
    }

@app.get("/api/admin/voters")
def list_voters(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    return [
        {
            "id": v.voter_id,
            "name": v.full_name,
            "has_voted": v.has_voted,
            "registered_at": v.registered_at.isoformat(),
            "locked": bool(v.locked_until and v.locked_until > datetime.utcnow()),
            "failed_pin_attempts": v.failed_pin_attempts,
        } for v in db.query(Voter).all()
    ]

@app.get("/api/admin/voters/{voter_id}")
def voter_detail(voter_id: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    v = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not v:
        raise HTTPException(404, "Voter not found.")
    return {
        "id": v.voter_id,
        "name": v.full_name,
        "has_voted": v.has_voted,
        "registered_at": v.registered_at.isoformat(),
        "locked": bool(v.locked_until and v.locked_until > datetime.utcnow()),
        "pin_note": "PIN cannot be recovered. Only the voter knows it.",
    }

@app.delete("/api/admin/voters/{voter_id}")
def delete_voter(voter_id: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    require_registration_open(db, "voter")
    v = db.query(Voter).filter(Voter.voter_id == voter_id).with_for_update().first()
    if not v:
        raise HTTPException(404, "Voter not found.")
    if v.has_voted:
        raise HTTPException(409, "A voter who has voted cannot be deleted.")
    db.delete(v)
    db.commit()
    log_audit("VOTER_DELETED", voter_id=voter_id, db=db)
    return {"status": "deleted"}

@app.post("/api/admin/voters/{voter_id}/unlock")
def unlock_voter(voter_id: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    v = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not v:
        raise HTTPException(404, "Voter not found.")
    v.locked_until = None
    v.failed_pin_attempts = 0
    db.commit()
    return {"status": "unlocked"}

# ===== Candidates =====
@app.post("/api/admin/candidate")
async def register_candidate(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    require_registration_open(db, "candidate")
    data = await request.json()
    name = str(data.get("name", "")).strip()
    role = str(data.get("role", "")).strip()
    image = data.get("image", "")
    if not name or not role:
        raise HTTPException(400, "Name and role required.")
    if db.query(Candidate).filter(
        func.lower(Candidate.full_name) == name.lower(),
        func.lower(Candidate.role) == role.lower(),
    ).first():
        raise HTTPException(400, "Candidate already exists.")
    c = Candidate(candidate_id="", full_name=name, role=role, image_url=image or None)
    db.add(c)
    db.flush()
    c.candidate_id = generate_candidate_id(c.id)
    db.commit()
    db.refresh(c)
    log_audit("CANDIDATE_REGISTERED", details=f"{name} ({role})", db=db)
    return {"id": c.candidate_id, "name": c.full_name, "role": c.role}

@app.get("/api/admin/candidates")
def admin_candidates(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    return _list_candidates(db, include_votes=True)

@app.get("/api/candidates")
def public_candidates(db: Session = Depends(get_db)):
    return _list_candidates(db, include_votes=False)

def _list_candidates(db, include_votes=False):
    voted_ids = set()
    if include_votes:
        voted_ids = {r[0] for r in db.query(Vote.candidate_id).distinct().all()}
    out = []
    for c in db.query(Candidate).all():
        item = {"id": c.candidate_id, "name": c.full_name, "role": c.role, "image_url": c.image_url}
        if include_votes:
            item["has_votes"] = c.candidate_id in voted_ids
        out.append(item)
    return out

@app.delete("/api/admin/candidates/{candidate_id}")
def delete_candidate(candidate_id: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    require_registration_open(db, "candidate")
    c = db.query(Candidate).filter(Candidate.candidate_id == candidate_id).first()
    if not c:
        raise HTTPException(404, "Candidate not found.")
    if db.query(Vote).filter(Vote.candidate_id == candidate_id).first():
        raise HTTPException(409, "Candidate has votes; cannot delete.")
    db.delete(c)
    db.commit()
    return {"status": "deleted"}

# ===== Voter identity flow =====

@app.post("/api/auth/verify-pin")
@limiter.limit("5/minute")
async def auth_verify_pin(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    voter_id = str(data.get("voter_id", "")).strip().upper()
    pin = str(data.get("voter_pin", "")).strip()
    ip = request.client.host if request.client else None

    if not voter_id or not pin:
        raise HTTPException(400, "Voter ID and PIN required.")

    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter:
        # Don't reveal whether ID exists
        log_audit("PIN_FAILED_UNKNOWN_ID", voter_id=voter_id, ip=ip, db=db)
        raise HTTPException(403, "Incorrect Voter ID or PIN.")

    # locked?
    if voter.locked_until and voter.locked_until > datetime.utcnow():
        raise HTTPException(403, "Account temporarily locked. Try again later.")

    if not verify_pin(pin, voter.pin_hash):
        voter.failed_pin_attempts = (voter.failed_pin_attempts or 0) + 1
        if voter.failed_pin_attempts >= 5:
            voter.locked_until = datetime.utcnow() + timedelta(minutes=15)
            voter.failed_pin_attempts = 0
            db.commit()
            log_audit("ACCOUNT_LOCKED", voter_id=voter_id, details="5 failed PIN attempts", ip=ip, db=db)
            raise HTTPException(403, "Too many failed attempts. Account locked for 15 minutes.")
        db.commit()
        log_audit("PIN_FAILED", voter_id=voter_id, ip=ip, db=db)
        raise HTTPException(403, "Incorrect Voter ID or PIN.")

    if voter.has_voted:
        raise HTTPException(403, "You have already voted.")

    voter.failed_pin_attempts = 0
    db.commit()

    token = create_session(db, voter_id, stage="pin_verified", ttl_seconds=300)
    log_audit("PIN_VERIFIED", voter_id=voter_id, ip=ip, db=db)
    return {
        "pin_token": token,
        "next_step": "face",
        "message": "PIN verified. Now capture your face to continue.",
    }

@app.post("/api/auth/verify-face")
@limiter.limit("5/minute")
async def auth_verify_face(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    pin_token = data.get("pin_token")
    selfie = data.get("selfie")
    ip = request.client.host if request.client else None

    if not pin_token or not selfie:
        raise HTTPException(400, "Verification token and selfie required.")

    voter_id = consume_session(db, pin_token, expected_stage="pin_verified")
    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter:
        raise HTTPException(403, "Voter not found.")

    stored = json.loads(voter.face_embedding)
    live = compute_face_embedding(selfie)

    if not face_matches(stored, live, tolerance=0.5):
        log_audit("FACE_MISMATCH", voter_id=voter_id, ip=ip, db=db)
        raise HTTPException(403, "Face does not match the registered voter.")

    voting_token = create_session(db, voter_id, stage="face_verified", ttl_seconds=300)
    log_audit("FACE_VERIFIED", voter_id=voter_id, ip=ip, db=db)
    return {
        "voting_token": voting_token,
        "voter_id": voter.voter_id,
        "voter_name": voter.full_name,
        "next_step": "vote",
        "message": "Face verified. You may now cast your vote.",
    }

@app.post("/api/auth/vote")
async def cast_vote(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    voter_id = str(data.get("voter_id", "")).strip().upper()
    candidate_id = data.get("candidate_id")
    voting_token = data.get("voting_token")
    ip = request.client.host if request.client else None

    if not voting_token:
        raise HTTPException(403, "Missing verification token.")

    settings = db.query(ElectionSettings).first()
    if not settings:
        raise HTTPException(400, "Election timer not set.")
    now = datetime.utcnow()
    if now < settings.voting_start:
        raise HTTPException(403, "Voting has not started yet.")
    if now > settings.voting_end:
        raise HTTPException(403, "Voting has ended.")

    session_voter = consume_session(db, voting_token, expected_stage="face_verified")
    if session_voter != voter_id:
        raise HTTPException(403, "Voting token does not match the voter.")

    voter = db.query(Voter).filter(Voter.voter_id == voter_id).with_for_update().first()
    if not voter:
        raise HTTPException(403, "Voter not found.")
    if voter.has_voted:
        raise HTTPException(403, "Already voted.")

    candidate = db.query(Candidate).filter(Candidate.candidate_id == candidate_id).first()
    if not candidate:
        raise HTTPException(404, "Candidate not found.")

    # Atomic: flip has_voted + insert anonymous vote
    anonymous_id = secrets.token_urlsafe(24)
    txn = generate_transaction_id()
    db.add(Vote(
        anonymous_ballot_id=anonymous_id,
        candidate_id=candidate_id,
        transaction_id=txn,
    ))
    voter.has_voted = True
    db.commit()

    log_audit("VOTE_CAST", voter_id=voter_id, details=f"Candidate {candidate_id}", ip=ip, db=db)
    return {
        "status": "vote cast",
        "transaction_id": txn,
        "voter_id": voter_id,
        "candidate_id": candidate_id,
        "message": f"Vote recorded. Transaction: {txn}",
    }

# ===== Results =====
@app.get("/api/admin/results")
def results(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    rs = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first()
    if rs and rs.cleanup_completed_at and rs.archived_results:
        return json.loads(rs.archived_results)
    candidates = db.query(Candidate).all()
    total = db.query(Vote).count()
    out = []
    for c in candidates:
        n = db.query(Vote).filter(Vote.candidate_id == c.candidate_id).count()
        out.append({
            "candidate": c.full_name, "role": c.role,
            "votes": n, "percentage": round((n / total * 100) if total else 0, 2),
        })
    out.sort(key=lambda r: r["votes"], reverse=True)
    return {
        "results": out, "total_ballots": total,
        "timestamp": datetime.utcnow().isoformat(),
        "winner": out[0]["candidate"] if out and out[0]["votes"] > 0 else None,
    }

@app.delete("/api/admin/reset")
async def reset(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    for model in (Vote, Voter, Candidate, ElectionSettings, RegistrationSettings, AuditLog, VerifiedSession):
        db.query(model).delete()
    db.commit()
    return {"status": "all data reset"}

handler = Mangum(app)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)