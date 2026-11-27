# backend/api.py - Production Version with Neon Database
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
from urllib.parse import urlparse
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Boolean, Text, func
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from webauthn import (
    base64url_to_bytes,
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers.structs import (
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

# ===== NEON DATABASE CONFIGURATION =====
DATABASE_URL = os.environ.get("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL must be configured in the environment.")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ===== Database Setup =====
logger.info("Database connection configured")

engine = create_engine(
    DATABASE_URL,
    pool_pre_ping=True,
    pool_recycle=300,
    echo=False
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# ===== Helper Functions =====
def generate_voter_id(voter_number: int) -> str:
    return f"VOT-{voter_number:04d}"

def generate_candidate_id(candidate_number: int) -> str:
    return f"CAN-{candidate_number:04d}"

def generate_transaction_id() -> str:
    return f"TXN-{datetime.utcnow().strftime('%Y%m%d')}-{secrets.token_hex(8).upper()}"

def generate_user_pin() -> str:
    return f"{secrets.randbelow(900000) + 100000}"

# ===== Models =====
class Voter(Base):
    __tablename__ = "voters"
    id = Column(Integer, primary_key=True, index=True)
    voter_id = Column(String, unique=True, index=True, nullable=False)
    full_name = Column(String, nullable=False)
    face_embedding = Column(Text, nullable=False)
    face_image = Column(Text, nullable=True)
    fingerprint_public_key = Column(Text, nullable=True)
    fingerprint_key_type = Column(String, nullable=True)
    fingerprint_hash = Column(String, nullable=True)
    voter_pin = Column(String, nullable=True)
    is_registered = Column(Boolean, default=True)
    has_voted = Column(Boolean, default=False)
    registered_at = Column(DateTime, default=datetime.utcnow)
    fingerprint_enrolled_at = Column(DateTime, nullable=True)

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
    voter_id = Column(String, nullable=False)
    candidate_id = Column(String, nullable=False)
    voter_fingerprint_hash = Column(String, nullable=True)
    voted_at = Column(DateTime, default=datetime.utcnow)
    transaction_id = Column(String, unique=True, nullable=False)

class ElectionSettings(Base):
    __tablename__ = "election_settings"
    id = Column(Integer, primary_key=True, index=True)
    voting_start = Column(DateTime, nullable=False)
    voting_end = Column(DateTime, nullable=False)
    max_votes_per_voter = Column(Integer, default=1)
    require_fingerprint = Column(Boolean, default=True)
    require_face = Column(Boolean, default=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class RegistrationSettings(Base):
    __tablename__ = "registration_settings"
    id = Column(Integer, primary_key=True)
    voter_registration_end = Column(DateTime, nullable=True)
    candidate_registration_end = Column(DateTime, nullable=True)
    cleanup_completed_at = Column(DateTime, nullable=True)
    archived_results = Column(Text, nullable=True)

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
app = FastAPI(title="School Voting System API", version="4.3.0")

@app.on_event("startup")
async def start_registration_cleanup():
    app.registration_cleanup_task = asyncio.create_task(registration_cleanup_loop())

@app.on_event("shutdown")
async def stop_registration_cleanup():
    task = getattr(app, "registration_cleanup_task", None)
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

# ===== CORS Middleware =====
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")
WEBAUTHN_ORIGIN = os.environ.get("WEBAUTHN_ORIGIN", FRONTEND_URL.rstrip("/"))
WEBAUTHN_RP_ID = os.environ.get(
    "WEBAUTHN_RP_ID",
    urlparse(WEBAUTHN_ORIGIN).hostname or "localhost"
)
allowed_origins = [
    "http://localhost:5173",
    "http://localhost:5174",
    "http://localhost:8888",
    "http://localhost:8081",
    FRONTEND_URL,
]
if FRONTEND_URL.startswith("https://"):
    allowed_origins.append(FRONTEND_URL.rstrip("/"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_origin_regex=r"https://.*\.onrender\.com",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ===== Database Helper =====
def get_db():
    db = SessionLocal()
    try:
        run_due_registration_cleanup(db)
        yield db
    finally:
        db.close()

def parse_datetime_utc(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo:
        parsed = parsed.astimezone(timezone.utc).replace(tzinfo=None)
    return parsed

def registration_deadline(db: Session, registration_type: str):
    settings = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first()
    if not settings:
        return None
    if registration_type == "voter":
        return settings.voter_registration_end
    return settings.candidate_registration_end

def require_registration_open(db: Session, registration_type: str) -> datetime:
    deadline = registration_deadline(db, registration_type)
    if not deadline:
        raise HTTPException(403, f"Set the {registration_type} registration deadline before registering or deleting records.")
    if datetime.utcnow() >= deadline:
        raise HTTPException(403, f"{registration_type.capitalize()} registration is closed; records can no longer be deleted.")
    return deadline

def build_results_snapshot(db: Session) -> dict:
    candidates = db.query(Candidate).all()
    total_votes = db.query(Vote).count()
    results = []
    for candidate in candidates:
        vote_count = db.query(Vote).filter(Vote.candidate_id == candidate.candidate_id).count()
        percentage = (vote_count / total_votes * 100) if total_votes else 0
        results.append({
            "candidate": candidate.full_name,
            "role": candidate.role,
            "votes": vote_count,
            "percentage": round(percentage, 2),
        })
    results.sort(key=lambda result: result["votes"], reverse=True)
    return {
        "results": results,
        "total_ballots": total_votes,
        "timestamp": datetime.utcnow().isoformat(),
        "winner": results[0]["candidate"] if results and results[0]["votes"] > 0 else None,
    }

def run_due_registration_cleanup(db: Session) -> bool:
    election = db.query(ElectionSettings).first()
    if not election or not election.voting_end:
        return False
    cleanup_due = election.voting_end + timedelta(days=14)
    if datetime.utcnow() < cleanup_due:
        return False

    settings = db.query(RegistrationSettings).filter(
        RegistrationSettings.id == 1
    ).with_for_update().first()
    if not settings:
        settings = RegistrationSettings(id=1)
        db.add(settings)
        db.flush()
    if settings.cleanup_completed_at:
        return False

    settings.archived_results = json.dumps(build_results_snapshot(db))
    settings.cleanup_completed_at = datetime.utcnow()
    voter_count = db.query(Voter).count()
    candidate_count = db.query(Candidate).count()
    db.query(Voter).delete(synchronize_session=False)
    db.query(Candidate).delete(synchronize_session=False)
    db.add(AuditLog(
        action="REGISTRATION_DATA_AUTO_PURGED",
        details=f"Automatically removed {voter_count} voter and {candidate_count} candidate registrations.",
    ))
    db.commit()
    logger.info(
        "Automatically purged %s voter and %s candidate registrations after retention period",
        voter_count,
        candidate_count,
    )
    return True

async def registration_cleanup_loop():
    while True:
        await asyncio.to_thread(run_scheduled_registration_cleanup)
        await asyncio.sleep(3600)

def run_scheduled_registration_cleanup() -> None:
    db = SessionLocal()
    try:
        run_due_registration_cleanup(db)
    except Exception:
        db.rollback()
        logger.exception("Scheduled registration cleanup failed")
    finally:
        db.close()

# ===== Audit Logging =====
def log_audit(action: str, voter_id: str = None, details: str = None, ip: str = None, db: Session = None):
    try:
        log = AuditLog(
            action=action,
            voter_id=voter_id,
            details=details,
            ip_address=ip
        )
        db.add(log)
        db.commit()
    except Exception as e:
        logger.error(f"Audit log error: {e}")

# ===== Duplicate Capture Detection (Not Face Recognition) =====
def get_face_capture_fingerprint(image_base64: str) -> list:
    try:
        if image_base64.startswith("data:image"):
            image_base64 = image_base64.split(",")[-1]

        img_hash = hashlib.sha256(image_base64.encode()).hexdigest()

        embedding = []
        for i in range(0, len(img_hash), 2):
            if i + 1 < len(img_hash):
                val = int(img_hash[i:i+2], 16) / 255.0
                embedding.append(val)

        while len(embedding) < 128:
            embedding.append(0.0)

        return embedding[:128]

    except Exception as e:
        logger.error(f"Face embedding error: {e}")
        raise HTTPException(400, f"Face processing failed: {str(e)}")

def encode_base64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).decode("ascii").rstrip("=")

def get_passkey_data(voter: Voter) -> dict:
    if voter.fingerprint_key_type != "webauthn" or not voter.fingerprint_public_key or not voter.fingerprint_hash:
        raise HTTPException(400, "No device passkey is enrolled for this voter.")
    try:
        passkey = json.loads(voter.fingerprint_public_key)
        return {
            "credential_id": base64url_to_bytes(voter.fingerprint_hash),
            "public_key": base64url_to_bytes(passkey["public_key"]),
            "sign_count": int(passkey["sign_count"]),
        }
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as e:
        logger.error(f"Invalid stored passkey for voter {voter.voter_id}: {e}")
        raise HTTPException(500, "The registered passkey data is invalid.")

def challenge_store() -> dict:
    if not hasattr(app, "passkey_challenges"):
        app.passkey_challenges = {}
    return app.passkey_challenges

def verified_voter_store() -> dict:
    if not hasattr(app, "verified_voters"):
        app.verified_voters = {}
    return app.verified_voters

def admin_configuration() -> tuple:
    username = os.environ.get("ADMIN_USERNAME", "adminvote")
    expected_password = os.environ.get("ADMIN_PASSWORD")
    if not expected_password:
        raise HTTPException(503, "Admin login is disabled until ADMIN_PASSWORD is configured.")
    return username, expected_password

def create_admin_token(username: str, password: str) -> str:
    payload = json.dumps({
        "sub": username,
        "exp": int(time.time()) + 8 * 60 * 60,
        "nonce": secrets.token_urlsafe(16),
    }, separators=(",", ":")).encode("utf-8")
    encoded_payload = base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")
    signing_key = hashlib.sha256(password.encode("utf-8")).digest()
    signature = hmac.new(signing_key, encoded_payload.encode("ascii"), hashlib.sha256).digest()
    encoded_signature = base64.urlsafe_b64encode(signature).decode("ascii").rstrip("=")
    return f"{encoded_payload}.{encoded_signature}"

def require_admin(request: Request) -> str:
    username, password = admin_configuration()
    authorization = request.headers.get("Authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(401, "Please sign in as an administrator.")

    try:
        encoded_payload, encoded_signature = token.split(".", 1)
        signing_key = hashlib.sha256(password.encode("utf-8")).digest()
        expected_signature = hmac.new(
            signing_key, encoded_payload.encode("ascii"), hashlib.sha256
        ).digest()
        supplied_signature = base64.urlsafe_b64decode(
            encoded_signature + "=" * (-len(encoded_signature) % 4)
        )
        if not hmac.compare_digest(supplied_signature, expected_signature):
            raise ValueError("Invalid token signature")
        payload = base64.urlsafe_b64decode(
            encoded_payload + "=" * (-len(encoded_payload) % 4)
        )
        claims = json.loads(payload)
        if claims.get("sub") != username or int(claims.get("exp", 0)) <= int(time.time()):
            raise ValueError("Expired or invalid token")
    except (binascii.Error, ValueError, TypeError, KeyError, json.JSONDecodeError):
        raise HTTPException(401, "Administrator session is invalid or expired. Please sign in again.")
    return username

def discard_expired_passkey_challenges() -> None:
    now = datetime.utcnow().timestamp()
    store = challenge_store()
    for token, item in list(store.items()):
        if item["expires_at"] < now:
            del store[token]
    verified = verified_voter_store()
    for token, item in list(verified.items()):
        if item["expires_at"] < now:
            del verified[token]

# ===== ENDPOINTS =====

@app.post("/api/admin/login")
async def admin_login(request: Request):
    configured_username, configured_password = admin_configuration()
    data = await request.json()
    if not isinstance(data, dict):
        raise HTTPException(400, "A username and password are required.")
    supplied_username = str(data.get("username", ""))
    supplied_password = str(data.get("password", ""))
    username_matches = hmac.compare_digest(supplied_username, configured_username)
    password_matches = hmac.compare_digest(supplied_password, configured_password)
    if not username_matches or not password_matches:
        raise HTTPException(401, "Admin username or password is incorrect.")
    return {
        "token": create_admin_token(configured_username, configured_password),
        "username": configured_username,
        "expires_in": 8 * 60 * 60,
    }

@app.get("/api/admin/session")
def verify_admin_session(request: Request):
    return {"authenticated": True, "username": require_admin(request)}

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "version": "3.0.0",
        "timestamp": datetime.utcnow().isoformat(),
        "database": "neon_postgresql",
        "face_recognition": "registration photo only"
    }

@app.get("/api/settings")
def get_settings(db: Session = Depends(get_db)):
    settings = db.query(ElectionSettings).first()
    if not settings:
        return {
            "voting_start": None,
            "voting_end": None,
            "max_votes_per_voter": 1,
            "require_fingerprint": True,
            "require_face": False,
            "is_configured": False
        }
    return {
        "voting_start": settings.voting_start.isoformat(),
        "voting_end": settings.voting_end.isoformat(),
        "max_votes_per_voter": settings.max_votes_per_voter,
        "require_fingerprint": settings.require_fingerprint,
        "require_face": False,
        "is_configured": True
    }

@app.post("/api/admin/settings")
async def set_settings(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    try:
        data = await request.json()
        start_str = data.get("start")
        end_str = data.get("end")
        max_votes = data.get("max_votes_per_voter", 1)

        if not start_str or not end_str:
            raise HTTPException(400, "Start and end times are required")

        start = parse_datetime_utc(start_str)
        end = parse_datetime_utc(end_str)
        if start >= end:
            raise HTTPException(400, "Election end time must be after its start time.")

        registration = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first()
        if registration:
            for deadline in (
                registration.voter_registration_end,
                registration.candidate_registration_end,
            ):
                if deadline and deadline >= start:
                    raise HTTPException(400, "Registration deadlines must be before voting starts.")

        settings = db.query(ElectionSettings).first()
        if not settings:
            settings = ElectionSettings()

        settings.voting_start = start
        settings.voting_end = end
        settings.max_votes_per_voter = max_votes
        settings.require_face = False
        db.add(settings)
        db.commit()

        log_audit("ELECTION_SETTINGS_UPDATED", details=f"Start: {start_str}, End: {end_str}", db=db)

        return {"status": "ok", "message": "Election timer set successfully"}
    except Exception as e:
        logger.error(f"Set settings error: {e}")
        raise HTTPException(400, f"Failed to set settings: {str(e)}")

@app.get("/api/admin/registration-settings")
def get_registration_settings(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    registration = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first()
    election = db.query(ElectionSettings).first()
    now = datetime.utcnow()
    voter_end = registration.voter_registration_end if registration else None
    candidate_end = registration.candidate_registration_end if registration else None
    cleanup_at = election.voting_end + timedelta(days=14) if election else None
    return {
        "voter_registration_end": voter_end.isoformat() if voter_end else None,
        "candidate_registration_end": candidate_end.isoformat() if candidate_end else None,
        "voter_registration_open": bool(voter_end and now < voter_end),
        "candidate_registration_open": bool(candidate_end and now < candidate_end),
        "cleanup_at": cleanup_at.isoformat() if cleanup_at else None,
        "cleanup_completed_at": (
            registration.cleanup_completed_at.isoformat()
            if registration and registration.cleanup_completed_at else None
        ),
    }

@app.post("/api/admin/registration-settings")
async def set_registration_settings(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    data = await request.json()
    voter_end_value = data.get("voter_registration_end")
    candidate_end_value = data.get("candidate_registration_end")
    if not voter_end_value or not candidate_end_value:
        raise HTTPException(400, "Set both voter and candidate registration deadlines.")

    voter_end = parse_datetime_utc(voter_end_value)
    candidate_end = parse_datetime_utc(candidate_end_value)
    now = datetime.utcnow()
    registration = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first()
    voter_deadline_locked = bool(
        registration and registration.voter_registration_end
        and now >= registration.voter_registration_end
    )
    candidate_deadline_locked = bool(
        registration and registration.candidate_registration_end
        and now >= registration.candidate_registration_end
    )
    if voter_deadline_locked:
        if voter_end.replace(second=0, microsecond=0) != registration.voter_registration_end.replace(second=0, microsecond=0):
            raise HTTPException(403, "The voter registration deadline has passed and cannot be changed.")
        voter_end = registration.voter_registration_end
    if candidate_deadline_locked:
        if candidate_end.replace(second=0, microsecond=0) != registration.candidate_registration_end.replace(second=0, microsecond=0):
            raise HTTPException(403, "The candidate registration deadline has passed and cannot be changed.")
        candidate_end = registration.candidate_registration_end
    if not voter_deadline_locked and voter_end <= now:
        raise HTTPException(400, "The voter registration deadline must be in the future.")
    if not candidate_deadline_locked and candidate_end <= now:
        raise HTTPException(400, "The candidate registration deadline must be in the future.")

    election = db.query(ElectionSettings).first()
    if election and voter_end >= election.voting_start:
        raise HTTPException(400, "Voter registration must close before voting starts.")
    if election and candidate_end >= election.voting_start:
        raise HTTPException(400, "Candidate registration must close before voting starts.")

    if not registration:
        registration = RegistrationSettings(id=1)

    registration.voter_registration_end = voter_end
    registration.candidate_registration_end = candidate_end
    db.add(registration)
    db.commit()
    log_audit(
        "REGISTRATION_DEADLINES_UPDATED",
        details=f"Voters close: {voter_end.isoformat()}; candidates close: {candidate_end.isoformat()}",
        db=db,
    )
    return {"status": "ok", "message": "Registration deadlines saved."}

# ===== Voter Endpoints =====
@app.post("/api/admin/voter/passkey-options")
async def get_voter_passkey_registration_options(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    require_registration_open(db, "voter")
    data = await request.json()
    name = str(data.get("name", "")).strip()
    if not name:
        raise HTTPException(400, "Voter name is required.")

    discard_expired_passkey_challenges()
    registration_id = secrets.token_urlsafe(24)
    user_id = secrets.token_urlsafe(32)
    options = generate_registration_options(
        rp_id=WEBAUTHN_RP_ID,
        rp_name="School Voting System",
        user_id=user_id,
        user_name=registration_id,
        user_display_name=name,
        authenticator_selection=AuthenticatorSelectionCriteria(
            authenticator_attachment=AuthenticatorAttachment.PLATFORM,
            resident_key=ResidentKeyRequirement.PREFERRED,
            user_verification=UserVerificationRequirement.REQUIRED,
        ),
    )
    challenge_store()[registration_id] = {
        "type": "registration",
        "challenge": options.challenge,
        "expires_at": datetime.utcnow().timestamp() + 300,
    }
    return {
        "registration_id": registration_id,
        "options": json.loads(options_to_json(options)),
    }

@app.post("/api/admin/voter")
async def register_voter(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    require_registration_open(db, "voter")
    try:
        data = await request.json()
        name = str(data.get("name", "")).strip()
        face_image = data.get("face_image")
        registration_id = data.get("registration_id")
        credential = data.get("passkey_response")
        ip = request.client.host

        if (
            not name
            or not face_image
            or not isinstance(registration_id, str)
            or not isinstance(credential, dict)
        ):
            raise HTTPException(400, "Name, face photo, and device passkey are required.")

        existing = db.query(Voter).filter(func.lower(Voter.full_name) == name.lower()).first()
        if existing and existing.fingerprint_key_type == "webauthn":
            raise HTTPException(400, f"Voter '{name}' is already registered.")
        if existing and (existing.has_voted or db.query(Vote).filter(Vote.voter_id == existing.voter_id).first()):
            raise HTTPException(400, "A voter who has already voted cannot be registered again.")

        embedding = get_face_capture_fingerprint(face_image)
        duplicate_face = db.query(Voter).filter(Voter.face_embedding == json.dumps(embedding)).first()
        if duplicate_face and (not existing or duplicate_face.id != existing.id):
            raise HTTPException(400, "This exact face capture has already been registered. Retake the photo.")

        pending = challenge_store().get(registration_id)
        if not pending or pending.get("type") != "registration" or pending["expires_at"] < datetime.utcnow().timestamp():
            raise HTTPException(400, "Passkey setup expired. Please start registration again.")
        try:
            verification = verify_registration_response(
                credential=credential,
                expected_challenge=pending["challenge"],
                expected_origin=WEBAUTHN_ORIGIN,
                expected_rp_id=WEBAUTHN_RP_ID,
                require_user_verification=True,
            )
        except Exception as e:
            logger.warning(f"Passkey enrollment failed: {e}")
            raise HTTPException(
                400,
                "Device verification failed. Use an available platform biometric or device screen lock and try again."
            )

        credential_id = encode_base64url(verification.credential_id)
        if db.query(Voter).filter(Voter.fingerprint_hash == credential_id).first():
            raise HTTPException(400, "This device passkey is already registered.")

        if existing:
            voter = existing
            voter_number = int(voter.voter_id.split("-")[-1])
            voter_pin = voter.voter_pin or generate_user_pin()
            status = "reenrolled"
        else:
            voter_pin = generate_user_pin()
            voter = Voter(
                voter_id="",
                full_name=name,
                face_embedding=json.dumps(embedding),
                face_image=face_image,
                voter_pin=voter_pin,
            )
            db.add(voter)
            db.flush()
            voter_number = voter.id
            voter.voter_id = generate_voter_id(voter_number)
            status = "registered"

        voter.full_name = name
        voter.face_embedding = json.dumps(embedding)
        voter.face_image = face_image
        voter.voter_pin = voter_pin
        voter.fingerprint_public_key = json.dumps({
            "public_key": encode_base64url(verification.credential_public_key),
            "sign_count": verification.sign_count,
        })
        voter.fingerprint_key_type = "webauthn"
        voter.fingerprint_hash = credential_id
        voter.fingerprint_enrolled_at = datetime.utcnow()
        db.add(voter)
        db.commit()
        db.refresh(voter)
        challenge_store().pop(registration_id, None)

        audit_action = "VOTER_REENROLLED" if status == "reenrolled" else "VOTER_REGISTERED"
        log_audit(audit_action, voter_id=voter.voter_id, details=f"Name: {name}", ip=ip, db=db)
        logger.info(f"Voter {status}: {voter.full_name} (ID: {voter.voter_id})")

        return {
            "voter_id": voter.voter_id,
            "voter_number": voter_number,
            "voter_pin": voter_pin,
            "status": status,
            "name": voter.full_name,
            "fingerprint_enrolled": True,
            "message": f"Voter '{name}' {status}!\nVoter ID: {voter.voter_id}\nPIN: {voter_pin}"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Voter registration error: {e}")
        raise HTTPException(400, f"Registration failed: {str(e)}")

@app.get("/api/admin/voters")
def get_all_voters(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    voters = db.query(Voter).all()
    return [
        {
            "id": v.voter_id,
            "name": v.full_name,
            "has_voted": v.has_voted,
            "registered_at": v.registered_at.isoformat(),
            "fingerprint_enrolled": v.fingerprint_key_type == "webauthn",
            "has_pin": v.voter_pin is not None
        }
        for v in voters
    ]

@app.get("/api/admin/voters/{voter_id}")
def get_voter(voter_id: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter:
        raise HTTPException(404, "Voter not found")
    return {
        "id": voter.voter_id,
        "name": voter.full_name,
        "has_voted": voter.has_voted,
        "face_image": voter.face_image,
        "registered_at": voter.registered_at.isoformat(),
        "fingerprint_enrolled": voter.fingerprint_key_type == "webauthn",
        "voter_pin": voter.voter_pin
    }

@app.delete("/api/admin/voters/{voter_id}")
def delete_voter(voter_id: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    require_registration_open(db, "voter")
    voter = db.query(Voter).filter(Voter.voter_id == voter_id).with_for_update().first()
    if not voter:
        raise HTTPException(404, "Voter not found.")
    if voter.has_voted or db.query(Vote).filter(Vote.voter_id == voter_id).first():
        raise HTTPException(409, "A voter with a recorded vote cannot be deleted.")
    name = voter.full_name
    db.delete(voter)
    db.commit()
    log_audit(
        "VOTER_DELETED",
        voter_id=voter_id,
        details=f"Voter registration deleted: {name}",
        ip=request.client.host if request.client else None,
        db=db,
    )
    return {"status": "deleted"}

# ===== Passkey Verification and Voting =====
@app.post("/api/auth/passkey-options")
async def get_voter_passkey_authentication_options(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    voter_id = str(data.get("voter_id", "")).strip().upper()
    voter_pin = str(data.get("voter_pin", "")).strip()
    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter or not voter.voter_pin or voter.voter_pin != voter_pin:
        raise HTTPException(403, "Voter ID or PIN is incorrect.")
    if voter.has_voted or db.query(Vote).filter(Vote.voter_id == voter.voter_id).first():
        raise HTTPException(403, "This voter has already voted.")
    passkey = get_passkey_data(voter)

    discard_expired_passkey_challenges()
    challenge_id = secrets.token_urlsafe(24)
    options = generate_authentication_options(
        rp_id=WEBAUTHN_RP_ID,
        allow_credentials=[
            PublicKeyCredentialDescriptor(id=passkey["credential_id"])
        ],
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    challenge_store()[challenge_id] = {
        "type": "authentication",
        "voter_id": voter.voter_id,
        "challenge": options.challenge,
        "expires_at": datetime.utcnow().timestamp() + 300,
    }
    return {
        "challenge_id": challenge_id,
        "options": json.loads(options_to_json(options)),
    }

@app.post("/api/auth/verify")
async def verify_voter(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    voter_id = str(data.get("voter_id", "")).strip().upper()
    voter_pin = str(data.get("voter_pin", "")).strip()
    challenge_id = data.get("challenge_id")
    credential = data.get("credential")
    ip = request.client.host
    if not isinstance(challenge_id, str) or not isinstance(credential, dict):
        raise HTTPException(400, "A valid passkey challenge and response are required.")
    pending = challenge_store().get(challenge_id)

    if not pending or pending.get("type") != "authentication" or pending["expires_at"] < datetime.utcnow().timestamp():
        raise HTTPException(400, "Passkey check expired. Please try again.")
    if pending["voter_id"] != voter_id or not credential:
        raise HTTPException(400, "Passkey response does not match this voter.")

    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter or not voter.voter_pin or voter.voter_pin != voter_pin:
        raise HTTPException(403, "Voter ID or PIN is incorrect.")
    if voter.has_voted or db.query(Vote).filter(Vote.voter_id == voter.voter_id).first():
        log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Already voted", ip=ip, db=db)
        raise HTTPException(403, "This voter has already voted.")

    passkey = get_passkey_data(voter)
    if credential.get("id") != encode_base64url(passkey["credential_id"]):
        log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Passkey credential mismatch", ip=ip, db=db)
        raise HTTPException(403, "This device passkey is not registered to this voter.")
    try:
        verification = verify_authentication_response(
            credential=credential,
            expected_challenge=pending["challenge"],
            expected_origin=WEBAUTHN_ORIGIN,
            expected_rp_id=WEBAUTHN_RP_ID,
            credential_public_key=passkey["public_key"],
            credential_current_sign_count=passkey["sign_count"],
            require_user_verification=True,
        )
    except Exception as e:
        logger.warning(f"Passkey authentication failed for {voter_id}: {e}")
        log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Device verification failed", ip=ip, db=db)
        raise HTTPException(
            403,
            "Device verification failed. Use the same registered device passkey and try again."
        )

    stored_passkey = json.loads(voter.fingerprint_public_key)
    stored_passkey["sign_count"] = verification.new_sign_count
    voter.fingerprint_public_key = json.dumps(stored_passkey)
    db.commit()
    challenge_store().pop(challenge_id, None)

    voting_token = secrets.token_urlsafe(32)
    verified_voter_store()[voting_token] = {
        "voter_id": voter.voter_id,
        "expires_at": datetime.utcnow().timestamp() + 600,
    }
    log_audit("VERIFICATION_SUCCESS", voter_id=voter_id, details="Passkey identity verified", ip=ip, db=db)
    return {
        "verified": True,
        "voter_id": voter.voter_id,
        "voter_name": voter.full_name,
        "voter_pin": voter.voter_pin,
        "face_image": voter.face_image,
        "has_voted": voter.has_voted,
        "verification_token": voting_token,
        "message": "Device verification succeeded.",
    }

@app.post("/api/auth/vote")
async def cast_vote(request: Request, db: Session = Depends(get_db)):
    data = await request.json()
    voter_id = str(data.get("voter_id", "")).strip().upper()
    candidate_id = data.get("candidate_id")
    voting_token = data.get("verification_token")
    ip = request.client.host
    if not isinstance(voting_token, str):
        raise HTTPException(403, "Your verified voting session expired. Please verify again.")
    verified = verified_voter_store().get(voting_token)
    if not verified or verified["voter_id"] != voter_id or verified["expires_at"] < datetime.utcnow().timestamp():
        raise HTTPException(403, "Your verified voting session expired. Please verify again.")

    settings = db.query(ElectionSettings).first()
    if not settings:
        raise HTTPException(400, "Election settings not configured. Please set election timer first.")
    now = datetime.utcnow()
    if now < settings.voting_start:
        raise HTTPException(403, f"Election has not started yet. Starts at {settings.voting_start}")
    if now > settings.voting_end:
        raise HTTPException(403, f"Election has ended. Ended at {settings.voting_end}")

    voter = db.query(Voter).filter(Voter.voter_id == voter_id).with_for_update().first()
    existing_vote = db.query(Vote).filter(Vote.voter_id == voter_id).first()
    if not voter or voter.has_voted or existing_vote:
        raise HTTPException(403, "This voter is not eligible to vote again.")
    candidate = db.query(Candidate).filter(Candidate.candidate_id == candidate_id).first()
    if not candidate:
        raise HTTPException(404, "Candidate not found.")

    transaction_id = generate_transaction_id()
    db.add(Vote(
        voter_id=voter_id,
        candidate_id=candidate_id,
        voter_fingerprint_hash=voter.fingerprint_hash,
        transaction_id=transaction_id,
    ))
    voter.has_voted = True
    db.commit()
    verified_voter_store().pop(voting_token, None)

    log_audit("VOTE_CAST", voter_id=voter_id, details=f"Voted for {candidate.full_name} ({candidate_id})", ip=ip, db=db)
    logger.info(f"Vote cast: Voter {voter_id} -> Candidate {candidate_id} (TXN: {transaction_id})")
    return {
        "status": "vote cast",
        "transaction_id": transaction_id,
        "voter_id": voter_id,
        "candidate_id": candidate_id,
        "remaining": 0,
        "total_used": 1,
        "message": f"Vote cast successfully! Transaction: {transaction_id}",
    }

# ===== Candidate Endpoints =====
@app.post("/api/admin/candidate")
async def register_candidate(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    require_registration_open(db, "candidate")
    try:
        data = await request.json()
        name = data.get("name")
        role = data.get("role")
        image = data.get("image", "")

        if not name or not role:
            raise HTTPException(400, "Name and role are required")

        existing = db.query(Candidate).filter(
            func.lower(Candidate.full_name) == name.strip().lower(),
            func.lower(Candidate.role) == role.strip().lower()
        ).first()
        if existing:
            raise HTTPException(400, f"Candidate '{name}' for '{role}' already exists with ID: {existing.candidate_id}")
        if image and db.query(Candidate).filter(Candidate.image_url == image).first():
            raise HTTPException(400, "This exact candidate image has already been registered.")

        candidate = Candidate(
            candidate_id="",
            full_name=name.strip(),
            role=role.strip(),
            image_url=image if image else None
        )
        db.add(candidate)
        db.flush()
        candidate_number = candidate.id
        candidate.candidate_id = generate_candidate_id(candidate_number)
        db.commit()
        db.refresh(candidate)

        log_audit("CANDIDATE_REGISTERED", details=f"{name} ({role})", db=db)
        logger.info(f"Candidate registered: {candidate.full_name} ({candidate.role})")

        return {
            "id": candidate.candidate_id,
            "candidate_number": candidate_number,
            "status": "candidate added",
            "name": candidate.full_name,
            "role": candidate.role
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Candidate registration error: {e}")
        raise HTTPException(400, f"Failed to add candidate: {str(e)}")

@app.get("/api/admin/candidates")
def get_all_candidates(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    return list_candidates(db, include_vote_status=True)

@app.get("/api/candidates")
def get_public_candidates(db: Session = Depends(get_db)):
    return list_candidates(db)

def list_candidates(db: Session, include_vote_status: bool = False) -> list:
    candidates = db.query(Candidate).all()
    voted_candidate_ids = set()
    if include_vote_status:
        voted_candidate_ids = {
            row[0] for row in db.query(Vote.candidate_id).distinct().all()
        }
    results = []
    for candidate in candidates:
        item = {
            "id": candidate.candidate_id,
            "name": candidate.full_name,
            "role": candidate.role,
            "image_url": candidate.image_url,
        }
        if include_vote_status:
            item["has_votes"] = candidate.candidate_id in voted_candidate_ids
        results.append(item)
    return results

@app.delete("/api/admin/candidates/{candidate_id}")
def delete_candidate(candidate_id: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    require_registration_open(db, "candidate")
    candidate = db.query(Candidate).filter(Candidate.candidate_id == candidate_id).first()
    if not candidate:
        raise HTTPException(404, "Candidate not found.")
    if db.query(Vote).filter(Vote.candidate_id == candidate_id).first():
        raise HTTPException(409, "A candidate with recorded votes cannot be deleted.")
    candidate_name = candidate.full_name
    candidate_role = candidate.role
    db.delete(candidate)
    db.commit()
    log_audit(
        "CANDIDATE_DELETED",
        details=f"{candidate_name} ({candidate_id}, {candidate_role})",
        ip=request.client.host if request.client else None,
        db=db,
    )
    return {"status": "deleted"}

@app.get("/api/admin/results")
def get_results(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    registration = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first()
    if registration and registration.cleanup_completed_at and registration.archived_results:
        return json.loads(registration.archived_results)
    return build_results_snapshot(db)

@app.delete("/api/admin/reset")
async def reset_all(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    registration = db.query(RegistrationSettings).filter(RegistrationSettings.id == 1).first()
    now = datetime.utcnow()
    if registration and (
        (registration.voter_registration_end and now >= registration.voter_registration_end)
        or (
            registration.candidate_registration_end
            and now >= registration.candidate_registration_end
        )
    ):
        raise HTTPException(403, "The system cannot be reset after a registration deadline has passed.")
    db.query(Vote).delete()
    db.query(Voter).delete()
    db.query(Candidate).delete()
    db.query(ElectionSettings).delete()
    db.query(RegistrationSettings).delete()
    db.query(AuditLog).delete()
    for store_name in ("passkey_challenges", "verified_voters"):
        if hasattr(app, store_name):
            getattr(app, store_name).clear()
    db.commit()
    logger.warning("All data reset by admin")
    return {"status": "all data reset"}

handler = Mangum(app)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)