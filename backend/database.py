"""Dostęp do bazy PostgreSQL: konta, sesje, profile i ulubione trasy."""
import json
import logging
import os

import psycopg2
from dotenv import load_dotenv
from psycopg2.extras import Json
from werkzeug.security import check_password_hash, generate_password_hash

load_dotenv()

logger = logging.getLogger(__name__)

SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS users (
        id SERIAL PRIMARY KEY,
        name VARCHAR(255) NOT NULL,
        email VARCHAR(255) UNIQUE NOT NULL,
        password_hash VARCHAR(255) NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS user_profiles (
        user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
        experience_level VARCHAR(100),
        prefer_shelters BOOLEAN NOT NULL DEFAULT FALSE,
        custom_limits JSONB,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS favorite_routes (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        route_name VARCHAR(255) NOT NULL,
        start_point_name VARCHAR(255),
        end_point_name VARCHAR(255),
        distance_km DOUBLE PRECISION,
        time_min INTEGER,
        elevation_gain_m INTEGER,
        criterion VARCHAR(100),
        path TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS auth_sessions (
        token_hash CHAR(64) PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        csrf_token TEXT NOT NULL,
        expires_at TIMESTAMPTZ NOT NULL
    );
    """,
)


def get_connection():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("Brak DATABASE_URL w pliku .env")
    return psycopg2.connect(database_url)


def init_database():
    """Tworzy brakujące tabele; istniejących tabel i danych nie zmienia."""
    with get_connection() as connection:
        with connection.cursor() as cursor:
            for statement in SCHEMA:
                cursor.execute(statement)
    logger.info("Schemat bazy danych sprawdzony.")


def create_user(name, email, password):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO users (name, email, password_hash)
                    VALUES (%s, %s, %s)
                    RETURNING id;
                    """,
                    (name, email, generate_password_hash(password)),
                )
                user_id = cursor.fetchone()[0]

        return {"success": True, "user_id": user_id}
    except psycopg2.errors.UniqueViolation:
        return {"success": False, "message": "Użytkownik z takim adresem email już istnieje."}
    except Exception:
        logger.exception("Nie udało się utworzyć konta")
        return {"success": False, "message": "Nie udało się utworzyć konta. Spróbuj ponownie."}


def verify_user(email, password):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT id, name, email, password_hash FROM users WHERE email = %s;",
                    (email,),
                )
                user = cursor.fetchone()

        if user is None:
            return {"success": False, "message": "Nieprawidłowy email lub hasło."}

        user_id, name, email, password_hash = user
        if not check_password_hash(password_hash, password):
            return {"success": False, "message": "Nieprawidłowy email lub hasło."}

        return {"success": True, "user": {"id": user_id, "name": name, "email": email}}
    except Exception:
        logger.exception("Nie udało się zweryfikować logowania")
        return {"success": False, "message": "Nie udało się zalogować. Spróbuj ponownie."}


def add_favorite_route(
    user_id,
    route_name,
    start_point_name,
    end_point_name,
    distance_km,
    time_min,
    elevation_gain_m,
    criterion,
    path,
):
    try:
        path_value = json.dumps(path, ensure_ascii=False) if isinstance(path, (list, dict)) else path

        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO favorite_routes (
                        user_id, route_name, start_point_name, end_point_name,
                        distance_km, time_min, elevation_gain_m, criterion, path
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        user_id, route_name, start_point_name, end_point_name,
                        distance_km, time_min, elevation_gain_m, criterion, path_value,
                    ),
                )
                favorite_id = cursor.fetchone()[0]

        return {
            "success": True,
            "favorite_id": favorite_id,
            "message": "Trasa została dodana do ulubionych.",
        }
    except Exception:
        logger.exception("Nie udało się zapisać ulubionej trasy")
        return {"success": False, "message": "Nie udało się zapisać trasy. Spróbuj ponownie."}


def get_favorite_routes(user_id):
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, route_name, start_point_name, end_point_name,
                           distance_km, time_min, elevation_gain_m, criterion, path, created_at
                    FROM favorite_routes
                    WHERE user_id = %s
                    ORDER BY created_at DESC;
                    """,
                    (user_id,),
                )
                rows = cursor.fetchall()

        favorites = [
            {
                "id": row[0],
                "route_name": row[1],
                "start_point_name": row[2],
                "end_point_name": row[3],
                "distance_km": row[4],
                "time_min": row[5],
                "elevation_gain_m": row[6],
                "criterion": row[7],
                "path": row[8],
                "created_at": str(row[9]),
            }
            for row in rows
        ]

        return {"success": True, "favorites": favorites}
    except Exception:
        logger.exception("Nie udało się pobrać ulubionych tras")
        return {"success": False, "message": "Nie udało się pobrać ulubionych tras. Spróbuj ponownie."}


def delete_favorite_route(user_id, favorite_id):
    """Usuwa zapis tylko wtedy, gdy należy do wskazanego użytkownika."""
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "DELETE FROM favorite_routes WHERE id = %s AND user_id = %s;",
                (favorite_id, user_id),
            )
            return cursor.rowcount == 1


def get_user_profile(user_id):
    """Odczytuje ustawienia personalizacji; brak profilu daje ustawienia domyślne."""
    empty_profile = {
        "user_id": user_id,
        "experience_level": "",
        "prefer_shelters": False,
        "custom_limits": {},
    }
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT user_id, experience_level, prefer_shelters, custom_limits
                    FROM user_profiles
                    WHERE user_id = %s;
                    """,
                    (user_id,),
                )
                profile = cursor.fetchone()
    except Exception:
        logger.exception("Nie udało się pobrać profilu użytkownika %s", user_id)
        return empty_profile

    if profile is None:
        return empty_profile

    return {
        "user_id": profile[0],
        "experience_level": profile[1] or "",
        "prefer_shelters": bool(profile[2]),
        "custom_limits": profile[3] or {},
    }


def update_user_profile(user_id, experience_level, prefer_shelters=False, custom_limits=None):
    """Zapisuje ustawienia personalizacji.

    ``custom_limits=None`` zachowuje zapisane wcześniej limity, a pusty słownik je czyści.
    """
    try:
        with get_connection() as connection:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO user_profiles (
                        user_id, experience_level, prefer_shelters, custom_limits, updated_at
                    )
                    VALUES (%s, %s, %s, %s, CURRENT_TIMESTAMP)
                    ON CONFLICT (user_id) DO UPDATE SET
                        experience_level = EXCLUDED.experience_level,
                        prefer_shelters = EXCLUDED.prefer_shelters,
                        custom_limits = COALESCE(EXCLUDED.custom_limits, user_profiles.custom_limits),
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (
                        user_id,
                        experience_level,
                        bool(prefer_shelters),
                        Json(custom_limits) if custom_limits is not None else None,
                    ),
                )
    except Exception:
        logger.exception("Nie udało się zapisać profilu użytkownika %s", user_id)
        return {"success": False, "message": "Nie udało się zapisać profilu. Spróbuj ponownie."}

    return {"success": True, "message": "Profil użytkownika został zapisany."}


def store_auth_session(token_hash, user_id, csrf_token, expires_at):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM auth_sessions WHERE expires_at <= CURRENT_TIMESTAMP")
            cursor.execute(
                "INSERT INTO auth_sessions (token_hash, user_id, csrf_token, expires_at) "
                "VALUES (%s, %s, %s, %s)",
                (token_hash, user_id, csrf_token, expires_at),
            )


def find_auth_session(token_hash):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT u.id, u.name, u.email, s.csrf_token
                FROM auth_sessions s JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = %s AND s.expires_at > CURRENT_TIMESTAMP
                """,
                (token_hash,),
            )
            row = cursor.fetchone()

    if row is None:
        return None

    user_id, name, email, csrf_token = row
    return {"user": {"id": user_id, "name": name, "email": email}, "csrf_token": csrf_token}


def delete_auth_session(token_hash):
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM auth_sessions WHERE token_hash = %s", (token_hash,))
