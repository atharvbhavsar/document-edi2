-- ===============================================
-- USERS TABLE FOR AUTHENTICATION
-- ===============================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE IF NOT EXISTS users (
  id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  email TEXT UNIQUE NOT NULL,
  password_hash TEXT NOT NULL,
  name TEXT,
  provider VARCHAR(20) DEFAULT 'local',
  oauth_provider TEXT,
  oauth_id TEXT,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS users_email_idx ON users(email);
CREATE INDEX IF NOT EXISTS users_oauth_idx ON users(oauth_provider, oauth_id);

-- ===============================================
-- VALIDATE USER LOGIN FUNCTION
-- ===============================================

CREATE OR REPLACE FUNCTION validate_user_login(
  p_email TEXT,
  p_password TEXT
) RETURNS TABLE (
  id UUID,
  email TEXT,
  name TEXT,
  password_hash TEXT,
  provider VARCHAR(20)
)
LANGUAGE plpgsql
SECURITY DEFINER
AS $$
BEGIN
  RETURN QUERY
  SELECT
    u.id,
    u.email,
    u.name,
    u.password_hash,
    u.provider
  FROM users u
  WHERE u.email = p_email
    AND u.provider = 'local'
    AND verify_password(p_password, u.password_hash);
END;
$$;

-- ===============================================
-- HASH PASSWORD FUNCTION
-- ===============================================

CREATE OR REPLACE FUNCTION hash_password(p_password TEXT)
RETURNS TEXT AS $$
DECLARE
  salt TEXT := encode(gen_random_bytes(16), 'hex');
  hash TEXT;
BEGIN
  hash := encode(digest((p_password || salt), 'sha256'), 'hex');
  RETURN salt || ':' || hash;
END;
$$ LANGUAGE plpgsql;

-- ===============================================
-- VERIFY PASSWORD FUNCTION
-- ===============================================

CREATE OR REPLACE FUNCTION verify_password(p_password TEXT, p_stored_hash TEXT)
RETURNS BOOLEAN AS $$
DECLARE
  parts TEXT[];
  salt TEXT;
  hash TEXT;
BEGIN
  parts := string_to_array(p_stored_hash, ':');
  IF array_length(parts, 1) != 2 THEN
    RETURN FALSE;
  END if;
  salt := parts[1];
  hash := parts[2];
  RETURN encode(digest((p_password || salt), 'sha256'), 'hex') = hash;
END;
$$ LANGUAGE plpgsql;

-- ===============================================
-- REGISTER NEW USER FUNCTION
-- ===============================================

CREATE OR REPLACE FUNCTION register_user(
  p_email TEXT,
  p_password TEXT,
  p_name TEXT DEFAULT NULL
) RETURNS TABLE (
  id UUID,
  email TEXT,
  name TEXT
)
LANGUAGE plpgsql
AS $$
DECLARE
  new_id UUID;
  v_email TEXT;
  v_name TEXT;
BEGIN
  -- Check if email exists
  IF EXISTS (SELECT 1 FROM users WHERE email = p_email AND provider = 'local') THEN
    RAISE EXCEPTION 'Email already registered';
  END IF;

  new_id := gen_random_uuid();

  INSERT INTO users (id, email, password_hash, name, provider)
  VALUES (new_id, p_email, hash_password(p_password), p_name, 'local')
  RETURNING id, email, name INTO new_id, v_email, v_name;

  RETURN QUERY SELECT new_id, v_email, v_name;
END;
$$;