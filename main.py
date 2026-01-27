from datetime import datetime, timedelta
import os
import uuid
import secrets
import time
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import (
    FastAPI,
    Form,
    Request,
    UploadFile,
    File,
    Cookie,
    Body,
    WebSocket,
    HTTPException,
    Response,
)
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.websockets import WebSocketDisconnect

import asyncpg
import aiofiles
import jwt as pyjwt
import bcrypt
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST, start_http_server

from metrics import (
    REQUEST_COUNT,
    ERROR_COUNT,
    REQUEST_LATENCY,
    POST_COUNT,
    USER_COUNT,
    WEBSOCKET_CONNECTIONS,
)


# Laeme keskkonna muutujad .env failist
load_dotenv()
# Andmebaasi ühenduse URL
# Formaat: postgresql://kasutaja:parool@host:port/andmebaas
DATABASE_URL = os.getenv("DATABASE_URL")
JWT_SECRET = os.getenv("JWT_SECRET", "supersecretjwtkey")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
# Lubatud pildiformaadid
ALLOWED_EXTENSIONS_STR = os.getenv("ALLOWED_EXTENSIONS", ".png,.jpg,.jpeg,.gif")
ALLOWED_EXTENSIONS = set(ext.strip() for ext in ALLOWED_EXTENSIONS_STR.split(","))
# JWT tokenite turvariski haldamiseks kasutame lühikest kehtivusaega ja refresh tokeneid
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "30"))

"""
rakenduse elutsükkel, loob andmebaasi ühenduste pooli kcopäivitamisel, 
sulgeb väljalülitamisel
"""


@asynccontextmanager
async def lifespan(fastapi_app: FastAPI):
    try:
        fastapi_app.state.db = await asyncpg.create_pool(DATABASE_URL)
    except Exception as e:
        print("Andmebaasiühendus ebaõnnestus: ", e)
        raise e

    # Start Prometheus metrics server on port 9000 in a separate thread
    # This ensures metrics are exposed from the same process where they're incremented
    # Metrics are already imported at the top of the file, so they're in the default registry
    def start_metrics():
        try:
            start_http_server(9000)
            print("[METRICS] Prometheus metrics server started on port 9000")
        except Exception as e:
            print(f"[METRICS] Error starting metrics server: {e}")
            raise

    metrics_thread = threading.Thread(target=start_metrics, daemon=True)
    metrics_thread.start()

    time.sleep(0.1)

    yield
    await fastapi_app.state.db.close()


# FastAPI rakenduse loomine
app = FastAPI(lifespan=lifespan)

# Jinja2 mallid HTML-i renderdamiseks
templates = Jinja2Templates(directory="./src")
# Üleslaaditud piltide kaust
uploads_dir = Path("./src/uploads")
uploads_dir.mkdir(exist_ok=True)
# Monteerime /uploads URL-i, et pildid oleksid veebis kättesaadavad
app.mount("/uploads", StaticFiles(directory="./src/uploads"), name="uploads")


class ConnectionManager:
    def __init__(self):
        self.active_connections: list[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        WEBSOCKET_CONNECTIONS.inc()

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
            WEBSOCKET_CONNECTIONS.dec()

    async def broadcast(self, message: dict):
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except (WebSocketDisconnect, RuntimeError):
                disconnected.append(connection)

        # Eemalda katkised ühendused
        for connection in disconnected:
            if connection in self.active_connections:
                self.active_connections.remove(connection)
                WEBSOCKET_CONNECTIONS.dec()


manager = ConnectionManager()


# JWT ja autentimise funktsioonid
def create_access_token(user_id: int, username: str) -> str:
    """Loob lühikese kehtivusajaga access tokeni"""
    payload = {
        "sub": str(user_id),
        "username": username,
        "exp": datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
        "type": "access",
    }
    return pyjwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


def create_refresh_token() -> str:
    """Loob  refresh tokeni, mis salvestatakse andmebaasi ja
    kasutatakse uute access tokenite saamiseks"""
    return secrets.token_urlsafe(32)


async def save_refresh_token(user_id: int, token: str):
    """Salvestab refresh tokeni andmebaasi koos aegumiskuupäevaga"""
    expires_at = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    async with app.state.db.acquire() as connection:
        await connection.execute(
            """
            INSERT INTO kleddit.refresh_tokens (user_id, token, expires_at)
            VALUES ($1, $2, $3)
            """,
            user_id,
            token,
            expires_at,
        )


async def verify_refresh_token(token: str) -> Optional[int]:
    """Kontrollib refresh tokenit ja tagastab user_id kui kehtiv.
    Kustutab tokeni kui aegunud.
    Tagastab None kui token on kehtetu või aegunud."""
    async with app.state.db.acquire() as connection:
        result = await connection.fetchrow(
            """
            SELECT user_id, expires_at
            FROM kleddit.refresh_tokens
            WHERE token = $1
            """,
            token,
        )
        if not result:
            return None

        if result["expires_at"] < datetime.utcnow():
            # Token on aegunud, kustutame selle
            await connection.execute(
                "DELETE FROM kleddit.refresh_tokens WHERE token = $1", token
            )
            return None

        return result["user_id"]


async def delete_refresh_token(token: str):
    """Kustutab refresh tokeni andmebaasist (kasutatakse väljalogimisel)."""
    async with app.state.db.acquire() as connection:
        await connection.execute(
            "DELETE FROM kleddit.refresh_tokens WHERE token = $1", token
        )


def get_current_user(token: Optional[str]) -> tuple[str, bool]:
    """
    Eraldab kasutajanime JWT tokenist.
    Tagastab: (username, is_valid)
        - username: eraldatud kasutajanimi või "anonymous" kui token puudub/kehtetu
        - is_valid: True kui token kehtiv, False kui aegunud
    """
    if not token:
        return "anonymous", True
    try:
        decoded = pyjwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return decoded.get("username", "anonymous"), True
    except pyjwt.ExpiredSignatureError:
        return "anonymous", False  # Token aegunud
    except pyjwt.InvalidTokenError:
        return "anonymous", True


# Laeb kõik postitused andmebaasist, sorteerib uuemad enne.
async def get_all_posts():
    async with app.state.db.acquire() as connection:
        rows = await connection.fetch(
            """
            SELECT id,
                   nickname,
                   title,
                   user_post,
                   image_url,
                   upvotes,
                   downvotes,
                   is_anonymous,
                   is_private,
                   user_id
            FROM kleddit.posts
            ORDER BY created_at DESC
            """
        )
        return [dict(row) for row in rows]


async def get_user_votes_dict(user_id: int):
    """Laeb kasutaja hääled ja tagastab sõnastiku"""
    async with app.state.db.acquire() as connection:
        user_votes = await connection.fetch(
            """SELECT post_id, vote_type
            FROM kleddit.votes WHERE user_id = $1""",
            user_id,
        )
        return {str(vote["post_id"]): vote["vote_type"] for vote in user_votes}


def add_user_votes_to_posts(posts, votes_dict):
    """Lisab igale postitusele kasutaja hääle info"""
    for post in posts:
        post["user_vote"] = votes_dict.get(str(post["id"]))
    return posts


# Endpoindid
# Avalehekülg
@app.get("/")
async def root(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


# lehekülg, kus kuvatakse postitused
@app.get("/posts")
async def posts_page(
    request: Request,
    token: Optional[str] = Cookie(None),
    refresh_token: Optional[str] = Cookie(None),
):
    posts = await get_all_posts()
    username, token_valid = get_current_user(token)
    user_authenticated = username != "anonymous"
    current_user_id = None

    # Kui access token on aegunud, proovime refresh tokeniga uut luua
    if not token_valid and refresh_token:
        user_id = await verify_refresh_token(refresh_token)
        if user_id:
            async with app.state.db.acquire() as connection:
                user_row = await connection.fetchrow(
                    "SELECT username FROM kleddit.users WHERE id = $1", user_id
                )
                if user_row:
                    username = user_row["username"]
                    user_authenticated = True
                    token = create_access_token(user_id, username)

                    votes_dict = await get_user_votes_dict(user_id)
                    posts = [
                        p
                        for p in posts
                        if not p["is_private"] or p["user_id"] == user_id
                    ]
                    posts = add_user_votes_to_posts(posts, votes_dict)

                    response = templates.TemplateResponse(
                        "posts.html",
                        {
                            "request": request,
                            "posts": posts,
                            "user_authenticated": user_authenticated,
                            "username": username,
                            "current_user_id": user_id,
                        },
                    )
                    response.set_cookie(
                        "token",
                        token,
                        httponly=True,
                        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
                        secure=True,
                        samesite="lax",
                    )
                    return response

    # Kui token kehtib või refresh token puudub
    if user_authenticated:
        async with app.state.db.acquire() as connection:
            user_row = await connection.fetchrow(
                "SELECT id FROM kleddit.users WHERE username = $1", username
            )
            user_id = user_row["id"]
            current_user_id = user_id

        votes_dict = await get_user_votes_dict(user_id)
        posts = [p for p in posts if not p["is_private"] or p["user_id"] == user_id]
        posts = add_user_votes_to_posts(posts, votes_dict)
    else:
        posts = [p for p in posts if not p["is_private"]]
        posts = add_user_votes_to_posts(posts, {})

    return templates.TemplateResponse(
        "posts.html",
        {
            "request": request,
            "posts": posts,
            "user_authenticated": user_authenticated,
            "username": username,
            "current_user_id": current_user_id,
        },
    )


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint reaalajas uuenduste jaoks"""
    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket)


async def save_uploaded_image(image: UploadFile, post_id: str) -> Optional[str]:
    ext = os.path.splitext(image.filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ValueError("Unsupported file type")
    save_path = os.path.join(uploads_dir, f"{post_id}{ext}")
    async with aiofiles.open(save_path, "wb") as buffer:
        content = await image.read()
        await buffer.write(content)
    return f"/uploads/{post_id}{ext}"


@app.post("/toggle_privacy/{post_id}")
async def toggle_privacy(
    post_id: str,
    token: Optional[str] = Cookie(None),
    body: dict = Body(...),
):
    username, _ = get_current_user(token)
    if username == "anonymous":
        return JSONResponse({"error": "Not authorized"}, status_code=401)

    new_status = body.get("is_private")
    async with app.state.db.acquire() as connection:
        post = await connection.fetchrow(
            "SELECT user_id FROM kleddit.posts WHERE id = $1", post_id
        )
        if not post:
            return JSONResponse({"error": "Post not found"}, status_code=404)

        decoded = pyjwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = int(decoded.get("sub"))

        # Kontroll, et ainult autor saab muuta
        if post["user_id"] != user_id:
            return JSONResponse({"error": "Forbidden"}, status_code=403)

        await connection.execute(
            "UPDATE kleddit.posts SET is_private = $1 WHERE id = $2",
            new_status,
            post_id,
        )

    await manager.broadcast(
        {
            "type": "privacy_update",
            "post_id": post_id,
            "is_private": new_status,
            "user_id": user_id,
        }
    )

    message = "Post changed to private" if new_status else "Post made public"
    return JSONResponse({"success": True, "message": message})


# Salvestab uue postituse andmebaasi.
# Uuendatud savedata endpoint anonüümse postitamise toega
@app.post("/savedata")
async def save_data(
    title: str = Form(...),
    userpost: str = Form(...),
    is_anonymous: bool = Form(False),  # Uus parameeter
    image: UploadFile = File(None),
    token: Optional[str] = Cookie(None),
):
    # kontrollime, kas kasutaja on sisseloginud
    username, _ = get_current_user(token)

    # Kui kasutaja pole sisseloginud, ei luba postitada
    if username == "anonymous":
        return JSONResponse({"error": "Must be logged in to post"}, status_code=401)

    # Saame kasutaja ID tokeni põhjal
    try:
        decoded = pyjwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        user_id = int(decoded.get("sub"))
    except (pyjwt.PyJWTError, ValueError, TypeError):
        return JSONResponse({"error": "Invalid authentication"}, status_code=401)

    post_id = str(uuid.uuid4())
    image_url = None

    if image and image.filename:
        try:
            image_url = await save_uploaded_image(image, post_id)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)

    # Määrame kuvatava nime - kas anonüümne või kasutajanimi
    display_name = "anonymous" if is_anonymous else username

    async with app.state.db.acquire() as connection:
        await connection.execute(
            """
            INSERT INTO kleddit.posts
            (id,
             nickname,
             title,
             user_post,
             image_url,
             upvotes,
             downvotes,
             is_anonymous,
             user_id)
            VALUES ($1, $2, $3, $4, $5, 0, 0, $6, $7)
            """,
            post_id,
            display_name,
            title,
            userpost,
            image_url,
            is_anonymous,
            user_id,
        )
    # For metrics: new post
    POST_COUNT.inc()

    await manager.broadcast(
        {
            "type": "new_post",
            "post": {
                "id": post_id,
                "nickname": display_name,
                "title": title,
                "user_post": userpost,
                "image_url": image_url,
                "upvotes": 0,
                "downvotes": 0,
                "is_anonymous": is_anonymous,
                "user_id": user_id,
            },
        }
    )

    return RedirectResponse("/posts", status_code=303)


# Uuendab postituse upvote-de/downvote-de arvu
@app.post("/vote/{post_id}/{vote_type}")
async def vote(post_id: str, vote_type: str, token: Optional[str] = Cookie(None)):
    username, _ = get_current_user(token)
    if username == "anonymous":
        return JSONResponse(
            {"error": "Authentication required to vote"}, status_code=401
        )

    if vote_type not in ["upvote", "downvote"]:
        return JSONResponse({"error": "Invalid vote_type"}, status_code=400)

    async with app.state.db.acquire() as connection:
        post = await connection.fetchrow(
            "SELECT id FROM kleddit.posts WHERE id = $1", post_id
        )
        if not post:
            return JSONResponse({"error": "Post not found"}, status_code=404)

        user = await connection.fetchrow(
            "SELECT id FROM kleddit.users WHERE username = $1", username
        )
        if not user:
            return JSONResponse({"error": "User not found"}, status_code=404)

        user_id = user["id"]

        existing_vote = await connection.fetchrow(
            """SELECT vote_type FROM kleddit.votes
            WHERE user_id = $1 AND post_id = $2""",
            user_id,
            post_id,
        )

        if existing_vote:
            if existing_vote["vote_type"] == vote_type:
                await connection.execute(
                    """DELETE FROM kleddit.votes
                    WHERE user_id = $1 AND post_id = $2""",
                    user_id,
                    post_id,
                )
            else:
                await connection.execute(
                    """UPDATE kleddit.votes
                    SET vote_type = $1, updated_at = NOW()
                    WHERE user_id = $2 AND post_id = $3""",
                    vote_type,
                    user_id,
                    post_id,
                )
        else:
            await connection.execute(
                """INSERT INTO kleddit.votes
                (user_id, post_id, vote_type) VALUES ($1, $2, $3)""",
                user_id,
                post_id,
                vote_type,
            )

        vote_counts = await connection.fetchrow(
            """
            SELECT
                COALESCE(
                    SUM(CASE WHEN vote_type = 'upvote' THEN 1 ELSE 0 END),
                    0
                ) as upvotes,
                COALESCE(
                    SUM(CASE WHEN vote_type = 'downvote' THEN 1 ELSE 0 END),
                    0
                ) as downvotes
            FROM kleddit.votes
            WHERE post_id = $1
            """,
            post_id,
        )

        await connection.execute(
            """UPDATE kleddit.posts
            SET upvotes = $1, downvotes = $2 WHERE id = $3""",
            vote_counts["upvotes"],
            vote_counts["downvotes"],
            post_id,
        )

        current_vote = await connection.fetchrow(
            """SELECT vote_type FROM kleddit.votes
            WHERE user_id = $1 AND post_id = $2""",
            user_id,
            post_id,
        )

    await manager.broadcast(
        {
            "type": "vote_update",
            "post_id": post_id,
            "upvotes": vote_counts["upvotes"],
            "downvotes": vote_counts["downvotes"],
        }
    )

    return JSONResponse(
        {
            "success": True,
            "upvotes": vote_counts["upvotes"],
            "downvotes": vote_counts["downvotes"],
            "user_vote": current_vote["vote_type"] if current_vote else None,
        }
    )


# Registreerib uue kasutajakonto.
@app.get("/signup")
async def signup_form(request: Request, token: Optional[str] = Cookie(None)):
    username, _ = get_current_user(token)
    user_authenticated = username != "anonymous"

    return templates.TemplateResponse(
        "signup.html",
        {
            "request": request,
            "user_authenticated": user_authenticated,
            "username": username,
        },
    )


@app.post("/signup")
async def signup(
    request: Request, username: str = Form(...), password: str = Form(...)
):
    async with app.state.db.acquire() as connection:
        existing = await connection.fetchrow(
            "SELECT * FROM kleddit.users WHERE username = $1", username
        )
    if existing:
        # Tagastame signup.html koos veateatega
        return templates.TemplateResponse(
            "signup.html",
            {
                "request": request,
                "error": "Username already taken",
                "username": username,
            },
            status_code=400,
        )
    # Kontrolli parooli nõudeid
    if (
        len(password) < 8
        or not any(c.isdigit() for c in password)
        or not any(c.isalpha() for c in password)
    ):
        return templates.TemplateResponse(
            "signup.html",
            {
                "request": request,
                "error": "Password must contain at least 8 characters, "
                "one letter, and one number",
                "username": username,
            },
            status_code=400,
        )

    # Räsi parool ja salvesta kasutaja
    hashed_pw = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    async with app.state.db.acquire() as connection:
        await connection.execute(
            "INSERT INTO kleddit.users (username, password_hash) VALUES ($1, $2)",
            username,
            hashed_pw,
        )
    # Metrics : new user registered
    USER_COUNT.inc()
    return RedirectResponse("/login", status_code=303)


@app.get("/login")
async def login_form(request: Request, token: Optional[str] = Cookie(None)):
    username, _ = get_current_user(token)
    user_authenticated = username != "anonymous"

    return templates.TemplateResponse(
        "login.html",
        {
            "request": request,
            "user_authenticated": user_authenticated,
            "username": username,
        },
    )


#    Autendib kasutaja ja loob JWT tokenid, lühiajalise ja pikaajalise
#    Refresh token salvestatakse andmebaasi turvalisuse tagamiseks.
@app.post("/login")
async def login(request: Request, username: str = Form(...), password: str = Form(...)):
    async with app.state.db.acquire() as connection:
        user = await connection.fetchrow(
            "SELECT * FROM kleddit.users WHERE username = $1", username
        )

    if not user or not bcrypt.checkpw(
        password.encode(), user["password_hash"].encode()
    ):
        # Tagastame login.html koos veateatega
        return templates.TemplateResponse(
            "login.html",
            {
                "request": request,
                "error": "Wrong password or username",
                "user_authenticated": False,
                "username": "anonymous",
            },
            status_code=401,
        )

    # Loome mõlemad tokenid
    access_token = create_access_token(user["id"], user["username"])
    refresh_token = create_refresh_token()

    # Salvestame refresh tokeni andmebaasi
    await save_refresh_token(user["id"], refresh_token)

    response = RedirectResponse("/posts", status_code=303)

    # Seadistame mõlemad cookied
    response.set_cookie(
        "token",
        access_token,
        httponly=True,
        max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        secure=True,
        samesite="lax",
    )
    response.set_cookie(
        "refresh_token",
        refresh_token,
        httponly=True,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        secure=True,
        samesite="lax",
    )

    return response


# Logib kasutaja välja kustutades refresh tokeni andmebaasist ja tühjendades küpsised.
@app.get("/logout")
async def logout(refresh_token: Optional[str] = Cookie(None)):
    # Kustutame refresh tokeni andmebaasist
    if refresh_token:
        await delete_refresh_token(refresh_token)

    response = RedirectResponse("/")
    response.delete_cookie("token")
    response.delete_cookie("refresh_token")
    return response


# Password change page (GET)
@app.get("/changepw")
async def change_password_form(
    request: Request,
    token: Optional[str] = Cookie(None),
    refresh_token: Optional[str] = Cookie(None),
):
    """Displays the password change form - only accessible to logged-in users"""
    username, token_valid = get_current_user(token)

    # Kui token on aegunud, proovime refresh_tokeniga uut access tokenit
    if not token_valid and refresh_token:
        user_id_from_refresh = await verify_refresh_token(refresh_token)
        if user_id_from_refresh:
            async with app.state.db.acquire() as connection:
                user_row = await connection.fetchrow(
                    "SELECT username FROM kleddit.users WHERE id = $1",
                    user_id_from_refresh,
                )
            if user_row:
                username = user_row["username"]
                new_token = create_access_token(user_id_from_refresh, username)
                response = templates.TemplateResponse(
                    "changepw.html",
                    {
                        "request": request,
                        "user_authenticated": True,
                        "username": username,
                    },
                )
                # Uuendame access token cookie
                response.set_cookie(
                    "token",
                    new_token,
                    httponly=True,
                    max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
                    secure=True,
                    samesite="lax",
                )
                return response

    # Kui pole kehtivat tokenit ega refresh_tokenit
    if username == "anonymous" or not token_valid:
        return RedirectResponse("/login", status_code=303)

    return templates.TemplateResponse(
        "changepw.html",
        {
            "request": request,
            "user_authenticated": True,
            "username": username,
        },
    )


# Password change submission (POST)
# pylint: disable=too-many-arguments, too-many-positional-arguments
@app.post("/changepw")
async def change_password(
    request: Request,
    current_password: str = Form(...),
    new_password: str = Form(...),
    confirm_password: str = Form(...),
    token: Optional[str] = Cookie(None),
    refresh_token: Optional[str] = Cookie(None),
):
    """Processes the password change request"""
    username, token_valid = get_current_user(token)

    # Kui access token on aegunud, proovime uuendada refresh_tokeniga
    if not token_valid and refresh_token:
        user_id_from_refresh = await verify_refresh_token(refresh_token)
        if user_id_from_refresh:
            async with app.state.db.acquire() as connection:
                user_row = await connection.fetchrow(
                    "SELECT username FROM kleddit.users WHERE id = $1",
                    user_id_from_refresh,
                )
            if user_row:
                username = user_row["username"]
                token = create_access_token(user_id_from_refresh, username)

                # Uuendame küpsise uue access tokeniga
                response = RedirectResponse("/changepw", status_code=303)
                response.set_cookie(
                    "token",
                    token,
                    httponly=True,
                    max_age=ACCESS_TOKEN_EXPIRE_MINUTES * 60,
                    secure=True,
                    samesite="lax",
                )
                return response

    # Kui kasutaja pole sisselogitud või token ei kehti
    if username == "anonymous" or not token_valid:
        return RedirectResponse("/login", status_code=303)

    # Kontroll, kas uued paroolid ühtivad
    if new_password != confirm_password:
        return templates.TemplateResponse(
            "changepw.html",
            {
                "request": request,
                "error": "New passwords do not match",
                "user_authenticated": True,
                "username": username,
            },
            status_code=400,
        )

    # Kontrollime uue parooli tugevust
    if (
        len(new_password) < 8
        or not any(c.isdigit() for c in new_password)
        or not any(c.isalpha() for c in new_password)
    ):
        return templates.TemplateResponse(
            "changepw.html",
            {
                "request": request,
                "error": "Password must contain at least 8 characters, "
                "one letter, and one number",
                "user_authenticated": True,
                "username": username,
            },
            status_code=400,
        )

    # Kontrollime vana parooli õigsust
    async with app.state.db.acquire() as connection:
        user = await connection.fetchrow(
            "SELECT id, password_hash FROM kleddit.users WHERE username = $1", username
        )

        if not user or not bcrypt.checkpw(
            current_password.encode(), user["password_hash"].encode()
        ):
            return templates.TemplateResponse(
                "changepw.html",
                {
                    "request": request,
                    "error": "Current password is incorrect",
                    "user_authenticated": True,
                    "username": username,
                },
                status_code=401,
            )

        # Uuendame parooli
        new_hashed_pw = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
        await connection.execute(
            "UPDATE kleddit.users SET password_hash = $1 WHERE id = $2",
            new_hashed_pw,
            user["id"],
        )

    # Edukas muutmine
    return templates.TemplateResponse(
        "changepw.html",
        {
            "request": request,
            "success": "Password changed successfully!",
            "user_authenticated": True,
            "username": username,
        },
    )


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    try:
        async with app.state.db.acquire() as conn:
            await conn.fetchval("SELECT 1")
        return {"status": "ok"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="not ready") from exc


@app.get("/metrics")
async def metrics():
    """Expose Prometheus metrics endpoint"""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    method = request.method
    endpoint = request.url.path

    # Skip tracking /metrics endpoint to avoid recursion and reduce noise
    # (Prometheus scrapes frequently, which would inflate request counts)
    skip_tracking = endpoint == "/metrics"

    start = time.time()

    try:
        response = await call_next(request)
    except Exception:
        if not skip_tracking:
            ERROR_COUNT.labels(method=method, endpoint=endpoint).inc()
        raise

    if not skip_tracking:
        REQUEST_COUNT.labels(method=method, endpoint=endpoint).inc()
        duration = time.time() - start
        REQUEST_LATENCY.labels(method=method, endpoint=endpoint).observe(duration)
    else:
        print(f"[METRICS] {method} {endpoint} - Status: {response.status_code}")

    return response
