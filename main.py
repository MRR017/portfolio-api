import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import (
    Boolean,
    Column,
    Integer,
    MetaData,
    Table,
    Text,
    create_engine,
    func,
    inspect,
    select,
    text,
)


def load_local_env():
    """Load key=value pairs from .env if present without overriding OS env vars."""
    env_path = Path(__file__).resolve().parent / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


load_local_env()

ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_SECRET = os.getenv("ADMIN_SECRET", "")
DATABASE_PATH = os.getenv("DATABASE_PATH", "portfolio.db")
RAW_DATABASE_URL = os.getenv("DATABASE_URL", "").strip()
if RAW_DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = RAW_DATABASE_URL.replace("postgres://", "postgresql://", 1)
elif RAW_DATABASE_URL:
    DATABASE_URL = RAW_DATABASE_URL
else:
    DATABASE_URL = f"sqlite:///{DATABASE_PATH}"

ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
TOKEN_TTL_SECONDS = 60 * 60 * 12  # 12 hours

engine_kwargs = {"pool_pre_ping": True}
if DATABASE_URL.startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False}

engine = create_engine(DATABASE_URL, **engine_kwargs)
metadata = MetaData()

projects_table = Table(
    "projects",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", Text, nullable=False),
    Column("description", Text, nullable=False),
    Column("tags", Text, nullable=False),
    Column("demo_link", Text, default=""),
    Column("github_link", Text, default=""),
    Column("image_url", Text, default=""),
)

profile_table = Table(
    "profile",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("logo_text", Text),
    Column("hero_greeting", Text),
    Column("name", Text),
    Column("title", Text),
    Column("description", Text),
    Column("email", Text),
    Column("github_url", Text),
    Column("footer_heading", Text),
    Column("footer_text", Text),
    Column("skills_json", Text),
    Column("photo_url", Text, default=""),
    Column("linkedin_url", Text, default=""),
    Column("cv_url", Text, default=""),
    Column("availability_status", Text, default="Tersedia untuk Kolaborasi"),
)

messages_table = Table(
    "messages",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", Text, nullable=False),
    Column("email", Text, nullable=False),
    Column("message", Text, nullable=False),
    Column("created_at", Text, nullable=False),
    Column("is_read", Boolean, nullable=False, default=False),
)


def _ensure_column(conn, table_name: str, col_name: str, col_def: str):
    inspector = inspect(conn)
    existing = {col["name"] for col in inspector.get_columns(table_name)}
    if col_name not in existing:
        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def init_db():
    metadata.create_all(engine)
    with engine.begin() as conn:
        _ensure_column(conn, "projects", "image_url", "TEXT DEFAULT ''")
        _ensure_column(conn, "profile", "photo_url", "TEXT DEFAULT ''")
        _ensure_column(conn, "profile", "linkedin_url", "TEXT DEFAULT ''")
        _ensure_column(conn, "profile", "cv_url", "TEXT DEFAULT ''")
        _ensure_column(
            conn,
            "profile",
            "availability_status",
            "TEXT DEFAULT 'Tersedia untuk Kolaborasi'",
        )

        profile_count = conn.execute(
            select(func.count()).select_from(profile_table)
        ).scalar_one()
        if profile_count == 0:
            default_skills = json.dumps(
                [
                    {"name": "React", "desc": "Frontend UI & Komponen Interaktif"},
                    {"name": "Python", "desc": "Backend Logic & FastAPI"},
                    {"name": "Tailwind CSS", "desc": "Sistem Desain & Responsive Styling"},
                    {"name": "UI/UX Design", "desc": "Alur Pengguna & Antarmuka"},
                ]
            )
            conn.execute(
                profile_table.insert().values(
                    id=1,
                    logo_text="Raiga.",
                    hero_greeting="Halo, saya",
                    name="Raiga",
                    title="Web & Product Builder · Frontend Developer · UI/UX",
                    description=(
                        "Saya merancang dan membangun aplikasi web yang bersih, responsif, "
                        "dan mudah digunakan—menggabungkan pengembangan frontend dengan React, "
                        "perancangan UI/UX, serta pengembangan backend menggunakan Python."
                    ),
                    email="email@anda.com",
                    github_url="https://github.com",
                    footer_heading="Tertarik untuk Berkolaborasi?",
                    footer_text=(
                        "Saya saat ini terbuka untuk peluang baru dan kolaborasi "
                        "proyek web maupun desain antarmuka."
                    ),
                    skills_json=default_skills,
                    photo_url="",
                    linkedin_url="",
                    cv_url="",
                    availability_status="Tersedia untuk Kolaborasi",
                )
            )

        projects_count = conn.execute(
            select(func.count()).select_from(projects_table)
        ).scalar_one()
        if projects_count == 0:
            conn.execute(
                projects_table.insert(),
                [
                    {
                        "title": "Sistem Kasir Warung Makan",
                        "description": (
                            "Aplikasi Point of Sale (POS) sederhana untuk warung makan. "
                            "Dilengkapi fitur manajemen meja, pencatatan pesanan real-time, "
                            "dan laporan penjualan harian."
                        ),
                        "tags": "React,Python,SQLite",
                        "demo_link": "/demo/warung-makan",
                        "github_link": "#",
                        "image_url": "/images/warung.jpg",
                    },
                    {
                        "title": "Cafe Inventory & Loyalty",
                        "description": (
                            "Platform manajemen stok bahan baku cafe terintegrasi dengan "
                            "sistem poin pelanggan (Loyalty Program). Antarmuka modern "
                            "dengan mode gelap."
                        ),
                        "tags": "React,FastAPI,Tailwind",
                        "demo_link": "/demo/cafe",
                        "github_link": "#",
                        "image_url": "/images/cafe.jpg",
                    },
                    {
                        "title": "Laundry Tracker Apps",
                        "description": (
                            "Sistem pelacakan status cucian pelanggan berbasis web. "
                            "Pelanggan dapat mengecek status pakaian mereka melalui resi digital."
                        ),
                        "tags": "React,Python,PostgreSQL",
                        "demo_link": "/demo/laundry",
                        "github_link": "#",
                        "image_url": "/images/laundry.jpg",
                    },
                    {
                        "title": "Kli's Hotel Bali — Boutique Art Hotel",
                        "description": (
                            "Website hotel butik modern bernuansa seni di Seminyak, Bali. "
                            "Dilengkapi widget reservasi interaktif, kode promo, etalase "
                            "kamar & suite, menu restoran, filter atraksi lokal, dan galeri lightbox."
                        ),
                        "tags": "HTML5,Tailwind CSS,JavaScript,UI/UX",
                        "demo_link": "/demo/klis-hotel",
                        "github_link": "#",
                        "image_url": "/images/klis-hotel.jpg",
                    },
                ],
            )


init_db()

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


def _get_signing_key() -> bytes:
    secret_source = ADMIN_SECRET or ADMIN_PASSWORD
    if not secret_source:
        raise HTTPException(
            status_code=503,
            detail="Server admin belum dikonfigurasi (ADMIN_PASSWORD kosong).",
        )
    return hashlib.sha256(secret_source.encode("utf-8")).digest()


def create_admin_token() -> str:
    payload = json.dumps({"role": "admin", "exp": int(time.time()) + TOKEN_TTL_SECONDS})
    encoded_payload = base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")
    signature = hmac.new(
        _get_signing_key(), encoded_payload.encode("ascii"), hashlib.sha256
    ).hexdigest()
    return f"{encoded_payload}.{signature}"


def require_admin(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Akses ditolak: token diperlukan.")
    token = authorization.split(" ", 1)[1].strip()
    if "." not in token:
        raise HTTPException(status_code=401, detail="Token tidak valid.")
    encoded_payload, signature = token.split(".", 1)
    expected_sig = hmac.new(
        _get_signing_key(), encoded_payload.encode("ascii"), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(signature, expected_sig):
        raise HTTPException(status_code=401, detail="Token tidak valid.")
    try:
        payload = json.loads(base64.urlsafe_b64decode(encoded_payload.encode("ascii")))
    except Exception:
        raise HTTPException(status_code=401, detail="Token rusak.")
    if payload.get("role") != "admin" or payload.get("exp", 0) < time.time():
        raise HTTPException(status_code=401, detail="Sesi telah berakhir.")
    return payload


# Models
class ProjectBase(BaseModel):
    title: str
    description: str
    tags: str
    demo_link: Optional[str] = ""
    github_link: Optional[str] = ""
    image_url: Optional[str] = ""


class ProjectResponse(ProjectBase):
    id: int


class ProfileBase(BaseModel):
    logo_text: str
    hero_greeting: str
    name: str
    title: str
    description: str
    email: str
    github_url: str
    footer_heading: str
    footer_text: str
    skills_json: str
    photo_url: Optional[str] = ""
    linkedin_url: Optional[str] = ""
    cv_url: Optional[str] = ""
    availability_status: Optional[str] = "Tersedia untuk Kolaborasi"


class MessageCreate(BaseModel):
    name: str
    email: str
    message: str


class MessageReadUpdate(BaseModel):
    is_read: bool


class MessageResponse(BaseModel):
    id: int
    name: str
    email: str
    message: str
    created_at: str
    is_read: bool


class LoginRequest(BaseModel):
    password: str


def _row_to_profile(row_mapping) -> dict:
    data = dict(row_mapping)
    data["photo_url"] = data.get("photo_url") or ""
    data["linkedin_url"] = data.get("linkedin_url") or ""
    data["cv_url"] = data.get("cv_url") or ""
    if data.get("availability_status") is None:
        data["availability_status"] = "Tersedia untuk Kolaborasi"
    return data


# API Routes
@app.get("/api/health")
def health_check():
    return {"status": "ok"}


@app.post("/api/login")
def login(req: LoginRequest):
    if not ADMIN_PASSWORD:
        raise HTTPException(
            status_code=503,
            detail="Server admin belum dikonfigurasi (ADMIN_PASSWORD kosong).",
        )
    if secrets.compare_digest(req.password, ADMIN_PASSWORD):
        return {"success": True, "token": create_admin_token()}
    raise HTTPException(status_code=401, detail="Password salah")


@app.get("/api/profile", response_model=ProfileBase)
def get_profile():
    with engine.connect() as conn:
        row = conn.execute(select(profile_table).where(profile_table.c.id == 1)).mappings().first()
        if not row:
            raise HTTPException(status_code=404, detail="Profil tidak ditemukan")
        return _row_to_profile(row)


@app.put("/api/profile", dependencies=[Depends(require_admin)])
def update_profile(profile: ProfileBase):
    with engine.begin() as conn:
        conn.execute(
            profile_table.update()
            .where(profile_table.c.id == 1)
            .values(
                logo_text=profile.logo_text,
                hero_greeting=profile.hero_greeting,
                name=profile.name,
                title=profile.title,
                description=profile.description,
                email=profile.email,
                github_url=profile.github_url,
                footer_heading=profile.footer_heading,
                footer_text=profile.footer_text,
                skills_json=profile.skills_json,
                photo_url=profile.photo_url or "",
                linkedin_url=profile.linkedin_url or "",
                cv_url=profile.cv_url or "",
                availability_status=profile.availability_status or "",
            )
        )
    return {"message": "Profil berhasil diperbarui"}


@app.get("/api/projects", response_model=List[ProjectResponse])
def get_projects():
    with engine.connect() as conn:
        rows = conn.execute(
            select(projects_table).order_by(projects_table.c.id.desc())
        ).mappings().all()
        return [dict(r) for r in rows]


@app.post("/api/projects", response_model=ProjectResponse, dependencies=[Depends(require_admin)])
def create_project(project: ProjectBase):
    with engine.begin() as conn:
        result = conn.execute(
            projects_table.insert().values(
                title=project.title,
                description=project.description,
                tags=project.tags,
                demo_link=project.demo_link or "",
                github_link=project.github_link or "",
                image_url=project.image_url or "",
            )
        )
        new_id = result.inserted_primary_key[0]
    return {**project.model_dump(), "id": new_id}


@app.put(
    "/api/projects/{project_id}",
    response_model=ProjectResponse,
    dependencies=[Depends(require_admin)],
)
def update_project(project_id: int, project: ProjectBase):
    with engine.begin() as conn:
        result = conn.execute(
            projects_table.update()
            .where(projects_table.c.id == project_id)
            .values(
                title=project.title,
                description=project.description,
                tags=project.tags,
                demo_link=project.demo_link or "",
                github_link=project.github_link or "",
                image_url=project.image_url or "",
            )
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Project not found")
    return {**project.model_dump(), "id": project_id}


@app.delete("/api/projects/{project_id}", dependencies=[Depends(require_admin)])
def delete_project(project_id: int):
    with engine.begin() as conn:
        result = conn.execute(
            projects_table.delete().where(projects_table.c.id == project_id)
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Project not found")
    return {"message": "Project deleted successfully"}


@app.post("/api/messages", response_model=MessageResponse)
def create_message(msg: MessageCreate):
    name = msg.name.strip()
    email = msg.email.strip()
    body = msg.message.strip()
    if not name or not email or not body or "@" not in email:
        raise HTTPException(status_code=400, detail="Nama, email valid, dan pesan wajib diisi.")
    created_at = datetime.now(timezone.utc).isoformat()
    with engine.begin() as conn:
        result = conn.execute(
            messages_table.insert().values(
                name=name,
                email=email,
                message=body,
                created_at=created_at,
                is_read=False,
            )
        )
        new_id = result.inserted_primary_key[0]
    return {
        "id": new_id,
        "name": name,
        "email": email,
        "message": body,
        "created_at": created_at,
        "is_read": False,
    }


@app.get(
    "/api/messages",
    response_model=List[MessageResponse],
    dependencies=[Depends(require_admin)],
)
def get_messages():
    with engine.connect() as conn:
        rows = conn.execute(
            select(messages_table).order_by(messages_table.c.id.desc())
        ).mappings().all()
        return [dict(r) for r in rows]


@app.patch(
    "/api/messages/{message_id}/read",
    dependencies=[Depends(require_admin)],
)
def mark_message_read(message_id: int, payload: MessageReadUpdate):
    with engine.begin() as conn:
        result = conn.execute(
            messages_table.update()
            .where(messages_table.c.id == message_id)
            .values(is_read=payload.is_read)
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pesan tidak ditemukan")
    return {"id": message_id, "is_read": payload.is_read}


@app.delete("/api/messages/{message_id}", dependencies=[Depends(require_admin)])
def delete_message(message_id: int):
    with engine.begin() as conn:
        result = conn.execute(
            messages_table.delete().where(messages_table.c.id == message_id)
        )
        if result.rowcount == 0:
            raise HTTPException(status_code=404, detail="Pesan tidak ditemukan")
    return {"message": "Pesan berhasil dihapus"}
