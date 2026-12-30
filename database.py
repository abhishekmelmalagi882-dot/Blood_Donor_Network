import sqlite3
from pathlib import Path
from constants import BLOOD_GROUPS, DEFAULT_ML_PER_UNIT

# Database file location
DB_NAME = Path(__file__).with_name("blood_donor.db")


# Connect to database with WAL mode & timeout for safe multi-device access
def get_connection():
    conn = sqlite3.connect(DB_NAME, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    try:
        conn.execute("PRAGMA journal_mode = WAL")
    except sqlite3.OperationalError:
        pass
    return conn


def ensure_blood_bank_inventory(conn, blood_bank_id: int):
    """Ensure all 8 blood group inventory rows exist for a blood bank."""
    for bg in BLOOD_GROUPS:
        conn.execute(
            """
            INSERT OR IGNORE INTO blood_bank_inventory
                (blood_bank_id, blood_group, units, volume_ml)
            VALUES (?, ?, 0, 0)
            """,
            (blood_bank_id, bg),
        )


# Create database tables and apply safe forward-only migrations
def init_db():
    conn = get_connection()

    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'donor',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS donors (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER UNIQUE,
            full_name TEXT NOT NULL,
            age INTEGER NOT NULL,
            gender TEXT,
            blood_group TEXT NOT NULL,
            mobile TEXT NOT NULL,
            state TEXT NOT NULL,
            district TEXT NOT NULL,
            area TEXT NOT NULL,
            last_donation_date TEXT,
            available INTEGER DEFAULT 1,
            consent INTEGER DEFAULT 0,
            last_confirmed_at TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS emergency_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            patient_name TEXT NOT NULL,
            blood_group TEXT NOT NULL,
            units INTEGER NOT NULL,
            hospital_name TEXT NOT NULL,
            hospital_location TEXT NOT NULL,
            contact_number TEXT NOT NULL,
            emergency_level TEXT NOT NULL,
            required_date TEXT NOT NULL,
            status TEXT DEFAULT 'Pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS emergency_request_responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id INTEGER NOT NULL,
            donor_id INTEGER NOT NULL,
            response_status TEXT NOT NULL DEFAULT 'Pending',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            responded_at TEXT,
            FOREIGN KEY (request_id)
                REFERENCES emergency_requests(id)
                ON DELETE CASCADE,
            FOREIGN KEY (donor_id)
                REFERENCES donors(id)
                ON DELETE CASCADE,
            UNIQUE (request_id, donor_id)
        );

        CREATE TABLE IF NOT EXISTS availability_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            donor_id INTEGER NOT NULL,
            confirmation_date TEXT DEFAULT CURRENT_TIMESTAMP,
            availability INTEGER NOT NULL,
            FOREIGN KEY (donor_id) REFERENCES donors(id)
        );

        CREATE TABLE IF NOT EXISTS medical_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            donor_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            file_type TEXT NOT NULL,
            file_data BLOB NOT NULL,
            uploaded_at TEXT DEFAULT CURRENT_TIMESTAMP,
            review_status TEXT DEFAULT 'Pending Review',
            reviewer_name TEXT,
            reviewer_organization TEXT,
            reviewed_at TEXT,
            review_notes TEXT,
            FOREIGN KEY (donor_id) REFERENCES donors(id)
        );

        CREATE TABLE IF NOT EXISTS blood_banks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            bank_type TEXT NOT NULL DEFAULT 'Government',
            district TEXT NOT NULL,
            area TEXT NOT NULL DEFAULT '',
            address TEXT NOT NULL DEFAULT '',
            contact_number TEXT NOT NULL,
            email TEXT,
            license_number TEXT,
            operating_hours TEXT DEFAULT '24x7',
            is_verified INTEGER NOT NULL DEFAULT 1,
            notes TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS blood_bank_inventory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            blood_bank_id INTEGER NOT NULL,
            blood_group TEXT NOT NULL,
            units INTEGER NOT NULL DEFAULT 0,
            volume_ml INTEGER NOT NULL DEFAULT 0,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (blood_bank_id)
                REFERENCES blood_banks(id)
                ON DELETE CASCADE,
            UNIQUE (blood_bank_id, blood_group)
        );

        CREATE TABLE IF NOT EXISTS donation_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            donor_id INTEGER,
            donor_name TEXT NOT NULL,
            blood_bank_id INTEGER,
            request_id INTEGER,
            blood_group TEXT NOT NULL,
            district TEXT NOT NULL,
            donation_date TEXT NOT NULL,
            volume_ml INTEGER NOT NULL,
            units REAL NOT NULL DEFAULT 1,
            component_type TEXT NOT NULL DEFAULT 'Whole Blood',
            location_notes TEXT,
            recorded_by TEXT DEFAULT 'Admin',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (donor_id)
                REFERENCES donors(id)
                ON DELETE SET NULL,
            FOREIGN KEY (blood_bank_id)
                REFERENCES blood_banks(id)
                ON DELETE SET NULL,
            FOREIGN KEY (request_id)
                REFERENCES emergency_requests(id)
                ON DELETE SET NULL
        );

        CREATE INDEX IF NOT EXISTS idx_donations_date
            ON donation_records(donation_date);
        CREATE INDEX IF NOT EXISTS idx_donations_district
            ON donation_records(district);
        CREATE INDEX IF NOT EXISTS idx_donations_blood_group
            ON donation_records(blood_group);
        CREATE INDEX IF NOT EXISTS idx_blood_banks_district
            ON blood_banks(district);
        CREATE INDEX IF NOT EXISTS idx_responses_request
            ON emergency_request_responses(request_id);
        CREATE INDEX IF NOT EXISTS idx_responses_donor
            ON emergency_request_responses(donor_id);
    """)

    # --- Safe column migrations for existing emergency_requests ---
    request_columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(emergency_requests)").fetchall()
    }

    if "hospital_district" not in request_columns:
        conn.execute(
            "ALTER TABLE emergency_requests ADD COLUMN hospital_district TEXT"
        )

    if "hospital_area" not in request_columns:
        conn.execute(
            "ALTER TABLE emergency_requests ADD COLUMN hospital_area TEXT"
        )

    if "assigned_blood_bank_id" not in request_columns:
        conn.execute(
            "ALTER TABLE emergency_requests ADD COLUMN assigned_blood_bank_id INTEGER"
        )

    if "coordination_status" not in request_columns:
        conn.execute(
            "ALTER TABLE emergency_requests ADD COLUMN coordination_status TEXT DEFAULT 'Not Assigned'"
        )

    if "coordination_notes" not in request_columns:
        conn.execute(
            "ALTER TABLE emergency_requests ADD COLUMN coordination_notes TEXT"
        )

    if "estimated_volume_ml" not in request_columns:
        conn.execute(
            "ALTER TABLE emergency_requests ADD COLUMN estimated_volume_ml INTEGER"
        )

    # Backfill estimated_volume_ml for older requests
    conn.execute(
        """
        UPDATE emergency_requests
        SET estimated_volume_ml = units * ?
        WHERE estimated_volume_ml IS NULL
        """,
        (DEFAULT_ML_PER_UNIT,),
    )

    # Backfill coordination_status for older requests
    conn.execute(
        """
        UPDATE emergency_requests
        SET coordination_status = 'Not Assigned'
        WHERE coordination_status IS NULL OR TRIM(coordination_status) = ''
        """
    )

    # --- Safe column migrations for emergency_request_responses ---
    response_columns = {
        row["name"]
        for row in conn.execute(
            "PRAGMA table_info(emergency_request_responses)"
        ).fetchall()
    }

    if "response_note" not in response_columns:
        conn.execute(
            "ALTER TABLE emergency_request_responses ADD COLUMN response_note TEXT"
        )

    if "updated_at" not in response_columns:
        conn.execute(
            "ALTER TABLE emergency_request_responses ADD COLUMN updated_at TEXT"
        )

    # --- Safe column migrations for donors ---
    donor_columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(donors)").fetchall()
    }

    if "needs_reconfirmation" not in donor_columns:
        conn.execute(
            """
            ALTER TABLE donors
            ADD COLUMN needs_reconfirmation INTEGER NOT NULL DEFAULT 0
            """
        )

    # Ensure every existing blood bank has all 8 inventory rows
    bank_ids = conn.execute("SELECT id FROM blood_banks").fetchall()
    for row in bank_ids:
        ensure_blood_bank_inventory(conn, row["id"])

    # Identify donors whose confirmation is older than 30 days
    conn.execute("""
        UPDATE donors
        SET needs_reconfirmation = 1,
            available = 0
        WHERE available = 1
        AND (
            last_confirmed_at IS NULL
            OR julianday(last_confirmed_at)
               < julianday('now', '-30 days')
        )
    """)

    conn.commit()
    conn.close()


if __name__ == "__main__":
    init_db()
    print("Database created and migrated successfully!")
    print("All database tables are ready.")
