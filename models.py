import os
import sqlite3

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "pricepulse.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS categories (
            category_id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL
        );

        CREATE TABLE IF NOT EXISTS price_entries (
            entry_id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            category_id INTEGER NOT NULL,
            product_name TEXT NOT NULL,
            store_name TEXT NOT NULL,
            city TEXT NOT NULL,
            price REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'EUR',
            recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
            FOREIGN KEY (category_id) REFERENCES categories(category_id)
        );

        CREATE TABLE IF NOT EXISTS comments (
            comment_id INTEGER PRIMARY KEY AUTOINCREMENT,
            entry_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (entry_id) REFERENCES price_entries(entry_id) ON DELETE CASCADE,
            FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
        );
    """)
    for cat in ("Groceries", "Coffee & Dining", "Rent & Utilities", "Transport"):
        conn.execute("INSERT OR IGNORE INTO categories (name) VALUES (?)", (cat,))
    conn.commit()
    conn.close()


class UserRepository:
    @staticmethod
    def create(username, email, password_hash, salt, role="user"):
        conn = get_db()
        try:
            cursor = conn.execute(
                "INSERT INTO users (username, email, password_hash, salt, role) VALUES (?, ?, ?, ?, ?)",
                (username, email, password_hash, salt, role),
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()

    @staticmethod
    def get_by_username(username):
        conn = get_db()
        try:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def get_public_by_id(user_id):
        conn = get_db()
        try:
            row = conn.execute(
                "SELECT user_id, username, email, role, created_at FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


class CategoryRepository:
    @staticmethod
    def get_all():
        conn = get_db()
        try:
            rows = conn.execute(
                "SELECT category_id, name FROM categories ORDER BY category_id ASC"
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    @staticmethod
    def get_by_id(category_id):
        conn = get_db()
        try:
            row = conn.execute(
                "SELECT category_id, name FROM categories WHERE category_id = ?",
                (category_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()


class PriceEntryRepository:
    @staticmethod
    def get_all(category_id=None, city=None, store=None, search=None):
        query = """
            SELECT
                p.entry_id, p.user_id, u.username,
                p.category_id, c.name AS category_name,
                p.product_name, p.store_name, p.city,
                p.price, p.currency, p.recorded_at
            FROM price_entries p
            JOIN users u ON p.user_id = u.user_id
            JOIN categories c ON p.category_id = c.category_id
            WHERE 1=1
        """
        params = []

        if category_id is not None:
            query += " AND p.category_id = ?"
            params.append(category_id)
        if city:
            query += " AND LOWER(p.city) LIKE LOWER(?)"
            params.append(f"%{city}%")
        if store:
            query += " AND LOWER(p.store_name) LIKE LOWER(?)"
            params.append(f"%{store}%")
        if search:
            query += " AND LOWER(p.product_name) LIKE LOWER(?)"
            params.append(f"%{search}%")

        query += " ORDER BY p.recorded_at DESC, p.entry_id DESC"

        conn = get_db()
        try:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    @staticmethod
    def get_by_id(entry_id):
        conn = get_db()
        try:
            row = conn.execute(
                """
                SELECT
                    p.entry_id, p.user_id, u.username,
                    p.category_id, c.name AS category_name,
                    p.product_name, p.store_name, p.city,
                    p.price, p.currency, p.recorded_at
                FROM price_entries p
                JOIN users u ON p.user_id = u.user_id
                JOIN categories c ON p.category_id = c.category_id
                WHERE p.entry_id = ?
                """,
                (entry_id,),
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def create(user_id, category_id, product_name, store_name, city, price, currency="EUR"):
        conn = get_db()
        try:
            cursor = conn.execute(
                """
                INSERT INTO price_entries
                    (user_id, category_id, product_name, store_name, city, price, currency)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, category_id, product_name, store_name, city, price, currency),
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()

    @staticmethod
    def update(entry_id, category_id, product_name, store_name, city, price, currency="EUR"):
        conn = get_db()
        try:
            conn.execute(
                """
                UPDATE price_entries
                SET category_id = ?, product_name = ?, store_name = ?,
                    city = ?, price = ?, currency = ?
                WHERE entry_id = ?
                """,
                (category_id, product_name, store_name, city, price, currency, entry_id),
            )
            conn.commit()
        finally:
            conn.close()

    @staticmethod
    def delete(entry_id):
        conn = get_db()
        try:
            conn.execute("DELETE FROM price_entries WHERE entry_id = ?", (entry_id,))
            conn.commit()
        finally:
            conn.close()


class CommentRepository:
    @staticmethod
    def get_by_entry(entry_id):
        conn = get_db()
        try:
            rows = conn.execute(
                """
                SELECT cm.comment_id, cm.entry_id, cm.user_id, u.username, cm.content, cm.created_at
                FROM comments cm
                JOIN users u ON cm.user_id = u.user_id
                WHERE cm.entry_id = ?
                ORDER BY cm.created_at ASC, cm.comment_id ASC
                """,
                (entry_id,),
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    @staticmethod
    def get_by_id(comment_id):
        conn = get_db()
        try:
            row = conn.execute(
                "SELECT * FROM comments WHERE comment_id = ?", (comment_id,)
            ).fetchone()
            return dict(row) if row else None
        finally:
            conn.close()

    @staticmethod
    def create(entry_id, user_id, content):
        conn = get_db()
        try:
            cursor = conn.execute(
                "INSERT INTO comments (entry_id, user_id, content) VALUES (?, ?, ?)",
                (entry_id, user_id, content),
            )
            conn.commit()
            return cursor.lastrowid
        finally:
            conn.close()

    @staticmethod
    def delete(comment_id):
        conn = get_db()
        try:
            conn.execute("DELETE FROM comments WHERE comment_id = ?", (comment_id,))
            conn.commit()
        finally:
            conn.close()


class AnalyticsRepository:
    @staticmethod
    def get_summary(city=None, category_id=None):
        query = """
            SELECT
                c.category_id,
                c.name AS category_name,
                p.city,
                COUNT(p.entry_id) AS entry_count,
                ROUND(AVG(p.price), 2) AS avg_price,
                ROUND(MIN(p.price), 2) AS min_price,
                ROUND(MAX(p.price), 2) AS max_price
            FROM price_entries p
            JOIN categories c ON p.category_id = c.category_id
            WHERE 1=1
        """
        params = []

        if city:
            query += " AND LOWER(p.city) LIKE LOWER(?)"
            params.append(f"%{city}%")
        if category_id is not None:
            query += " AND p.category_id = ?"
            params.append(category_id)

        query += " GROUP BY c.category_id, c.name, p.city ORDER BY c.category_id ASC, p.city ASC"

        conn = get_db()
        try:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()