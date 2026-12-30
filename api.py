import hashlib
import secrets
import hmac
import sqlite3
from datetime import datetime, date
from typing import Optional, Literal

from fastapi import FastAPI, Query, HTTPException, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from database import get_connection, init_db, ensure_blood_bank_inventory
from constants import (
    BLOOD_GROUPS,
    KARNATAKA_DISTRICTS,
    DEFAULT_ML_PER_UNIT,
    normalize_district,
    district_query_aliases,
    ml_to_litres,
)

init_db()

app = FastAPI(
    title="Community Blood Donor Network API",
    description="Backend API for the Blood Donor Network web and mobile application",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        salt,
        310000,
    )
    return salt.hex() + "$" + password_hash.hex()


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, original_hash = stored_hash.split("$")
        salt = bytes.fromhex(salt_hex)
        new_hash = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode(),
            salt,
            310000,
        )
        return hmac.compare_digest(new_hash.hex(), original_hash)
    except (ValueError, TypeError):
        return False


# --- Request models ---
class EmergencyRequest(BaseModel):
    patient_name: str = Field(min_length=2, max_length=100)
    blood_group: Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
    units: int = Field(ge=1, le=20)
    hospital_name: str = Field(min_length=2, max_length=150)
    hospital_district: str = Field(min_length=2, max_length=100)
    hospital_area: str = Field(min_length=2, max_length=150)
    contact_number: str = Field(pattern=r"^\d{10}$")
    emergency_level: Literal["Normal", "Urgent", "Critical"]
    required_date: date


class BloodBankCreate(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    bank_type: Literal[
        "Government", "Hospital-Based", "Charitable / Red Cross", "Private"
    ] = "Government"
    district: str = Field(min_length=2, max_length=100)
    area: str = Field(default="", max_length=150)
    address: str = Field(default="", max_length=300)
    contact_number: str = Field(pattern=r"^\d{10,12}$")
    email: Optional[str] = None
    license_number: Optional[str] = None
    operating_hours: str = "24x7"
    notes: Optional[str] = None


class DonationRecordCreate(BaseModel):
    donor_id: Optional[int] = None
    donor_name: str = Field(min_length=2, max_length=100)
    blood_bank_id: Optional[int] = None
    request_id: Optional[int] = None
    blood_group: Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
    district: str = Field(min_length=2, max_length=100)
    donation_date: date
    volume_ml: int = Field(ge=50, le=1000)
    units: float = Field(default=1.0, ge=0.1, le=5.0)
    component_type: str = "Whole Blood"
    location_notes: Optional[str] = None


class DonorResponseUpdate(BaseModel):
    donor_id: int
    response_status: Literal[
        "Pending", "Accepted", "Declined", "No Response", "Donated"
    ]
    response_note: Optional[str] = None


@app.get("/")
def home():
    return {
        "message": "Community Blood Donor Network API is running!",
        "version": "2.0.0",
    }


@app.get("/health")
def health_check():
    return {
        "status": "OK",
        "message": "Backend is working successfully",
    }


@app.get("/districts")
def get_karnataka_districts():
    return {
        "success": True,
        "state": "Karnataka",
        "count": len(KARNATAKA_DISTRICTS),
        "districts": KARNATAKA_DISTRICTS,
    }


# Retrieve available donors
@app.get("/donors")
def get_donors(
    blood_group: Optional[str] = Query(default=None),
    district: Optional[str] = Query(default=None),
):
    conn = get_connection()
    query = """
        SELECT
            id, full_name, age, gender, blood_group,
            state, district, area, last_donation_date, available
        FROM donors
        WHERE consent = 1
          AND available = 1
          AND needs_reconfirmation = 0
    """
    params = []

    if blood_group:
        query += " AND blood_group = ?"
        params.append(blood_group)

    if district:
        canon = normalize_district(district)
        aliases = district_query_aliases(canon)
        placeholders = ",".join("?" for _ in aliases)
        query += f" AND LOWER(TRIM(district)) IN ({placeholders})"
        params.extend(aliases)

    query += " ORDER BY full_name"

    try:
        donors = conn.execute(query, params).fetchall()
        return {
            "success": True,
            "total_donors": len(donors),
            "donors": [dict(donor) for donor in donors],
        }
    finally:
        conn.close()


# Submit emergency blood request
@app.post("/emergency-requests")
def create_emergency_request(request: EmergencyRequest):
    conn = get_connection()
    norm_district = normalize_district(request.hospital_district)
    estimated_ml = request.units * DEFAULT_ML_PER_UNIT

    try:
        cursor = conn.execute(
            """
            INSERT INTO emergency_requests (
                patient_name, blood_group, units, hospital_name,
                hospital_location, hospital_district, hospital_area,
                contact_number, emergency_level, required_date,
                estimated_volume_ml, coordination_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Not Assigned')
            """,
            (
                request.patient_name.strip(),
                request.blood_group,
                request.units,
                request.hospital_name.strip(),
                f"{request.hospital_area.strip()}, {norm_district}",
                norm_district,
                request.hospital_area.strip(),
                request.contact_number,
                request.emergency_level,
                request.required_date.isoformat(),
                estimated_ml,
            ),
        )
        conn.commit()
        return {
            "success": True,
            "message": "Emergency blood request submitted successfully",
            "request_id": cursor.lastrowid,
            "estimated_volume_ml": estimated_ml,
            "estimated_volume_l": ml_to_litres(estimated_ml),
        }
    except Exception:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to submit emergency request",
        )
    finally:
        conn.close()


@app.post("/register")
async def register_donor(
    full_name: str = Form(...),
    age: int = Form(...),
    gender: str = Form(...),
    blood_group: str = Form(...),
    mobile: str = Form(...),
    state: str = Form(...),
    district: str = Form(...),
    area: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    available: bool = Form(True),
    consent: bool = Form(...),
    last_donation_date: Optional[str] = Form(None),
    uploaded_doc: UploadFile = File(...),
):
    if not full_name.strip():
        raise HTTPException(400, "Full name is required")
    if age < 18 or age > 100:
        raise HTTPException(400, "Age must be between 18 and 100")
    if blood_group not in BLOOD_GROUPS:
        raise HTTPException(400, "Invalid blood group")
    if len(mobile.strip()) != 10 or not mobile.strip().isdigit():
        raise HTTPException(400, "Enter a valid 10-digit mobile number")
    if not all([state.strip(), district.strip(), area.strip()]):
        raise HTTPException(400, "Complete location is required")
    if "@" not in email:
        raise HTTPException(400, "Enter a valid email address")
    if len(password) < 8:
        raise HTTPException(400, "Password must contain at least 8 characters")
    if not consent:
        raise HTTPException(400, "Consent is required")

    allowed_types = {"application/pdf", "image/jpeg", "image/png"}
    if uploaded_doc.content_type not in allowed_types:
        raise HTTPException(400, "Only PDF, JPG and PNG documents are allowed")

    document_data = await uploaded_doc.read()
    if not document_data:
        raise HTTPException(400, "Medical document is empty")
    if len(document_data) > 5 * 1024 * 1024:
        raise HTTPException(400, "Document must not exceed 5 MB")

    donation_date = None
    if last_donation_date:
        try:
            datetime.strptime(last_donation_date, "%Y-%m-%d")
            donation_date = last_donation_date
        except ValueError:
            raise HTTPException(400, "Invalid donation date")

    clean_district = (
        normalize_district(district)
        if state.strip().lower() == "karnataka"
        else district.strip()
    )

    conn = get_connection()
    try:
        user_cursor = conn.execute(
            """
            INSERT INTO users (full_name, email, password_hash, role)
            VALUES (?, ?, ?, 'donor')
            """,
            (
                full_name.strip(),
                email.strip().lower(),
                hash_password(password),
            ),
        )
        user_id = user_cursor.lastrowid

        cursor = conn.execute(
            """
            INSERT INTO donors (
                user_id, full_name, age, gender, blood_group,
                mobile, state, district, area, last_donation_date,
                available, consent, last_confirmed_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                full_name.strip(),
                age,
                gender,
                blood_group,
                mobile.strip(),
                state.strip(),
                clean_district,
                area.strip(),
                donation_date,
                int(available),
                1,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        donor_id = cursor.lastrowid

        conn.execute(
            """
            INSERT INTO medical_documents (
                donor_id, filename, file_type, file_data
            )
            VALUES (?, ?, ?, ?)
            """,
            (
                donor_id,
                uploaded_doc.filename,
                uploaded_doc.content_type,
                document_data,
            ),
        )

        conn.execute(
            """
            INSERT INTO availability_history (donor_id, availability)
            VALUES (?, ?)
            """,
            (donor_id, int(available)),
        )

        conn.commit()
        return {
            "success": True,
            "message": "Donor registered successfully. Medical document pending review.",
            "donor_id": donor_id,
        }
    except sqlite3.IntegrityError:
        conn.rollback()
        raise HTTPException(
            status_code=409,
            detail="This email is already registered",
        )
    except Exception:
        conn.rollback()
        raise HTTPException(status_code=500, detail="Registration failed")
    finally:
        conn.close()
        await uploaded_doc.close()


@app.post("/emergency-requests/{request_id}/notify-donors")
def notify_matching_donors(request_id: int):
    conn = get_connection()
    try:
        request = conn.execute(
            "SELECT * FROM emergency_requests WHERE id = ?",
            (request_id,),
        ).fetchone()

        if not request:
            raise HTTPException(
                status_code=404,
                detail="Emergency request not found",
            )

        raw_district = request["hospital_district"] or request["hospital_location"]
        canon_district = normalize_district(raw_district)
        aliases = district_query_aliases(canon_district)
        placeholders = ",".join("?" for _ in aliases)

        donors = conn.execute(
            f"""
            SELECT id
            FROM donors
            WHERE blood_group = ?
              AND LOWER(TRIM(district)) IN ({placeholders})
              AND available = 1
              AND consent = 1
              AND needs_reconfirmation = 0
            """,
            (request["blood_group"], *aliases),
        ).fetchall()

        notified_count = 0
        for donor in donors:
            cursor = conn.execute(
                """
                INSERT OR IGNORE INTO emergency_request_responses
                    (request_id, donor_id, response_status)
                VALUES (?, ?, 'Pending')
                """,
                (request_id, donor["id"]),
            )
            notified_count += cursor.rowcount

        conn.commit()
        return {
            "success": True,
            "request_id": request_id,
            "district_matched": canon_district,
            "matching_donors": len(donors),
            "new_notifications": notified_count,
            "message": "Matching donors notified successfully",
        }
    except HTTPException:
        raise
    except Exception:
        conn.rollback()
        raise HTTPException(status_code=500, detail="Failed to notify donors")
    finally:
        conn.close()


@app.get("/emergency-requests/{request_id}/responses")
def get_request_responses(request_id: int):
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT
                r.id, r.request_id, r.donor_id, r.response_status,
                r.response_note, r.created_at, r.responded_at,
                d.full_name, d.blood_group, d.district, d.area, d.mobile
            FROM emergency_request_responses r
            JOIN donors d ON d.id = r.donor_id
            WHERE r.request_id = ?
            ORDER BY r.id DESC
            """,
            (request_id,),
        ).fetchall()
        return {
            "success": True,
            "request_id": request_id,
            "total_notified": len(rows),
            "responses": [dict(r) for r in rows],
        }
    finally:
        conn.close()


@app.post("/emergency-requests/{request_id}/responses")
def update_donor_response(request_id: int, payload: DonorResponseUpdate):
    conn = get_connection()
    now_iso = datetime.now().isoformat(timespec="seconds")
    try:
        conn.execute(
            """
            INSERT INTO emergency_request_responses
                (request_id, donor_id, response_status, response_note, responded_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(request_id, donor_id) DO UPDATE SET
                response_status = excluded.response_status,
                response_note = excluded.response_note,
                responded_at = excluded.responded_at,
                updated_at = excluded.updated_at
            """,
            (
                request_id,
                payload.donor_id,
                payload.response_status,
                payload.response_note,
                now_iso if payload.response_status != "Pending" else None,
                now_iso,
            ),
        )
        conn.commit()
        return {
            "success": True,
            "message": "Donor response updated",
        }
    except sqlite3.IntegrityError:
        conn.rollback()
        raise HTTPException(400, "Invalid request_id or donor_id")
    finally:
        conn.close()


@app.get("/blood-banks")
def list_blood_banks(district: Optional[str] = Query(default=None)):
    conn = get_connection()
    try:
        query = "SELECT * FROM blood_banks"
        params = []
        if district:
            query += " WHERE LOWER(TRIM(district)) = LOWER(TRIM(?))"
            params.append(normalize_district(district))
        query += " ORDER BY district, name"
        banks = [dict(r) for r in conn.execute(query, params).fetchall()]

        for bank in banks:
            inv = conn.execute(
                """
                SELECT blood_group, units, volume_ml, updated_at
                FROM blood_bank_inventory
                WHERE blood_bank_id = ?
                ORDER BY blood_group
                """,
                (bank["id"],),
            ).fetchall()
            bank["inventory"] = [
                {
                    **dict(i),
                    "volume_l": ml_to_litres(i["volume_ml"]),
                }
                for i in inv
            ]
            total_ml = sum(i["volume_ml"] for i in inv)
            bank["total_volume_ml"] = total_ml
            bank["total_volume_l"] = ml_to_litres(total_ml)

        return {"success": True, "count": len(banks), "blood_banks": banks}
    finally:
        conn.close()


@app.post("/blood-banks")
def create_blood_bank(payload: BloodBankCreate):
    conn = get_connection()
    try:
        norm_district = normalize_district(payload.district)
        cur = conn.execute(
            """
            INSERT INTO blood_banks (
                name, bank_type, district, area, address,
                contact_number, email, license_number, operating_hours, notes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.name.strip(),
                payload.bank_type,
                norm_district,
                payload.area.strip(),
                payload.address.strip(),
                payload.contact_number.strip(),
                payload.email.strip() if payload.email else None,
                payload.license_number.strip() if payload.license_number else None,
                payload.operating_hours.strip(),
                payload.notes.strip() if payload.notes else None,
            ),
        )
        bank_id = cur.lastrowid
        ensure_blood_bank_inventory(conn, bank_id)
        conn.commit()
        return {"success": True, "blood_bank_id": bank_id}
    finally:
        conn.close()


@app.get("/donations")
def list_donations(
    district: Optional[str] = Query(default=None),
    blood_group: Optional[str] = Query(default=None),
    year: Optional[int] = Query(default=None),
    month: Optional[int] = Query(default=None),
):
    conn = get_connection()
    try:
        query = """
            SELECT d.*, b.name AS blood_bank_name
            FROM donation_records d
            LEFT JOIN blood_banks b ON b.id = d.blood_bank_id
            WHERE 1=1
        """
        params = []
        if district:
            query += " AND LOWER(TRIM(d.district)) = LOWER(TRIM(?))"
            params.append(normalize_district(district))
        if blood_group:
            query += " AND d.blood_group = ?"
            params.append(blood_group)
        if year:
            query += " AND strftime('%Y', d.donation_date) = ?"
            params.append(f"{year:04d}")
        if month:
            query += " AND strftime('%m', d.donation_date) = ?"
            params.append(f"{month:02d}")
        query += " ORDER BY d.donation_date DESC, d.id DESC"

        rows = [dict(r) for r in conn.execute(query, params).fetchall()]
        for r in rows:
            r["volume_l"] = ml_to_litres(r["volume_ml"])
        total_ml = sum(r["volume_ml"] for r in rows)
        return {
            "success": True,
            "count": len(rows),
            "total_volume_ml": total_ml,
            "total_volume_l": ml_to_litres(total_ml),
            "donations": rows,
        }
    finally:
        conn.close()


@app.post("/donations")
def record_donation(payload: DonationRecordCreate):
    conn = get_connection()
    try:
        norm_district = normalize_district(payload.district)
        cur = conn.execute(
            """
            INSERT INTO donation_records (
                donor_id, donor_name, blood_bank_id, request_id,
                blood_group, district, donation_date, volume_ml,
                units, component_type, location_notes
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.donor_id,
                payload.donor_name.strip(),
                payload.blood_bank_id,
                payload.request_id,
                payload.blood_group,
                norm_district,
                payload.donation_date.isoformat(),
                payload.volume_ml,
                payload.units,
                payload.component_type,
                payload.location_notes,
            ),
        )
        if payload.donor_id:
            conn.execute(
                """
                UPDATE donors
                SET last_donation_date = ?
                WHERE id = ?
                """,
                (payload.donation_date.isoformat(), payload.donor_id),
            )
        conn.commit()
        return {
            "success": True,
            "donation_id": cur.lastrowid,
            "volume_ml": payload.volume_ml,
            "volume_l": ml_to_litres(payload.volume_ml),
        }
    finally:
        conn.close()


@app.get("/reports/monthly")
def monthly_report(year: Optional[int] = Query(default=None)):
    conn = get_connection()
    try:
        query = """
            SELECT
                strftime('%Y-%m', donation_date) AS month,
                COUNT(*) AS total_donations,
                SUM(volume_ml) AS total_ml,
                SUM(units) AS total_units
            FROM donation_records
        """
        params = []
        if year:
            query += " WHERE strftime('%Y', donation_date) = ?"
            params.append(f"{year:04d}")
        query += " GROUP BY month ORDER BY month DESC"

        rows = conn.execute(query, params).fetchall()
        report = [
            {
                "month": r["month"],
                "total_donations": r["total_donations"],
                "total_units": round(float(r["total_units"] or 0), 2),
                "total_ml": int(r["total_ml"] or 0),
                "total_l": ml_to_litres(r["total_ml"]),
            }
            for r in rows
        ]
        return {"success": True, "monthly_report": report}
    finally:
        conn.close()


@app.get("/reports/districts")
def district_report():
    conn = get_connection()
    try:
        donors = conn.execute("SELECT district, available, consent FROM donors").fetchall()
        donations = conn.execute(
            "SELECT district, volume_ml, units FROM donation_records"
        ).fetchall()

        stats = {}
        for d in donors:
            dist = normalize_district(d["district"])
            entry = stats.setdefault(
                dist,
                {
                    "district": dist,
                    "registered_donors": 0,
                    "available_donors": 0,
                    "donations": 0,
                    "total_ml": 0,
                    "total_l": 0.0,
                },
            )
            entry["registered_donors"] += 1
            if d["available"] and d["consent"]:
                entry["available_donors"] += 1

        for rec in donations:
            dist = normalize_district(rec["district"])
            entry = stats.setdefault(
                dist,
                {
                    "district": dist,
                    "registered_donors": 0,
                    "available_donors": 0,
                    "donations": 0,
                    "total_ml": 0,
                    "total_l": 0.0,
                },
            )
            entry["donations"] += 1
            entry["total_ml"] += int(rec["volume_ml"] or 0)
            entry["total_l"] = ml_to_litres(entry["total_ml"])

        return {
            "success": True,
            "districts": sorted(stats.values(), key=lambda x: x["district"]),
        }
    finally:
        conn.close()
