-- Loome kasutaja (kui pole olemas)
-- NOTE: For Kubernetes deployments, the password should come from the postgres-secret Secret
-- For local development, set POSTGRES_DB_PASSWORD environment variable
-- This file is kept for local development reference only
DO $do$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'kleddit_user') THEN
     -- Password should be set via environment variable or Secret, not hardcoded
     -- For local dev, you can set it here
     CREATE USER kleddit_user WITH PASSWORD 'testparool123';
  END IF;
END
$do$;

-- Kui andmebaas juba eksisteerib, kustutame selle
DROP DATABASE IF EXISTS kleddit_db;

-- Loome andmebaasi ja anname omanikuks kleddit_user
CREATE DATABASE kleddit_db OWNER kleddit_user;

-- Ühendume vastloodud andmebaasi
\connect kleddit_db

-- Loome skeemi ja anname õigused
CREATE SCHEMA IF NOT EXISTS kleddit AUTHORIZATION kleddit_user;

-- Anname kõik õigused skeemile
GRANT ALL PRIVILEGES ON SCHEMA kleddit TO kleddit_user;

-- Loome users tabeli ENNE posts tabelit (kuna posts viitab usersile)
CREATE TABLE IF NOT EXISTS kleddit.users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Loome posts tabeli koos uute veergudega
CREATE TABLE IF NOT EXISTS kleddit.posts (
    id UUID PRIMARY KEY,
    nickname TEXT NOT NULL,
    title TEXT NOT NULL,
    user_post TEXT NOT NULL,
    image_url TEXT,
    upvotes INTEGER DEFAULT 0,
    downvotes INTEGER DEFAULT 0,
    is_anonymous BOOLEAN DEFAULT FALSE,
    is_private BOOLEAN DEFAULT FALSE,
    user_id INTEGER REFERENCES kleddit.users(id) ON DELETE SET NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Loome refresh_tokens tabeli
CREATE TABLE IF NOT EXISTS kleddit.refresh_tokens (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES kleddit.users(id) ON DELETE CASCADE,
    token TEXT UNIQUE NOT NULL,
    expires_at TIMESTAMP NOT NULL,
    created_at TIMESTAMP DEFAULT NOW()
);

-- Loome votes tabeli hääletuste jälgimiseks
CREATE TABLE IF NOT EXISTS kleddit.votes (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES kleddit.users(id) ON DELETE CASCADE,
    post_id UUID NOT NULL REFERENCES kleddit.posts(id) ON DELETE CASCADE,
    vote_type VARCHAR(10) NOT NULL CHECK (vote_type IN ('upvote', 'downvote')),
    created_at TIMESTAMP DEFAULT NOW(),
    updated_at TIMESTAMP DEFAULT NOW(),
    UNIQUE(user_id, post_id) -- Igal kasutajal võib olla ainult üks hääl postituse kohta
);

-- Loome indeksid parema jõudluse jaoks
CREATE INDEX IF NOT EXISTS idx_posts_user_id_private ON kleddit.posts(user_id, is_private);
CREATE INDEX IF NOT EXISTS idx_posts_created_at ON kleddit.posts(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_token ON kleddit.refresh_tokens(token);
CREATE INDEX IF NOT EXISTS idx_refresh_tokens_expires ON kleddit.refresh_tokens(expires_at);
CREATE INDEX IF NOT EXISTS idx_votes_post_id ON kleddit.votes(post_id);
CREATE INDEX IF NOT EXISTS idx_votes_user_id ON kleddit.votes(user_id);

-- Anname kõik õigused kleddit_user kasutajale kõigi tabelite suhtes
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA kleddit TO kleddit_user;

-- Anname õigused ka sequence'dele (vajalik SERIAL välja jaoks)
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA kleddit TO kleddit_user;
