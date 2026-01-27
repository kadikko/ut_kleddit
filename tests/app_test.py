from types import SimpleNamespace
from datetime import datetime
import pytest
import bcrypt
import jwt as pyjwt
from httpx import AsyncClient, ASGITransport


import main


# Fake database to facilitate connections
@pytest.fixture(autouse=True)
def test_database():
    class TestConnection:
        def __init__(self, parent):
            self.parent = parent

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            pass

        async def fetch(self, query, *args):
            if "FROM kleddit.posts" in query:
                return list(self.parent.posts.values())
            if "FROM kleddit.votes" in query:
                return list(self.parent.votes.values())
            return []

        async def fetchrow(self, query, *args):
            if "FROM kleddit.users WHERE username" in query:
                username = args[0]
                return self.parent.users.get(username)

            if "SELECT username FROM kleddit.users WHERE id" in query:
                user_id = args[0]
                for user in self.parent.users.values():
                    if user["id"] == user_id:
                        return {"username": user["username"]}
                return None

            if "FROM kleddit.posts WHERE id = $1" in query:
                post_id = args[0]
                return self.parent.posts.get(post_id)

            if "FROM kleddit.refresh_tokens WHERE token" in query:
                token = args[0]
                return self.parent.refresh_tokens.get(token)
            if "SUM(CASE WHEN vote_type = 'upvote'" in query:
                post_id = args[0]
                post = self.parent.posts.get(post_id)
                return {
                    "upvotes": post.get("upvotes", 0),
                    "downvotes": post.get("downvotes", 0),
                }

            return None

        async def execute(self, query, *args):
            if "INSERT INTO kleddit.users" in query:
                username, password_hash = args
                self.parent.user_counter += 1
                self.parent.users[username] = {
                    "id": self.parent.user_counter,
                    "username": username,
                    "password_hash": password_hash,
                }
                return "OK"

            if "UPDATE kleddit.users SET password_hash" in query:
                new_pw_hash, user_id = args
                for user in self.parent.users.values():
                    if user["id"] == user_id:
                        user["password_hash"] = new_pw_hash
                return "OK"

            if "INSERT INTO kleddit.posts" in query:
                post_details = args[:7]
                post_id, nickname, title, user_post, image_url, is_anon, user_id = (
                    post_details + (None,) * (7 - len(post_details))
                )
                self.parent.posts[post_id] = {
                    "id": post_id,
                    "nickname": nickname,
                    "title": title,
                    "user_post": user_post,
                    "image_url": image_url,
                    "upvotes": 0,
                    "downvotes": 0,
                    "is_anonymous": is_anon,
                    "is_private": False,
                    "user_id": user_id,
                    "created_at": datetime.utcnow().isoformat(),
                }
                return "OK"

            if "INSERT INTO kleddit.refresh_tokens" in query:
                user_id, token, expires_at = args
                self.parent.refresh_tokens[token] = {
                    "user_id": user_id,
                    "expires_at": expires_at,
                }
                return "OK"
            return "OK"

    class TestDB:
        def __init__(self):
            self.user_counter = 1
            self.users = {
                "testopesto": {
                    "id": 1,
                    "username": "testopesto",
                    "password_hash": bcrypt.hashpw(
                        "oldpassword123".encode(), bcrypt.gensalt()
                    ).decode(),
                }
            }
            self.posts = {
                "post1": {
                    "id": "post1",
                    "nickname": "testopesto",
                    "title": "Test postidus",
                    "user_post": "Das a fake post",
                    "image_url": None,
                    "upvotes": 5,
                    "downvotes": 1,
                    "is_anonymous": False,
                    "is_private": False,
                    "user_id": 1,
                    "created_at": "2024-10-23T12:00:00",
                }
            }
            self.votes = {}
            self.refresh_tokens = {}

        def acquire(self):
            return TestConnection(self)

    db = TestDB()
    main.app.state.db = db
    return db


@pytest.mark.asyncio
async def test_homepage():
    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/")
    assert response.status_code == 200
    assert "Welcome to Kleddit" in response.text


@pytest.mark.asyncio
async def signup_and_login(monkeypatch):
    async def test_exec():
        return "OK"

    async def test_getrow():
        return None

    test_connection = SimpleNamespace(execute=test_exec, fetchrow=test_getrow)
    monkeypatch.setattr(
        main.app.state, "db", SimpleNamespace(acquire=lambda: test_connection)
    )

    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/signup", data={"username": "polt1", "password": "passib123"}
        )
        assert resp.status_code in (200, 303)

        monkeypatch.setattr(main.bcrypt, "checkpw", lambda p, h: True)
        monkeypatch.setattr(main.bcrypt, "hashpw", lambda p, s: b"fakehash")
        resp = await client.post(
            "/login", data={"username": "polt1", "password": "passib123"}
        )
        assert resp.status_code in (200, 303)
        assert "set-cookie" in resp.headers


@pytest.mark.asyncio
async def test_postlist_authenticated():
    token = main.create_access_token(1, "testopesto")
    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/posts", cookies={"token": token})
    assert resp.status_code == 200
    assert "Test postidus" in resp.text


@pytest.mark.asyncio
async def test_login_required():
    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/savedata", data={"title": "test", "userpost": "hello"}
        )
    assert resp.status_code == 401
    assert "Must be logged in" in resp.text


@pytest.mark.asyncio
async def test_voting():
    token = main.create_access_token(1, "testopesto")

    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/vote/post1/upvote", cookies={"token": token})
        assert resp.status_code == 200
        data = resp.json()
        assert "upvotes" in data and "downvotes" in data


@pytest.mark.asyncio
async def test_privacy_toggle():
    token = main.create_access_token(1, "testopesto")

    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/toggle_privacy/post1",
            cookies={"token": token},
            json={"is_private": True},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"]


@pytest.mark.asyncio
async def test_change_password_requires_login():
    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/changepw")
    assert resp.status_code in (200, 303)


@pytest.mark.asyncio
async def test_password_hash(test_database):
    password = "MySecure123"
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

    assert bcrypt.checkpw(password.encode(), hashed.encode())
    assert not bcrypt.checkpw("WrongPass!".encode(), hashed.encode())


@pytest.mark.asyncio
async def test_signup_user_hashed_password(test_database):
    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/signup",
            data={"username": "bombaclaat", "password": "Secret123"},
            follow_redirects=False,
        )

    assert resp.status_code == 303
    saved_user = test_database.users.get("bombaclaat")
    assert saved_user is not None
    assert bcrypt.checkpw("Secret123".encode(), saved_user["password_hash"].encode())


@pytest.mark.asyncio
async def test_change_password_success(test_database, monkeypatch):
    password = "OldPass123"
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    test_database.users["bob"] = {"id": 1, "username": "bob", "password_hash": hashed}

    monkeypatch.setattr(main, "get_current_user", lambda token: ("bob", True))

    token = pyjwt.encode({"sub": "1", "username": "bob"}, "secret", algorithm="HS256")

    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/changepw",
            cookies={"token": token},
            data={
                "current_password": "OldPass123",
                "new_password": "NewPass999",
                "confirm_password": "NewPass999",
            },
        )

    assert resp.status_code == 200
    assert "Password changed successfully" in resp.text

    new_hash = test_database.users["bob"]["password_hash"]
    assert bcrypt.checkpw("NewPass999".encode(), new_hash.encode())


@pytest.mark.asyncio
async def test_change_pw_wrong_current(test_database, monkeypatch):
    password = "OldPass123"
    hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()
    test_database.users["bob"] = {"id": 1, "username": "bob", "password_hash": hashed}

    monkeypatch.setattr(main, "get_current_user", lambda token: ("bob", True))
    token = pyjwt.encode({"sub": "1", "username": "bob"}, "secret", algorithm="HS256")

    transport = ASGITransport(app=main.app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/changepw",
            cookies={"token": token},
            data={
                "current_password": "WrongPass!",
                "new_password": "NewPass999",
                "confirm_password": "NewPass999",
            },
        )

    assert resp.status_code == 401
    assert "Current password is incorrect" in resp.text
