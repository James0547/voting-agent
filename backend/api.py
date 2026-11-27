# backend/api.py - Production Version with Neon Database
import os
import base64
import json
import logging
import hashlib
import secrets
from datetime import datetime
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Boolean, Text, BigInteger
from sqlalchemy.orm import declarative_base
from sqlalchemy.orm import sessionmaker, Session
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, rsa, padding
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.backends import default_backend
from cryptography.exceptions import InvalidSignature
import numpy as np

# ===== NEON DATABASE CONFIGURATION =====
NEON_DATABASE_URL = "postgresql://neondb_owner:npg_F3Qo7xpadsWV@ep-wild-mouse-ap158ovg-pooler.c-7.us-east-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

DATABASE_URL = os.environ.get("DATABASE_URL", NEON_DATABASE_URL)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ===== Database Setup =====
logger.info(f"Using database: {DATABASE_URL[:50]}...")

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
    require_face = Column(Boolean, default=True)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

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

# ===== CORS Middleware =====
FRONTEND_URL = os.environ.get("FRONTEND_URL", "http://localhost:5173")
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
        yield db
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

# ===== CRYPTOGRAPHIC FUNCTIONS =====
def generate_challenge() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode('utf-8').rstrip('=')

def hash_fingerprint_data(data: str) -> str:
    return hashlib.sha256(data.encode()).hexdigest()

def parse_public_key(public_key_pem: str):
    try:
        if "-----BEGIN" in public_key_pem:
            return serialization.load_pem_public_key(
                public_key_pem.encode('utf-8'),
                backend=default_backend()
            )
        else:
            return serialization.load_der_public_key(
                base64.b64decode(public_key_pem),
                backend=default_backend()
            )
    except Exception as e:
        logger.error(f"Failed to parse public key: {e}")
        raise HTTPException(400, "Invalid public key format")

def verify_signature_with_public_key(public_key_pem: str, signature_b64: str, data: str) -> bool:
    try:
        public_key = parse_public_key(public_key_pem)
        signature = base64.b64decode(signature_b64)
        data_bytes = data.encode('utf-8')

        if isinstance(public_key, rsa.RSAPublicKey):
            try:
                public_key.verify(
                    signature,
                    data_bytes,
                    padding.PSS(
                        mgf=padding.MGF1(hashes.SHA256()),
                        salt_length=padding.PSS.MAX_LENGTH
                    ),
                    hashes.SHA256()
                )
                return True
            except InvalidSignature:
                return False
        elif isinstance(public_key, ec.EllipticCurvePublicKey):
            try:
                public_key.verify(
                    signature,
                    data_bytes,
                    ec.ECDSA(hashes.SHA256())
                )
                return True
            except InvalidSignature:
                return False
        else:
            logger.error(f"Unsupported key type: {type(public_key)}")
            return False
    except Exception as e:
        logger.error(f"Signature verification error: {e}")
        return False

def generate_fingerprint_challenge(voter_id: str) -> dict:
    challenge = generate_challenge()
    if not hasattr(app, 'challenges'):
        app.challenges = {}

    app.challenges[f"fp_{voter_id}"] = {
        "challenge": challenge,
        "timestamp": datetime.utcnow().timestamp(),
        "used": False
    }

    return {
        "challenge": challenge,
        "voter_id": voter_id,
        "timestamp": datetime.utcnow().isoformat()
    }

def verify_fingerprint_challenge(voter_id: str, challenge: str, signature: str) -> bool:
    if not hasattr(app, 'challenges'):
        return False

    key = f"fp_{voter_id}"
    if key not in app.challenges:
        return False

    stored = app.challenges[key]

    if stored.get("used", False):
        logger.warning(f"Challenge already used for voter {voter_id}")
        return False

    elapsed = datetime.utcnow().timestamp() - stored["timestamp"]
    if elapsed > 300:
        logger.warning(f"Challenge expired for voter {voter_id}")
        return False

    if stored["challenge"] != challenge:
        logger.warning(f"Challenge mismatch for voter {voter_id}")
        return False

    app.challenges[key]["used"] = True
    return True

# ===== SIMPLIFIED FACE RECOGNITION =====
def get_face_embedding_simple(image_base64: str) -> list:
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

def get_face_embedding(image_base64: str) -> list:
    return get_face_embedding_simple(image_base64)

def verify_face(stored_embedding: list, selfie_base64: str, threshold=0.6) -> bool:
    try:
        current_embedding = get_face_embedding(selfie_base64)

        if not current_embedding:
            return False

        stored_array = np.array(stored_embedding)
        current_array = np.array(current_embedding)
        distance = np.linalg.norm(stored_array - current_array)

        logger.info(f"Face verification distance: {distance:.4f} (threshold: {threshold})")

        return distance < 0.6

    except Exception as e:
        logger.error(f"Face verification error: {e}")
        return False

# ===== ENDPOINTS =====

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "version": "3.0.0",
        "timestamp": datetime.utcnow().isoformat(),
        "database": "neon_postgresql",
        "face_recognition": "simplified"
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
            "require_face": True,
            "is_configured": False
        }
    return {
        "voting_start": settings.voting_start.isoformat(),
        "voting_end": settings.voting_end.isoformat(),
        "max_votes_per_voter": settings.max_votes_per_voter,
        "require_fingerprint": settings.require_fingerprint,
        "require_face": settings.require_face,
        "is_configured": True
    }

@app.post("/api/admin/settings")
async def set_settings(request: Request, db: Session = Depends(get_db)):
    try:
        data = await request.json()
        start_str = data.get("start")
        end_str = data.get("end")
        max_votes = data.get("max_votes_per_voter", 1)

        if not start_str or not end_str:
            raise HTTPException(400, "Start and end times are required")

        settings = db.query(ElectionSettings).first()
        if not settings:
            settings = ElectionSettings()

        settings.voting_start = datetime.fromisoformat(start_str.replace('Z', '+00:00'))
        settings.voting_end = datetime.fromisoformat(end_str.replace('Z', '+00:00'))
        settings.max_votes_per_voter = max_votes
        db.add(settings)
        db.commit()

        log_audit("ELECTION_SETTINGS_UPDATED", details=f"Start: {start_str}, End: {end_str}", db=db)

        return {"status": "ok", "message": "Election timer set successfully"}
    except Exception as e:
        logger.error(f"Set settings error: {e}")
        raise HTTPException(400, f"Failed to set settings: {str(e)}")

# ===== Voter Endpoints =====
@app.post("/api/admin/voter")
async def register_voter(request: Request, db: Session = Depends(get_db)):
    try:
        data = await request.json()
        name = data.get("name")
        face_image = data.get("face_image")
        public_key_pem = data.get("public_key")
        ip = request.client.host

        if not name or not face_image:
            raise HTTPException(400, "Name and face image are required")

        existing = db.query(Voter).filter(Voter.full_name == name).first()
        if existing:
            raise HTTPException(400, f"Voter '{name}' already registered with ID: {existing.voter_id}")

        embedding = get_face_embedding(face_image)

        voter_count = db.query(Voter).count()
        voter_number = voter_count + 1
        voter_id = generate_voter_id(voter_number)
        voter_pin = generate_user_pin()

        voter = Voter(
            voter_id=voter_id,
            full_name=name.strip(),
            face_embedding=json.dumps(embedding),
            face_image=face_image,
            voter_pin=voter_pin
        )

        if public_key_pem:
            try:
                parse_public_key(public_key_pem)
                voter.fingerprint_public_key = public_key_pem
                voter.fingerprint_key_type = "ec"
                voter.fingerprint_enrolled_at = datetime.utcnow()
            except Exception as e:
                logger.warning(f"Public key not enrolled at registration: {e}")

        db.add(voter)
        db.commit()
        db.refresh(voter)

        log_audit("VOTER_REGISTERED", voter_id=voter_id, details=f"Name: {name}", ip=ip, db=db)
        logger.info(f"Voter registered: {voter.full_name} (ID: {voter.voter_id})")

        return {
            "voter_id": voter.voter_id,
            "voter_number": voter_number,
            "voter_pin": voter_pin,
            "status": "registered",
            "name": voter.full_name,
            "fingerprint_enrolled": voter.fingerprint_public_key is not None,
            "message": f"Voter '{name}' registered!\nVoter ID: {voter_id}\nPIN: {voter_pin}"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Voter registration error: {e}")
        raise HTTPException(400, f"Registration failed: {str(e)}")

@app.get("/api/admin/voters")
def get_all_voters(db: Session = Depends(get_db)):
    voters = db.query(Voter).all()
    return [
        {
            "id": v.voter_id,
            "name": v.full_name,
            "has_voted": v.has_voted,
            "registered_at": v.registered_at.isoformat(),
            "fingerprint_enrolled": v.fingerprint_public_key is not None,
            "has_pin": v.voter_pin is not None
        }
        for v in voters
    ]

@app.get("/api/admin/voters/{voter_id}")
def get_voter(voter_id: str, db: Session = Depends(get_db)):
    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter:
        raise HTTPException(404, "Voter not found")
    return {
        "id": voter.voter_id,
        "name": voter.full_name,
        "has_voted": voter.has_voted,
        "face_image": voter.face_image,
        "registered_at": voter.registered_at.isoformat(),
        "fingerprint_enrolled": voter.fingerprint_public_key is not None,
        "has_pin": voter.voter_pin is not None
    }

# ===== Fingerprint Enrollment =====
@app.post("/api/mobile/enroll")
async def enroll_fingerprint(request: Request, db: Session = Depends(get_db)):
    try:
        data = await request.json()
        voter_id = data.get("voter_id")
        public_key_pem = data.get("public_key")
        key_type = data.get("key_type", "ec")
        fingerprint_hash = data.get("fingerprint_hash")

        if not voter_id or not public_key_pem:
            raise HTTPException(400, "Voter ID and public key are required")

        try:
            parse_public_key(public_key_pem)
        except Exception:
            raise HTTPException(400, "Invalid public key format. Please use PEM format.")

        voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
        if not voter:
            raise HTTPException(404, "Voter not found")

        voter.fingerprint_public_key = public_key_pem
        voter.fingerprint_key_type = key_type
        voter.fingerprint_hash = fingerprint_hash
        voter.fingerprint_enrolled_at = datetime.utcnow()
        db.commit()

        log_audit("FINGERPRINT_ENROLLED", voter_id=voter_id, db=db)
        logger.info(f"Fingerprint enrolled for voter ID: {voter_id}")

        return {
            "status": "fingerprint enrolled",
            "voter_id": voter.voter_id,
            "key_type": key_type,
            "enrolled_at": voter.fingerprint_enrolled_at.isoformat()
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Fingerprint enrollment error: {e}")
        raise HTTPException(400, f"Enrollment failed: {str(e)}")

@app.get("/api/auth/challenge/{voter_id}")
def get_challenge(voter_id: str, db: Session = Depends(get_db)):
    voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
    if not voter:
        raise HTTPException(404, "Voter not found")

    if not voter.fingerprint_public_key:
        raise HTTPException(400, "Fingerprint not enrolled for this voter")

    challenge_data = generate_fingerprint_challenge(voter_id)
    return challenge_data

# ===== VERIFY VOTER (fixed) =====
@app.post("/api/auth/verify")
async def verify_voter(request: Request, db: Session = Depends(get_db)):
    try:
        data = await request.json()
        voter_id = data.get("voter_id")
        challenge = data.get("challenge")
        signature = data.get("signature")
        selfie = data.get("selfie")
        fingerprint_hash = data.get("fingerprint_hash")
        voter_pin = data.get("voter_pin")
        ip = request.client.host

        # CHANGED: selfie is now optional here (full face check happens at vote time)
        if not all([voter_id, challenge, signature]):
            raise HTTPException(400, "Voter ID, challenge, and signature are required")

        voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
        if not voter:
            log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Voter not found", ip=ip, db=db)
            raise HTTPException(403, "Unregistered voter")

        if voter.has_voted:
            log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Already voted", ip=ip, db=db)
            raise HTTPException(403, "You have already voted and cannot vote again")

        # CHANGED: PIN is now REQUIRED if the voter has one
        if voter.voter_pin:
            if not voter_pin or voter.voter_pin != voter_pin:
                log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Invalid/missing PIN", ip=ip, db=db)
                raise HTTPException(403, "Invalid PIN. Please enter your 6-digit PIN.")

        if not voter.fingerprint_public_key:
            raise HTTPException(400, "Fingerprint not enrolled. Please enroll your fingerprint first.")

        if not verify_fingerprint_challenge(voter_id, challenge, signature):
            log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Invalid challenge", ip=ip, db=db)
            raise HTTPException(403, "Invalid or expired challenge")

        if not verify_signature_with_public_key(
            voter.fingerprint_public_key,
            signature,
            challenge
        ):
            log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Invalid fingerprint", ip=ip, db=db)
            raise HTTPException(403, "Fingerprint verification failed")

        if voter.fingerprint_hash and fingerprint_hash:
            if voter.fingerprint_hash != fingerprint_hash:
                log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Fingerprint hash mismatch", ip=ip, db=db)
                raise HTTPException(403, "Fingerprint does not match enrolled fingerprint")

        # CHANGED: face verification only if a real selfie is provided (skip 'placeholder')
        if selfie and selfie != 'placeholder':
            stored_embedding = json.loads(voter.face_embedding)
            face_valid = verify_face(stored_embedding, selfie, threshold=0.6)
            if not face_valid:
                log_audit("VERIFICATION_FAILED", voter_id=voter_id, details="Face verification failed", ip=ip, db=db)
                raise HTTPException(403, "Face verification failed. Please ensure proper lighting and clear photo.")

        log_audit("VERIFICATION_SUCCESS", voter_id=voter_id, details="Identity verified", ip=ip, db=db)
        logger.info(f"✅ Voter verified: {voter.full_name} (ID: {voter_id})")

        return {
            "verified": True,
            "voter_id": voter.voter_id,
            "voter_name": voter.full_name,
            "has_voted": voter.has_voted,
            "message": "Identity verified successfully! You can now vote."
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Verification error: {e}")
        raise HTTPException(400, f"Verification failed: {str(e)}")

# ===== CAST VOTE (fixed) =====
@app.post("/api/auth/vote")
async def cast_vote(request: Request, db: Session = Depends(get_db)):
    try:
        data = await request.json()
        voter_id = data.get("voter_id")
        candidate_id = data.get("candidate_id")
        challenge = data.get("challenge")
        signature = data.get("signature")
        selfie = data.get("selfie")
        fingerprint_hash = data.get("fingerprint_hash")
        voter_pin = data.get("voter_pin")
        ip = request.client.host

        if not all([voter_id, candidate_id, challenge, signature, selfie]):
            raise HTTPException(400, "All fields are required")

        settings = db.query(ElectionSettings).first()
        if not settings:
            raise HTTPException(400, "Election settings not configured. Please set election timer first.")

        now = datetime.utcnow()
        if now < settings.voting_start:
            raise HTTPException(403, f"Election has not started yet. Starts at {settings.voting_start}")
        if now > settings.voting_end:
            raise HTTPException(403, f"Election has ended. Ended at {settings.voting_end}")

        voter = db.query(Voter).filter(Voter.voter_id == voter_id).first()
        if not voter:
            log_audit("VOTE_FAILED", voter_id=voter_id, details="Voter not found", ip=ip, db=db)
            raise HTTPException(403, "Unregistered voter")

        if voter.has_voted:
            log_audit("VOTE_FAILED", voter_id=voter_id, details="Already voted", ip=ip, db=db)
            raise HTTPException(403, "You have already voted and cannot vote again")

        # CHANGED: PIN is now REQUIRED if the voter has one
        if voter.voter_pin:
            if not voter_pin or voter.voter_pin != voter_pin:
                log_audit("VOTE_FAILED", voter_id=voter_id, details="Invalid/missing PIN", ip=ip, db=db)
                raise HTTPException(403, "Invalid PIN. Please enter your 6-digit PIN.")

        if not voter.fingerprint_public_key:
            raise HTTPException(400, "Fingerprint not enrolled")

        if not verify_fingerprint_challenge(voter_id, challenge, signature):
            log_audit("VOTE_FAILED", voter_id=voter_id, details="Invalid challenge", ip=ip, db=db)
            raise HTTPException(403, "Invalid or expired challenge")

        if not verify_signature_with_public_key(
            voter.fingerprint_public_key,
            signature,
            challenge
        ):
            log_audit("VOTE_FAILED", voter_id=voter_id, details="Invalid signature", ip=ip, db=db)
            raise HTTPException(403, "Fingerprint verification failed")

        if voter.fingerprint_hash and fingerprint_hash:
            if voter.fingerprint_hash != fingerprint_hash:
                log_audit("VOTE_FAILED", voter_id=voter_id, details="Fingerprint hash mismatch during vote", ip=ip, db=db)
                raise HTTPException(403, "Fingerprint does not match enrolled fingerprint")

        # Face verification is still mandatory at vote time
        stored_embedding = json.loads(voter.face_embedding)
        face_valid = verify_face(stored_embedding, selfie, threshold=0.6)
        if not face_valid:
            log_audit("VOTE_FAILED", voter_id=voter_id, details="Face verification failed during vote", ip=ip, db=db)
            raise HTTPException(403, "Face verification failed")

        candidate = db.query(Candidate).filter(Candidate.candidate_id == candidate_id).first()
        if not candidate:
            raise HTTPException(404, "Candidate not found")

        vote_count = db.query(Vote).filter(Vote.voter_id == voter_id).count()
        if vote_count >= settings.max_votes_per_voter:
            raise HTTPException(400, f"Voting limit reached. You can vote for up to {settings.max_votes_per_voter} candidate(s).")

        transaction_id = generate_transaction_id()
        new_vote = Vote(
            voter_id=voter_id,
            candidate_id=candidate_id,
            voter_fingerprint_hash=fingerprint_hash,
            transaction_id=transaction_id
        )
        db.add(new_vote)
        voter.has_voted = True
        db.commit()

        log_audit("VOTE_CAST", voter_id=voter_id, details=f"Voted for {candidate.full_name} ({candidate_id})", ip=ip, db=db)
        logger.info(f"✅ Vote cast: Voter {voter_id} -> Candidate {candidate_id} (TXN: {transaction_id})")

        remaining = settings.max_votes_per_voter - (vote_count + 1)

        return {
            "status": "vote cast",
            "transaction_id": transaction_id,
            "voter_id": voter_id,
            "candidate_id": candidate_id,
            "remaining": remaining,
            "total_used": vote_count + 1,
            "message": f"Vote cast successfully! Transaction: {transaction_id}"
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Vote casting error: {e}")
        raise HTTPException(400, f"Vote failed: {str(e)}")

# ===== Candidate Endpoints =====
@app.post("/api/admin/candidate")
async def register_candidate(request: Request, db: Session = Depends(get_db)):
    try:
        data = await request.json()
        name = data.get("name")
        role = data.get("role")
        image = data.get("image", "")

        if not name or not role:
            raise HTTPException(400, "Name and role are required")

        existing = db.query(Candidate).filter(
            Candidate.full_name == name.strip(),
            Candidate.role == role.strip()
        ).first()
        if existing:
            raise HTTPException(400, f"Candidate '{name}' for '{role}' already exists with ID: {existing.candidate_id}")

        candidate_count = db.query(Candidate).count()
        candidate_number = candidate_count + 1
        candidate_id = generate_candidate_id(candidate_number)

        candidate = Candidate(
            candidate_id=candidate_id,
            full_name=name.strip(),
            role=role.strip(),
            image_url=image if image else None
        )
        db.add(candidate)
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
def get_all_candidates(db: Session = Depends(get_db)):
    candidates = db.query(Candidate).all()
    return [
        {
            "id": c.candidate_id,
            "name": c.full_name,
            "role": c.role,
            "image_url": c.image_url
        }
        for c in candidates
    ]

@app.delete("/api/admin/candidates/{candidate_id}")
def delete_candidate(candidate_id: str, db: Session = Depends(get_db)):
    candidate = db.query(Candidate).filter(Candidate.candidate_id == candidate_id).first()
    if not candidate:
        raise HTTPException(404, "Candidate not found")
    db.delete(candidate)
    db.commit()
    log_audit("CANDIDATE_DELETED", details=f"{candidate.full_name} ({candidate_id})", db=db)
    return {"status": "deleted"}

@app.get("/api/admin/results")
def get_results(db: Session = Depends(get_db)):
    candidates = db.query(Candidate).all()
    total_votes = db.query(Vote).count()

    result = []
    for c in candidates:
        vote_count = db.query(Vote).filter(Vote.candidate_id == c.candidate_id).count()
        percentage = (vote_count / total_votes * 100) if total_votes > 0 else 0
        result.append({
            "candidate": c.full_name,
            "role": c.role,
            "votes": vote_count,
            "percentage": round(percentage, 2)
        })

    result.sort(key=lambda x: x["votes"], reverse=True)
    return {
        "results": result,
        "total_ballots": total_votes,
        "timestamp": datetime.utcnow().isoformat(),
        "winner": result[0]["candidate"] if result and result[0]["votes"] > 0 else None
    }

@app.delete("/api/admin/reset")
async def reset_all(request: Request, db: Session = Depends(get_db)):
    db.query(Vote).delete()
    db.query(Voter).delete()
    db.query(Candidate).delete()
    db.query(ElectionSettings).delete()
    db.query(AuditLog).delete()
    if hasattr(app, 'challenges'):
        app.challenges.clear()
    db.commit()
    logger.warning("All data reset by admin")
    return {"status": "all data reset"}

handler = Mangum(app)

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)