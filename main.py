import base64
import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel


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
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
TOKEN_TTL_SECONDS = 60 * 60 * 12  # 12 hours

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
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


def get_db():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            tags TEXT NOT NULL,
            demo_link TEXT,
            github_link TEXT,
            image_url TEXT DEFAULT ''
        )
        """
    )
    proj_cols = [row[1] for row in conn.execute("PRAGMA table_info(projects)").fetchall()]
    if "image_url" not in proj_cols:
        conn.execute("ALTER TABLE projects ADD COLUMN image_url TEXT DEFAULT ''")

    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS profile (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            logo_text TEXT,
            hero_greeting TEXT,
            name TEXT,
            title TEXT,
            description TEXT,
            email TEXT,
            github_url TEXT,
            footer_heading TEXT,
            footer_text TEXT,
            skills_json TEXT,
            photo_url TEXT DEFAULT ''
        )
        """
    )
    cols = [row[1] for row in conn.execute("PRAGMA table_info(profile)").fetchall()]
    if "photo_url" not in cols:
        conn.execute("ALTER TABLE profile ADD COLUMN photo_url TEXT DEFAULT ''")

    cursor = conn.cursor()
    cursor.execute("SELECT COUNT(*) FROM profile")
    if cursor.fetchone()[0] == 0:
        default_skills = json.dumps(
            [
                {"name": "React", "desc": "Frontend UI & Komponen Interaktif"},
                {"name": "Python", "desc": "Backend Logic & FastAPI"},
                {"name": "Tailwind CSS", "desc": "Sistem Desain & Responsive Styling"},
                {"name": "UI/UX Design", "desc": "Alur Pengguna & Antarmuka"},
            ]
        )
        conn.execute(
            """
            INSERT INTO profile (
                id, logo_text, hero_greeting, name, title, description,
                email, github_url, footer_heading, footer_text, skills_json, photo_url
            )
            VALUES (
                1, 'Raiga.', 'Halo, saya', 'Raiga',
                'Web & Product Builder · Frontend Developer · UI/UX',
                'Saya merancang dan membangun aplikasi web yang bersih, responsif, dan mudah digunakan—menggabungkan pengembangan frontend dengan React, perancangan UI/UX, serta pengembangan backend menggunakan Python.',
                'email@anda.com', 'https://github.com',
                'Tertarik untuk Berkolaborasi?',
                'Saya saat ini terbuka untuk peluang baru dan kolaborasi proyek web maupun desain antarmuka.',
                ?, ''
            )
            """,
            (default_skills,),
        )
    conn.commit()
    conn.close()


init_db()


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


class LoginRequest(BaseModel):
    password: str


# API Routes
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
    conn = get_db()
    row = conn.execute("SELECT * FROM profile WHERE id = 1").fetchone()
    conn.close()
    return dict(row)


@app.put("/api/profile", dependencies=[Depends(require_admin)])
def update_profile(profile: ProfileBase):
    conn = get_db()
    conn.execute(
        """
        UPDATE profile
        SET logo_text=?, hero_greeting=?, name=?, title=?, description=?,
            email=?, github_url=?, footer_heading=?, footer_text=?, skills_json=?, photo_url=?
        WHERE id=1
        """,
        (
            profile.logo_text,
            profile.hero_greeting,
            profile.name,
            profile.title,
            profile.description,
            profile.email,
            profile.github_url,
            profile.footer_heading,
            profile.footer_text,
            profile.skills_json,
            profile.photo_url or "",
        ),
    )
    conn.commit()
    conn.close()
    return {"message": "Profil berhasil diperbarui"}


@app.get("/api/projects", response_model=List[ProjectResponse])
def get_projects():
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM projects ORDER BY id DESC")
    rows = cursor.fetchall()
    conn.close()
    return [dict(row) for row in rows]


@app.post("/api/projects", response_model=ProjectResponse, dependencies=[Depends(require_admin)])
def create_project(project: ProjectBase):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO projects (title, description, tags, demo_link, github_link, image_url)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            project.title,
            project.description,
            project.tags,
            project.demo_link,
            project.github_link,
            project.image_url,
        ),
    )
    conn.commit()
    new_id = cursor.lastrowid
    conn.close()
    return {**project.model_dump(), "id": new_id}


@app.delete("/api/projects/{project_id}", dependencies=[Depends(require_admin)])
def delete_project(project_id: int):
    conn = get_db()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    conn.commit()
    if cursor.rowcount == 0:
        conn.close()
        raise HTTPException(status_code=404, detail="Project not found")
    conn.close()
    return {"message": "Project deleted successfully"}
