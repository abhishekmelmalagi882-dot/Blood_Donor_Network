import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import date, datetime

import altair as alt
import pandas as pd
import streamlit as st

from constants import (
    BLOOD_BANK_TYPES,
    BLOOD_GROUPS,
    COMPONENT_TYPES,
    COORDINATION_STATUSES,
    DEFAULT_ML_PER_UNIT,
    EMERGENCY_LEVELS,
    KARNATAKA_DISTRICTS,
    MONTH_NAMES,
    REQUEST_STATUSES,
    RESPONSE_STATUSES,
    district_query_aliases,
    format_volume,
    ml_to_litres,
    normalize_district,
)
from database import ensure_blood_bank_inventory, get_connection, init_db

init_db()


# ---------------------------------------------------------------------------
# Security helpers
# ---------------------------------------------------------------------------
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


def get_admin_password():
    """Read admin password from Streamlit secrets or environment variable."""
    try:
        if "admin_password" in st.secrets:
            return st.secrets["admin_password"]
    except Exception:
        pass
    return os.environ.get("ADMIN_PASSWORD")


def get_extra_districts_from_db(conn) -> list[str]:
    """Return any non-Karnataka districts present in existing DB rows."""
    known = {d.lower() for d in KARNATAKA_DISTRICTS}
    extras = set()
    for table, col in [
        ("donors", "district"),
        ("blood_banks", "district"),
        ("donation_records", "district"),
        ("emergency_requests", "hospital_district"),
    ]:
        rows = conn.execute(
            f"SELECT DISTINCT {col} FROM {table} WHERE {col} IS NOT NULL AND TRIM({col}) != ''"
        ).fetchall()
        for r in rows:
            norm = normalize_district(r[0])
            if norm.lower() not in known and norm != "Unspecified":
                extras.add(norm)
    return sorted(extras)


def get_filter_district_options(conn) -> list[str]:
    """All Districts + 31 Karnataka districts + any legacy external districts."""
    extras = get_extra_districts_from_db(conn)
    return ["All Districts"] + KARNATAKA_DISTRICTS + extras


# ---------------------------------------------------------------------------
# Page configuration & mobile-responsive styling (preserving existing theme)
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Community Blood Donor Network",
    page_icon="🩸",
    layout="wide",
    initial_sidebar_state="auto",
)

st.markdown(
    """
<style>
.stApp {
    background-color: #f8f9fc;
}

.main-title {
    text-align: center;
    color: #c62828;
    font-size: 38px;
    font-weight: bold;
    line-height: 1.2;
}

.subtitle {
    text-align: center;
    color: #555;
    font-size: 18px;
}

.hero {
    background-color: #c62828;
    padding: 35px 24px;
    border-radius: 15px;
    color: white;
    text-align: center;
    box-shadow: 0 4px 16px rgba(198, 40, 40, 0.18);
}

.hero h1 {
    color: white;
    font-size: 34px;
    margin-bottom: 10px;
}

.hero p {
    font-size: 18px;
    margin: 4px 0;
}

/* Mobile-friendly touch targets and crisp metric cards */
div[data-testid="stMetric"] {
    background-color: #ffffff;
    border: 1px solid #eceef2;
    border-left: 4px solid #c62828;
    padding: 12px 14px;
    border-radius: 10px;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.04);
}

div.stButton > button,
div[data-testid="stFormSubmitButton"] > button,
div.stDownloadButton > button {
    min-height: 44px;
    border-radius: 8px;
    font-weight: 600;
}

/* Responsive adjustments for phones and narrow tablets */
@media (max-width: 768px) {
    .block-container {
        padding-top: 1.2rem !important;
        padding-left: 0.9rem !important;
        padding-right: 0.9rem !important;
    }

    .hero {
        padding: 22px 14px;
        border-radius: 12px;
    }

    .hero h1 {
        font-size: 24px;
    }

    .hero p {
        font-size: 15px;
    }

    .main-title {
        font-size: 26px;
    }

    .subtitle {
        font-size: 15px;
    }

    div[data-testid="stMetric"] {
        padding: 10px 12px;
        margin-bottom: 6px;
    }
}
</style>
""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Sidebar navigation (same style & English language)
# ---------------------------------------------------------------------------
st.sidebar.title("🩸 Blood Donor Network")

page = st.sidebar.radio(
    "Navigation",
    [
        "Home",
        "Donor Registration",
        "Search Donors",
        "Emergency Blood Request",
        "Blood Bank Coordination",
        "Donor Login",
        "Admin Dashboard",
    ],
)

st.sidebar.divider()
st.sidebar.caption("Karnataka • Mobile & Desktop Ready")


# ===========================================================================
# PAGE 1: HOME
# ===========================================================================
if page == "Home":
    st.markdown(
        '<div class="hero">'
        "<h1>Community Blood Donor Network</h1>"
        "<p>Connecting blood donors with people in need.</p>"
        "<p>Every donor can make a difference!</p>"
        "</div>",
        unsafe_allow_html=True,
    )

    st.write("")

    st.markdown(
        '<h2 class="main-title">Welcome to Our Platform</h2>',
        unsafe_allow_html=True,
    )

    st.markdown(
        '<p class="subtitle">'
        "A community platform for donor registration, "
        "blood group searching, blood bank coordination, and emergency response."
        "</p>",
        unsafe_allow_html=True,
    )

    # Live community metrics
    conn = get_connection()
    try:
        home_donors = conn.execute("SELECT COUNT(*) FROM donors").fetchone()[0]
        home_avail = conn.execute(
            "SELECT COUNT(*) FROM donors WHERE available=1 AND consent=1 AND needs_reconfirmation=0"
        ).fetchone()[0]
        home_banks = conn.execute("SELECT COUNT(*) FROM blood_banks").fetchone()[0]
        home_total_ml = conn.execute(
            "SELECT COALESCE(SUM(volume_ml), 0) FROM donation_records"
        ).fetchone()[0]
    finally:
        conn.close()

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Registered Donors", home_donors)
    m2.metric("Available Now", home_avail)
    m3.metric("Blood Banks", home_banks)
    m4.metric("Blood Collected", format_volume(home_total_ml))

    st.write("")
    st.subheader("Our Main Features")

    col1, col2, col3 = st.columns(3)
    with col1:
        st.info(
            "🩸 **Donor Registration**\n\n"
            "Register as a volunteer blood donor with Karnataka district selection."
        )
    with col2:
        st.info(
            "🔍 **Search Donors**\n\n"
            "Find registered donors by blood group, district, and area."
        )
    with col3:
        st.info(
            "🚨 **Emergency Requests**\n\n"
            "Submit urgent requests with blood bank and donor response tracking."
        )

    col4, col5, col6 = st.columns(3)
    with col4:
        st.info(
            "🏥 **Blood Bank Coordination**\n\n"
            "Check live blood bank stock in units, millilitres (mL), and litres (L)."
        )
    with col5:
        st.info(
            "💉 **Donation Records**\n\n"
            "Track actual blood donations, volumes (mL & L), and donor history."
        )
    with col6:
        st.info(
            "📊 **Reports & Analytics**\n\n"
            "Monthly blood collection reports, district statistics, and dashboard charts."
        )

    st.write("")
    st.subheader("Why Choose Our Platform?")
    st.write(
        "Our goal is to make community donor coordination "
        "more organized, transparent, and accessible from any phone or device."
    )

    st.success(
        "Special Features: Donor Availability Verification & 30-Day Reconfirmation, "
        "Donor Response Tracking, and Karnataka District-wise Blood Collection Analytics."
    )

    st.warning(
        "Academic prototype only. For actual blood requirements, "
        "contact a licensed blood bank or hospital."
    )


# ===========================================================================
# PAGE 2: DONOR REGISTRATION
# ===========================================================================
elif page == "Donor Registration":
    st.title("🩸 Donor Registration")
    st.write("Register yourself as a voluntary blood donor.")

    state_choice = st.selectbox(
        "State",
        ["Karnataka", "Other State"],
        index=0,
        key="reg_state_choice",
        help="Select Karnataka to pick from all 31 official districts.",
    )

    with st.form("donor_registration_form"):
        st.subheader("Personal Information")

        col1, col2 = st.columns(2)

        with col1:
            full_name = st.text_input("Full Name")
            age = st.number_input("Age", min_value=18, max_value=100, value=18)
            gender = st.selectbox(
                "Gender",
                ["Male", "Female", "Other", "Prefer not to say"],
            )
            blood_group = st.selectbox("Blood Group", BLOOD_GROUPS)
            mobile = st.text_input("Mobile Number (10 digits)")

        with col2:
            if state_choice == "Karnataka":
                state = "Karnataka"
                district = st.selectbox(
                    "District (Karnataka)",
                    KARNATAKA_DISTRICTS,
                    index=KARNATAKA_DISTRICTS.index("Gadag")
                    if "Gadag" in KARNATAKA_DISTRICTS
                    else 0,
                )
            else:
                state = st.text_input("Enter State Name")
                district = st.text_input("Enter District Name")

            area = st.text_input("Village / Area")
            last_donation_date = st.text_input(
                "Last Blood Donation Date (YYYY-MM-DD, optional)"
            )
            email = st.text_input("Email Address")
            password = st.text_input("Create Password", type="password")

            st.write("Medical Document Verification")
            uploaded_doc = st.file_uploader(
                "Upload Doctor Certificate or Medical Report",
                type=["pdf", "jpg", "jpeg", "png"],
                help="Upload a PDF or image. Maximum size: 5 MB.",
            )

        available = st.checkbox(
            "I am currently available to be contacted",
            value=True,
        )
        consent = st.checkbox(
            "I agree to be contacted for voluntary blood donor coordination."
        )

        submitted = st.form_submit_button(
            "Register as Donor",
            width="stretch",
        )

    if submitted:
        if not full_name.strip():
            st.error("Please enter your full name.")
        elif not mobile.strip().isdigit() or len(mobile.strip()) != 10:
            st.error("Please enter a valid 10-digit mobile number.")
        elif not state.strip() or not district.strip() or not area.strip():
            st.error("Please enter your complete location.")
        elif "@" not in email.strip():
            st.error("Please enter a valid email address.")
        elif len(password) < 8:
            st.error("Password must contain at least 8 characters.")
        elif uploaded_doc is None:
            st.warning("Please upload your medical document.")
        elif uploaded_doc.size > 5 * 1024 * 1024:
            st.error("Document size must not exceed 5 MB.")
        elif not consent:
            st.warning("Please provide consent before registering.")
        else:
            donation_date = None
            date_valid = True

            if last_donation_date.strip():
                try:
                    datetime.strptime(last_donation_date.strip(), "%Y-%m-%d")
                    donation_date = last_donation_date.strip()
                except ValueError:
                    st.error("Enter the date in YYYY-MM-DD format.")
                    date_valid = False

            if date_valid:
                confirmation_time = datetime.now().isoformat(timespec="seconds")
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
                            int(age),
                            gender,
                            blood_group,
                            mobile.strip(),
                            state.strip(),
                            clean_district,
                            area.strip(),
                            donation_date,
                            int(available),
                            1,
                            confirmation_time,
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
                            uploaded_doc.name,
                            uploaded_doc.type or "application/octet-stream",
                            uploaded_doc.getvalue(),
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
                    st.success(
                        "Registration submitted successfully! "
                        "Your medical document is pending review."
                    )
                    st.info(f"Your Donor ID is: {donor_id}")
                except sqlite3.IntegrityError:
                    conn.rollback()
                    st.error("This email is already registered.")
                except Exception as e:
                    conn.rollback()
                    st.error(f"Registration failed: {e}")
                finally:
                    conn.close()


# ===========================================================================
# PAGE 3: SEARCH DONORS
# ===========================================================================
elif page == "Search Donors":
    st.title("🔍 Search Blood Donors")
    st.write("Find registered volunteer donors using blood group and Karnataka district.")
    st.info(
        "Phone numbers and names are not displayed publicly. "
        "Contact the administrator or a licensed blood bank for donor coordination."
    )
    st.divider()

    conn = get_connection()
    try:
        district_options = get_filter_district_options(conn)
    finally:
        conn.close()

    with st.form("donor_search_form"):
        col1, col2 = st.columns(2)
        with col1:
            wanted = st.selectbox("Select Blood Group", ["All"] + BLOOD_GROUPS)
            district = st.selectbox("Select District (Karnataka)", district_options)
        with col2:
            area = st.text_input("Enter Village / Area (optional)")

        search_button = st.form_submit_button("Search Donors", width="stretch")

    if search_button:
        query = """
            SELECT id, blood_group, district, area, last_confirmed_at, last_donation_date
            FROM donors
            WHERE consent = 1
              AND available = 1
              AND needs_reconfirmation = 0
        """
        params = []

        if wanted != "All":
            query += " AND blood_group = ?"
            params.append(wanted)

        if district != "All Districts":
            aliases = district_query_aliases(normalize_district(district))
            placeholders = ",".join("?" for _ in aliases)
            query += f" AND LOWER(TRIM(district)) IN ({placeholders})"
            params.extend(aliases)

        if area.strip():
            query += " AND LOWER(area) LIKE ?"
            params.append("%" + area.strip().lower() + "%")

        query += " ORDER BY id DESC"

        conn = get_connection()
        try:
            rows = conn.execute(query, params).fetchall()
        finally:
            conn.close()

        st.divider()

        if rows:
            st.success(f"Found {len(rows)} matching available donor(s).")
            for donor in rows:
                with st.container(border=True):
                    st.subheader(f"🩸 Donor ID: {donor['id']} — {donor['blood_group']}")
                    c1, c2 = st.columns(2)
                    with c1:
                        st.write(f"**District:** {normalize_district(donor['district'])}")
                        st.write(f"**Area:** {donor['area']}")
                    with c2:
                        st.write(
                            f"**Last Confirmed:** {donor['last_confirmed_at'] or 'Not recorded'}"
                        )
                        st.write(
                            f"**Last Donation:** {donor['last_donation_date'] or 'Not recorded'}"
                        )
        else:
            st.warning(
                "No matching volunteer records found. "
                "Check the Blood Bank Coordination page or contact a licensed hospital."
            )


# ===========================================================================
# PAGE 4: EMERGENCY BLOOD REQUEST
# ===========================================================================
elif page == "Emergency Blood Request":
    st.title("🚨 Emergency Blood Request")
    st.write("Submit the details of the blood requirement.")
    st.warning(
        "For urgent medical needs, contact a licensed blood bank "
        "or hospital directly. Submitting this form does not guarantee blood availability."
    )

    with st.form("emergency_request_form"):
        st.subheader("Patient Information")
        patient_name = st.text_input("Patient Name")

        col1, col2 = st.columns(2)
        with col1:
            blood_group = st.selectbox("Required Blood Group", BLOOD_GROUPS)
            units = st.number_input(
                "Required Units",
                min_value=1,
                max_value=20,
                value=1,
                help=f"1 standard unit ≈ {DEFAULT_ML_PER_UNIT} mL ({DEFAULT_ML_PER_UNIT / 1000:.2f} L).",
            )
            emergency_level = st.selectbox("Emergency Level", EMERGENCY_LEVELS)

        with col2:
            required_date = st.date_input(
                "Required Date",
                min_value=date.today(),
            )
            contact_number = st.text_input("Contact Number (10 digits)")
            est_ml = int(units) * DEFAULT_ML_PER_UNIT
            st.info(f"Estimated Quantity: **{format_volume(est_ml)}**")

        st.subheader("Hospital Information")
        col3, col4 = st.columns(2)
        with col3:
            hospital_name = st.text_input("Hospital Name")
            hospital_district = st.selectbox(
                "Hospital District (Karnataka)",
                KARNATAKA_DISTRICTS,
                index=KARNATAKA_DISTRICTS.index("Gadag")
                if "Gadag" in KARNATAKA_DISTRICTS
                else 0,
            )
        with col4:
            hospital_area = st.text_input("Hospital Area / Locality")

        submitted = st.form_submit_button(
            "Submit Emergency Request",
            width="stretch",
        )

    if submitted:
        if not patient_name.strip():
            st.error("Please enter the patient name.")
        elif not contact_number.strip().isdigit() or len(contact_number.strip()) != 10:
            st.error("Please enter a valid 10-digit contact number.")
        elif not hospital_name.strip():
            st.error("Please enter the hospital name.")
        elif not hospital_area.strip():
            st.error("Please enter the hospital area or locality.")
        else:
            est_ml = int(units) * DEFAULT_ML_PER_UNIT
            full_loc = f"{hospital_area.strip()}, {hospital_district}"
            conn = get_connection()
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
                        patient_name.strip(),
                        blood_group,
                        int(units),
                        hospital_name.strip(),
                        full_loc,
                        hospital_district,
                        hospital_area.strip(),
                        contact_number.strip(),
                        emergency_level,
                        required_date.isoformat(),
                        est_ml,
                    ),
                )
                request_id = cursor.lastrowid
                conn.commit()
                st.success("Emergency request submitted successfully!")
                st.info(
                    f"Your Request ID is: **#{request_id}** | "
                    f"Estimated Volume: **{format_volume(est_ml)}**"
                )
                st.write(
                    "Please contact the hospital or a licensed blood bank "
                    "directly for immediate assistance."
                )
            except Exception as e:
                conn.rollback()
                st.error(f"Unable to submit request: {e}")
            finally:
                conn.close()


# ===========================================================================
# PAGE 5: BLOOD BANK COORDINATION
# ===========================================================================
elif page == "Blood Bank Coordination":
    st.title("🏥 Blood Bank Coordination")
    st.write(
        "Browse registered blood banks across Karnataka districts and check "
        "available blood stock in units, millilitres (mL), and litres (L)."
    )

    conn = get_connection()
    try:
        district_options = get_filter_district_options(conn)
        total_banks = conn.execute("SELECT COUNT(*) FROM blood_banks").fetchone()[0]
        total_inv_ml = conn.execute(
            "SELECT COALESCE(SUM(volume_ml), 0) FROM blood_bank_inventory"
        ).fetchone()[0]
        total_inv_units = conn.execute(
            "SELECT COALESCE(SUM(units), 0) FROM blood_bank_inventory"
        ).fetchone()[0]

        k1, k2, k3 = st.columns(3)
        k1.metric("Registered Blood Banks", total_banks)
        k2.metric("Total Available Units", int(total_inv_units))
        k3.metric("Total Blood Stock", format_volume(total_inv_ml))

        st.divider()

        col1, col2 = st.columns(2)
        with col1:
            filter_dist = st.selectbox(
                "Filter by Karnataka District",
                district_options,
                key="bb_public_district",
            )
        with col2:
            filter_bg = st.selectbox(
                "Filter by Blood Group in Stock",
                ["All Blood Groups"] + BLOOD_GROUPS,
                key="bb_public_bg",
            )

        query = "SELECT * FROM blood_banks WHERE 1=1"
        params = []
        if filter_dist != "All Districts":
            aliases = district_query_aliases(normalize_district(filter_dist))
            placeholders = ",".join("?" for _ in aliases)
            query += f" AND LOWER(TRIM(district)) IN ({placeholders})"
            params.extend(aliases)
        query += " ORDER BY district, name"

        banks = conn.execute(query, params).fetchall()

        shown_count = 0
        for bank in banks:
            inv_rows = conn.execute(
                """
                SELECT blood_group, units, volume_ml, updated_at
                FROM blood_bank_inventory
                WHERE blood_bank_id = ?
                ORDER BY blood_group
                """,
                (bank["id"],),
            ).fetchall()

            if filter_bg != "All Blood Groups":
                has_stock = any(
                    r["blood_group"] == filter_bg and (r["units"] > 0 or r["volume_ml"] > 0)
                    for r in inv_rows
                )
                if not has_stock:
                    continue

            shown_count += 1
            bank_total_ml = sum(r["volume_ml"] for r in inv_rows)
            bank_total_units = sum(r["units"] for r in inv_rows)
            verified_badge = "✅ Verified" if bank["is_verified"] else "Pending Verification"

            with st.container(border=True):
                st.subheader(f"🏥 {bank['name']} ({bank['bank_type']})")
                c1, c2 = st.columns(2)
                with c1:
                    st.write(f"**District:** {normalize_district(bank['district'])}")
                    if bank["area"]:
                        st.write(f"**Area:** {bank['area']}")
                    if bank["address"]:
                        st.write(f"**Address:** {bank['address']}")
                with c2:
                    st.write(f"**Contact:** {bank['contact_number']}")
                    st.write(f"**Hours:** {bank['operating_hours']}")
                    st.write(
                        f"**Total Stock:** {bank_total_units} units | {format_volume(bank_total_ml)}"
                    )
                    st.caption(verified_badge)

                inv_data = [
                    {
                        "Blood Group": r["blood_group"],
                        "Units": int(r["units"]),
                        "Volume (mL)": int(r["volume_ml"]),
                        "Volume (L)": ml_to_litres(r["volume_ml"]),
                    }
                    for r in inv_rows
                ]
                if inv_data:
                    st.dataframe(
                        pd.DataFrame(inv_data),
                        hide_index=True,
                        width="stretch",
                    )

        if shown_count == 0:
            if total_banks == 0:
                st.info(
                    "No blood banks have been added yet. "
                    "Administrators can add Karnataka blood banks and update their stock "
                    "from **Admin Dashboard → Blood Banks**."
                )
            else:
                st.warning("No blood banks match your selected district/blood group filter.")
    finally:
        conn.close()


# ===========================================================================
# PAGE 6: DONOR LOGIN
# ===========================================================================
elif page == "Donor Login":
    st.title("👤 Donor Login")

    if "donor_user_id" not in st.session_state:
        st.session_state.donor_user_id = None

    if st.session_state.donor_user_id is None:
        st.subheader("Login to Your Account")

        with st.form("donor_login_form"):
            email = st.text_input("Email Address")
            password = st.text_input("Password", type="password")
            login = st.form_submit_button("Login", width="stretch")

        if login:
            conn = get_connection()
            user = conn.execute(
                """
                SELECT id, password_hash
                FROM users
                WHERE email = ? AND role = 'donor'
                """,
                (email.strip().lower(),),
            ).fetchone()
            conn.close()

            if user and verify_password(password, user["password_hash"]):
                st.session_state.donor_user_id = user["id"]
                st.success("Login successful!")
                st.rerun()
            else:
                st.error("Invalid email address or password.")
    else:
        conn = get_connection()
        donor = conn.execute(
            "SELECT * FROM donors WHERE user_id = ?",
            (st.session_state.donor_user_id,),
        ).fetchone()
        conn.close()

        if donor:
            st.success(f"Welcome, {donor['full_name']}!")

            # --- Profile summary ---
            st.subheader("Your Donor Profile")
            col1, col2 = st.columns(2)
            with col1:
                st.write(f"**Donor ID:** #{donor['id']}")
                st.write(f"**Name:** {donor['full_name']}")
                st.write(f"**Blood Group:** {donor['blood_group']}")
                st.write(f"**Age:** {donor['age']}")
            with col2:
                st.write(f"**District:** {normalize_district(donor['district'])}")
                st.write(f"**Area:** {donor['area']}")
                st.write(
                    f"**Last Donation Date:** {donor['last_donation_date'] or 'Not recorded'}"
                )

            st.divider()

            # --- Emergency Alerts & Donor Response Tracking ---
            st.subheader("🚨 Emergency Blood Requests for You")
            conn = get_connection()
            alerts = conn.execute(
                """
                SELECT
                    r.id AS response_id,
                    r.request_id,
                    r.response_status,
                    r.response_note,
                    r.responded_at,
                    r.created_at AS notified_at,
                    e.patient_name,
                    e.blood_group,
                    e.units,
                    e.estimated_volume_ml,
                    e.hospital_name,
                    e.hospital_district,
                    e.hospital_location,
                    e.contact_number,
                    e.emergency_level,
                    e.required_date,
                    e.status AS request_status
                FROM emergency_request_responses r
                JOIN emergency_requests e ON e.id = r.request_id
                WHERE r.donor_id = ?
                ORDER BY r.id DESC
                """,
                (donor["id"],),
            ).fetchall()
            conn.close()

            if alerts:
                for alert in alerts:
                    est_ml = alert["estimated_volume_ml"] or (
                        alert["units"] * DEFAULT_ML_PER_UNIT
                    )
                    label = (
                        f"Request #{alert['request_id']} — {alert['blood_group']} "
                        f"({alert['emergency_level']}) — Your Response: {alert['response_status']}"
                    )
                    with st.expander(label, expanded=(alert["response_status"] == "Pending")):
                        ac1, ac2 = st.columns(2)
                        with ac1:
                            st.write(f"**Patient:** {alert['patient_name']}")
                            st.write(f"**Hospital:** {alert['hospital_name']}")
                            st.write(
                                f"**Location:** {alert['hospital_district'] or alert['hospital_location']}"
                            )
                            st.write(f"**Contact:** {alert['contact_number']}")
                        with ac2:
                            st.write(
                                f"**Required:** {alert['units']} unit(s) "
                                f"(~{format_volume(est_ml)})"
                            )
                            st.write(f"**Required Date:** {alert['required_date']}")
                            st.write(f"**Request Status:** {alert['request_status']}")
                            if alert["responded_at"]:
                                st.write(f"**Responded At:** {alert['responded_at']}")

                        note = st.text_input(
                            "Response Note (optional)",
                            value=alert["response_note"] or "",
                            key=f"donor_resp_note_{alert['response_id']}",
                            placeholder="e.g., Available after 5 PM",
                        )

                        bc1, bc2 = st.columns(2)
                        with bc1:
                            if st.button(
                                "✅ Accept Request",
                                key=f"accept_req_{alert['response_id']}",
                                width="stretch",
                            ):
                                now_iso = datetime.now().isoformat(timespec="seconds")
                                c = get_connection()
                                c.execute(
                                    """
                                    UPDATE emergency_request_responses
                                    SET response_status = 'Accepted',
                                        response_note = ?,
                                        responded_at = ?,
                                        updated_at = ?
                                    WHERE id = ?
                                    """,
                                    (note.strip(), now_iso, now_iso, alert["response_id"]),
                                )
                                c.commit()
                                c.close()
                                st.success("Thank you! You accepted this request.")
                                st.rerun()
                        with bc2:
                            if st.button(
                                "❌ Decline Request",
                                key=f"decline_req_{alert['response_id']}",
                                width="stretch",
                            ):
                                now_iso = datetime.now().isoformat(timespec="seconds")
                                c = get_connection()
                                c.execute(
                                    """
                                    UPDATE emergency_request_responses
                                    SET response_status = 'Declined',
                                        response_note = ?,
                                        responded_at = ?,
                                        updated_at = ?
                                    WHERE id = ?
                                    """,
                                    (note.strip(), now_iso, now_iso, alert["response_id"]),
                                )
                                c.commit()
                                c.close()
                                st.info("Your response has been recorded as Declined.")
                                st.rerun()
            else:
                st.info("No emergency alerts have been sent to you yet.")

            st.divider()

            # --- Actual Donation History ---
            st.subheader("💉 Your Blood Donation History")
            conn = get_connection()
            my_donations = conn.execute(
                """
                SELECT d.*, b.name AS blood_bank_name
                FROM donation_records d
                LEFT JOIN blood_banks b ON b.id = d.blood_bank_id
                WHERE d.donor_id = ?
                ORDER BY d.donation_date DESC, d.id DESC
                """,
                (donor["id"],),
            ).fetchall()
            conn.close()

            if my_donations:
                total_don_ml = sum(r["volume_ml"] for r in my_donations)
                dc1, dc2, dc3 = st.columns(3)
                dc1.metric("Total Donations", len(my_donations))
                dc2.metric("Total Volume (mL)", f"{total_don_ml:,} mL")
                dc3.metric("Total Volume (L)", f"{ml_to_litres(total_don_ml):.2f} L")

                don_df = pd.DataFrame(
                    [
                        {
                            "Date": r["donation_date"],
                            "Blood Group": r["blood_group"],
                            "Component": r["component_type"],
                            "Volume (mL)": r["volume_ml"],
                            "Volume (L)": ml_to_litres(r["volume_ml"]),
                            "District": normalize_district(r["district"]),
                            "Blood Bank": r["blood_bank_name"] or "—",
                        }
                        for r in my_donations
                    ]
                )
                st.dataframe(don_df, hide_index=True, width="stretch")
            else:
                st.info("No actual blood donations recorded under your ID yet.")

            st.divider()

            # --- Medical Document Verification ---
            st.subheader("Medical Document Verification")
            st.write(
                "Upload a relevant medical screening report "
                "or doctor-issued certificate for review."
            )
            st.info(
                "Accepted formats: PDF, JPG, JPEG and PNG. Maximum file size: 5 MB."
            )

            uploaded_doc = st.file_uploader(
                "Choose Medical Document",
                type=["pdf", "jpg", "jpeg", "png"],
                key=f"medical_upload_{donor['id']}",
            )

            if st.button(
                "Submit Document for Review",
                key=f"submit_medical_{donor['id']}",
            ):
                if uploaded_doc is None:
                    st.error("Please select a document first.")
                elif uploaded_doc.size > 5 * 1024 * 1024:
                    st.error("File size must not exceed 5 MB.")
                else:
                    conn = get_connection()
                    try:
                        conn.execute(
                            """
                            INSERT INTO medical_documents (
                                donor_id, filename, file_type, file_data
                            )
                            VALUES (?, ?, ?, ?)
                            """,
                            (
                                donor["id"],
                                uploaded_doc.name,
                                uploaded_doc.type or "application/octet-stream",
                                uploaded_doc.getvalue(),
                            ),
                        )
                        conn.commit()
                        st.success("Medical document submitted successfully!")
                        st.rerun()
                    except Exception as e:
                        conn.rollback()
                        st.error(f"Upload failed: {e}")
                    finally:
                        conn.close()

            st.subheader("Your Submitted Documents")
            conn = get_connection()
            documents = conn.execute(
                """
                SELECT *
                FROM medical_documents
                WHERE donor_id = ?
                ORDER BY id DESC
                """,
                (donor["id"],),
            ).fetchall()
            conn.close()

            if documents:
                for doc in documents:
                    with st.expander(f"{doc['filename']} - {doc['review_status']}"):
                        st.write(f"Upload Date: {doc['uploaded_at']}")
                        st.write(f"Status: {doc['review_status']}")
                        if doc["review_notes"]:
                            st.write(f"Review Notes: {doc['review_notes']}")
                        st.download_button(
                            "Download My Document",
                            data=doc["file_data"],
                            file_name=doc["filename"],
                            mime=doc["file_type"],
                            key=f"download_medical_{doc['id']}",
                        )
            else:
                st.info("No medical documents submitted yet.")

            st.divider()

            # --- Availability management (duplicate subheader removed) ---
            st.subheader("Manage Your Availability")

            if donor["needs_reconfirmation"]:
                st.warning(
                    "Your availability confirmation is older than 30 days. "
                    "Please reconfirm below."
                )
            elif donor["available"]:
                st.success("Your current status: Available")
            else:
                st.warning("Your current status: Unavailable")

            st.write(
                f"Last confirmed: {donor['last_confirmed_at'] or 'Not recorded'}"
            )

            col1, col2 = st.columns(2)
            with col1:
                if st.button("Confirm Availability", width="stretch"):
                    confirmation_time = datetime.now().isoformat(timespec="seconds")
                    conn = get_connection()
                    conn.execute(
                        """
                        UPDATE donors
                        SET available = 1,
                            needs_reconfirmation = 0,
                            last_confirmed_at = ?
                        WHERE user_id = ?
                        """,
                        (confirmation_time, st.session_state.donor_user_id),
                    )
                    conn.execute(
                        """
                        INSERT INTO availability_history (donor_id, availability)
                        VALUES (?, 1)
                        """,
                        (donor["id"],),
                    )
                    conn.commit()
                    conn.close()
                    st.success("Availability confirmed!")
                    st.rerun()

            with col2:
                if st.button("Mark Unavailable", width="stretch"):
                    conn = get_connection()
                    conn.execute(
                        """
                        UPDATE donors
                        SET available = 0
                        WHERE user_id = ?
                        """,
                        (st.session_state.donor_user_id,),
                    )
                    conn.execute(
                        """
                        INSERT INTO availability_history (donor_id, availability)
                        VALUES (?, 0)
                        """,
                        (donor["id"],),
                    )
                    conn.commit()
                    conn.close()
                    st.warning("You are now marked unavailable.")
                    st.rerun()
        else:
            st.error("Donor profile not found.")

        st.divider()
        if st.button("Logout"):
            st.session_state.donor_user_id = None
            st.rerun()


# ===========================================================================
# PAGE 7: ADMIN DASHBOARD
# ===========================================================================
elif page == "Admin Dashboard":
    st.title("🔐 Administrator Dashboard")

    if "admin_authenticated" not in st.session_state:
        st.session_state.admin_authenticated = False

    if not st.session_state.admin_authenticated:
        st.subheader("Administrator Login")

        with st.form("admin_login_form"):
            password = st.text_input("Enter Admin Password", type="password")
            login = st.form_submit_button("Login", width="stretch")

        if login:
            correct_password = get_admin_password()
            if not correct_password:
                st.error(
                    "Admin password is not configured. "
                    "Set admin_password in .streamlit/secrets.toml or ADMIN_PASSWORD env var."
                )
            elif hmac.compare_digest(password, correct_password):
                st.session_state.admin_authenticated = True
                st.rerun()
            else:
                st.error("Incorrect password!")
    else:
        top_c1, top_c2 = st.columns([5, 1])
        with top_c1:
            st.caption(
                "Manage donors, emergency requests, donor responses, blood banks, "
                "actual donations (mL & L), district stats, and monthly reports."
            )
        with top_c2:
            if st.button("Logout", width="stretch"):
                st.session_state.admin_authenticated = False
                st.rerun()

        # Load core datasets once per render
        conn = get_connection()
        try:
            donors = conn.execute("SELECT * FROM donors ORDER BY id DESC").fetchall()
            requests = conn.execute(
                """
                SELECT e.*, b.name AS blood_bank_name
                FROM emergency_requests e
                LEFT JOIN blood_banks b ON b.id = e.assigned_blood_bank_id
                ORDER BY e.id DESC
                """
            ).fetchall()
            blood_banks = conn.execute(
                "SELECT * FROM blood_banks ORDER BY district, name"
            ).fetchall()
            inventory = conn.execute(
                """
                SELECT i.*, b.name AS blood_bank_name, b.district
                FROM blood_bank_inventory i
                JOIN blood_banks b ON b.id = i.blood_bank_id
                """
            ).fetchall()
            donations = conn.execute(
                """
                SELECT d.*, b.name AS blood_bank_name
                FROM donation_records d
                LEFT JOIN blood_banks b ON b.id = d.blood_bank_id
                ORDER BY d.donation_date DESC, d.id DESC
                """
            ).fetchall()
            responses = conn.execute(
                """
                SELECT
                    r.*,
                    d.full_name AS donor_name,
                    d.blood_group,
                    d.district AS donor_district,
                    d.mobile AS donor_mobile,
                    e.patient_name,
                    e.hospital_name,
                    e.emergency_level
                FROM emergency_request_responses r
                JOIN donors d ON d.id = r.donor_id
                JOIN emergency_requests e ON e.id = r.request_id
                ORDER BY r.id DESC
                """
            ).fetchall()
            medical_docs = conn.execute(
                """
                SELECT m.*, d.full_name AS donor_name, d.blood_group, d.district
                FROM medical_documents m
                JOIN donors d ON d.id = m.donor_id
                ORDER BY m.id DESC
                """
            ).fetchall()
            extra_districts = get_extra_districts_from_db(conn)
        finally:
            conn.close()

        # Quick computed KPIs
        total_donors = len(donors)
        available_donors = sum(
            1
            for d in donors
            if d["available"] == 1 and d["consent"] == 1 and d["needs_reconfirmation"] == 0
        )
        total_requests = len(requests)
        pending_requests = sum(1 for r in requests if r["status"] == "Pending")
        total_donations = len(donations)
        total_collected_ml = sum(int(d["volume_ml"] or 0) for d in donations)
        total_stock_ml = sum(int(i["volume_ml"] or 0) for i in inventory)
        accepted_responses = sum(
            1 for r in responses if r["response_status"] in ("Accepted", "Donated")
        )

        # Tabs for clean desktop & mobile usability
        tab_overview, tab_donors, tab_requests, tab_donations, tab_banks, tab_reports, tab_docs = st.tabs(
            [
                "📊 Overview & Charts",
                "🩸 Donors",
                "🚨 Requests & Responses",
                "💉 Donation Records",
                "🏥 Blood Banks",
                "📄 Monthly Reports",
                "📁 Medical Docs",
            ]
        )

        # -------------------------------------------------------------------
        # TAB 1: OVERVIEW, CHARTS & DISTRICT-WISE STATISTICS
        # -------------------------------------------------------------------
        with tab_overview:
            st.subheader("Dashboard Overview")

            r1c1, r1c2, r1c3, r1c4 = st.columns(4)
            r1c1.metric("Total Donors", total_donors)
            r1c2.metric("Available Donors", available_donors)
            r1c3.metric("Emergency Requests", total_requests)
            r1c4.metric("Pending Requests", pending_requests)

            r2c1, r2c2, r2c3, r2c4 = st.columns(4)
            r2c1.metric("Actual Donations", total_donations)
            r2c2.metric("Total Collected", format_volume(total_collected_ml))
            r2c3.metric("Blood Bank Stock", format_volume(total_stock_ml))
            r2c4.metric("Accepted / Donated", accepted_responses)

            st.divider()
            st.subheader("📈 Analytics Charts")

            # Chart row 1: Blood Group Distribution & Emergency Request Status
            ch1, ch2 = st.columns(2)
            with ch1:
                st.markdown("**Donors by Blood Group**")
                if donors:
                    bg_rows = []
                    for bg in BLOOD_GROUPS:
                        reg = sum(1 for d in donors if d["blood_group"] == bg)
                        avail = sum(
                            1
                            for d in donors
                            if d["blood_group"] == bg
                            and d["available"] == 1
                            and d["consent"] == 1
                            and d["needs_reconfirmation"] == 0
                        )
                        bg_rows.append({"Blood Group": bg, "Status": "Registered", "Count": reg})
                        bg_rows.append({"Blood Group": bg, "Status": "Available", "Count": avail})
                    bg_df = pd.DataFrame(bg_rows)
                    chart_bg = (
                        alt.Chart(bg_df)
                        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                        .encode(
                            x=alt.X("Blood Group:N", sort=BLOOD_GROUPS, title=None),
                            y=alt.Y("Count:Q", title="Donors"),
                            xOffset="Status:N",
                            color=alt.Color(
                                "Status:N",
                                scale=alt.Scale(
                                    domain=["Registered", "Available"],
                                    range=["#c62828", "#2e7d32"],
                                ),
                                legend=alt.Legend(orient="bottom", title=None),
                            ),
                            tooltip=["Blood Group", "Status", "Count"],
                        )
                        .properties(height=280)
                    )
                    st.altair_chart(chart_bg, width="stretch")
                else:
                    st.info("No donor data yet to plot blood group distribution.")

            with ch2:
                st.markdown("**Emergency Requests by Status**")
                if requests:
                    req_df = pd.DataFrame(
                        [{"Status": r["status"]} for r in requests]
                    )
                    req_counts = (
                        req_df.groupby("Status", as_index=False)
                        .size()
                        .rename(columns={"size": "Requests"})
                    )
                    chart_req = (
                        alt.Chart(req_counts)
                        .mark_arc(innerRadius=55)
                        .encode(
                            theta=alt.Theta("Requests:Q"),
                            color=alt.Color(
                                "Status:N",
                                scale=alt.Scale(
                                    domain=REQUEST_STATUSES,
                                    range=[
                                        "#ef6c00",
                                        "#1976d2",
                                        "#7b1fa2",
                                        "#2e7d32",
                                        "#757575",
                                    ],
                                ),
                                legend=alt.Legend(orient="bottom", title=None),
                            ),
                            tooltip=["Status", "Requests"],
                        )
                        .properties(height=280)
                    )
                    st.altair_chart(chart_req, width="stretch")
                else:
                    st.info("No emergency requests yet.")

            # Chart row 2: Monthly Blood Collection Trend & Donor Responses
            ch3, ch4 = st.columns(2)
            with ch3:
                st.markdown("**Monthly Blood Collection (Litres)**")
                if donations:
                    don_trend = pd.DataFrame(
                        [
                            {
                                "Month": str(d["donation_date"])[:7],
                                "Volume (mL)": int(d["volume_ml"]),
                            }
                            for d in donations
                        ]
                    )
                    monthly_agg = (
                        don_trend.groupby("Month", as_index=False)
                        .agg(
                            Donations=("Volume (mL)", "count"),
                            Total_mL=("Volume (mL)", "sum"),
                        )
                        .sort_values("Month")
                    )
                    monthly_agg["Total_L"] = (monthly_agg["Total_mL"] / 1000.0).round(2)
                    chart_month = (
                        alt.Chart(monthly_agg)
                        .mark_bar(color="#c62828", cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                        .encode(
                            x=alt.X("Month:N", title="Month"),
                            y=alt.Y("Total_L:Q", title="Volume (Litres)"),
                            tooltip=[
                                "Month",
                                "Donations",
                                alt.Tooltip("Total_mL:Q", title="Total (mL)", format=","),
                                alt.Tooltip("Total_L:Q", title="Total (L)", format=".2f"),
                            ],
                        )
                        .properties(height=280)
                    )
                    st.altair_chart(chart_month, width="stretch")
                else:
                    st.info(
                        "Record actual donations in **Donation Records** to view "
                        "the monthly blood collection trend."
                    )

            with ch4:
                st.markdown("**Donor Response Breakdown**")
                if responses:
                    resp_df = pd.DataFrame(
                        [{"Response": r["response_status"]} for r in responses]
                    )
                    resp_counts = (
                        resp_df.groupby("Response", as_index=False)
                        .size()
                        .rename(columns={"size": "Count"})
                    )
                    chart_resp = (
                        alt.Chart(resp_counts)
                        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                        .encode(
                            x=alt.X("Response:N", sort=RESPONSE_STATUSES, title=None),
                            y=alt.Y("Count:Q", title="Responses"),
                            color=alt.Color(
                                "Response:N",
                                scale=alt.Scale(
                                    domain=RESPONSE_STATUSES,
                                    range=[
                                        "#ef6c00",
                                        "#2e7d32",
                                        "#c62828",
                                        "#757575",
                                        "#1565c0",
                                    ],
                                ),
                                legend=None,
                            ),
                            tooltip=["Response", "Count"],
                        )
                        .properties(height=280)
                    )
                    st.altair_chart(chart_resp, width="stretch")
                else:
                    st.info(
                        "Notify donors from **Requests & Responses** to track "
                        "donor response statistics here."
                    )

            # Chart row 3: Blood Bank Inventory by Blood Group & District Donor Count
            ch5, ch6 = st.columns(2)
            with ch5:
                st.markdown("**Blood Bank Stock by Blood Group (Litres)**")
                if inventory and total_stock_ml > 0:
                    inv_df = pd.DataFrame(
                        [
                            {
                                "Blood Group": i["blood_group"],
                                "Volume (mL)": int(i["volume_ml"]),
                                "Units": int(i["units"]),
                            }
                            for i in inventory
                        ]
                    )
                    inv_agg = inv_df.groupby("Blood Group", as_index=False).sum()
                    inv_agg["Volume (L)"] = (inv_agg["Volume (mL)"] / 1000.0).round(2)
                    chart_inv = (
                        alt.Chart(inv_agg)
                        .mark_bar(color="#8e0000", cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                        .encode(
                            x=alt.X("Blood Group:N", sort=BLOOD_GROUPS, title=None),
                            y=alt.Y("Volume (L):Q", title="Stock (Litres)"),
                            tooltip=[
                                "Blood Group",
                                "Units",
                                alt.Tooltip("Volume (mL):Q", format=","),
                                alt.Tooltip("Volume (L):Q", format=".2f"),
                            ],
                        )
                        .properties(height=280)
                    )
                    st.altair_chart(chart_inv, width="stretch")
                else:
                    st.info("Add blood bank stock under **Blood Banks** to view inventory charts.")

            with ch6:
                st.markdown("**District-wise Blood Volume Collected (Litres)**")
                if donations:
                    dist_vol_df = pd.DataFrame(
                        [
                            {
                                "District": normalize_district(d["district"]),
                                "Volume (mL)": int(d["volume_ml"]),
                            }
                            for d in donations
                        ]
                    )
                    dist_vol_agg = (
                        dist_vol_df.groupby("District", as_index=False)
                        .agg(
                            Donations=("Volume (mL)", "count"),
                            Total_mL=("Volume (mL)", "sum"),
                        )
                        .sort_values("Total_mL", ascending=False)
                    )
                    dist_vol_agg["Total_L"] = (dist_vol_agg["Total_mL"] / 1000.0).round(2)
                    chart_dist_vol = (
                        alt.Chart(dist_vol_agg)
                        .mark_bar(color="#d32f2f", cornerRadiusTopRight=4, cornerRadiusBottomRight=4)
                        .encode(
                            y=alt.Y("District:N", sort="-x", title=None),
                            x=alt.X("Total_L:Q", title="Collected (Litres)"),
                            tooltip=[
                                "District",
                                "Donations",
                                alt.Tooltip("Total_mL:Q", title="Total (mL)", format=","),
                                alt.Tooltip("Total_L:Q", title="Total (L)", format=".2f"),
                            ],
                        )
                        .properties(height=280)
                    )
                    st.altair_chart(chart_dist_vol, width="stretch")
                else:
                    st.info("No donation records yet to chart district-wise volume.")

            # --- District-wise donation statistics table ---
            st.divider()
            st.subheader("🗺️ District-wise Donation Statistics (Karnataka)")

            show_all_31 = st.checkbox(
                "Show all 31 Karnataka districts (including districts with zero activity)",
                value=False,
            )

            stats_map: dict[str, dict] = {}
            base_districts = KARNATAKA_DISTRICTS if show_all_31 else []
            for dist in base_districts:
                stats_map[dist] = {
                    "District": dist,
                    "Registered Donors": 0,
                    "Available Donors": 0,
                    "Blood Banks": 0,
                    "Emergency Requests": 0,
                    "Donations": 0,
                    "Total Volume (mL)": 0,
                }

            def _ensure_stat(dist_raw):
                dist = normalize_district(dist_raw)
                return stats_map.setdefault(
                    dist,
                    {
                        "District": dist,
                        "Registered Donors": 0,
                        "Available Donors": 0,
                        "Blood Banks": 0,
                        "Emergency Requests": 0,
                        "Donations": 0,
                        "Total Volume (mL)": 0,
                    },
                )

            for d in donors:
                entry = _ensure_stat(d["district"])
                entry["Registered Donors"] += 1
                if (
                    d["available"] == 1
                    and d["consent"] == 1
                    and d["needs_reconfirmation"] == 0
                ):
                    entry["Available Donors"] += 1

            for b in blood_banks:
                _ensure_stat(b["district"])["Blood Banks"] += 1

            for r in requests:
                dist_val = r["hospital_district"] or r["hospital_location"]
                _ensure_stat(dist_val)["Emergency Requests"] += 1

            for rec in donations:
                entry = _ensure_stat(rec["district"])
                entry["Donations"] += 1
                entry["Total Volume (mL)"] += int(rec["volume_ml"] or 0)

            if stats_map:
                dist_rows = []
                for entry in stats_map.values():
                    entry["Total Volume (L)"] = ml_to_litres(entry["Total Volume (mL)"])
                    dist_rows.append(entry)
                dist_stats_df = pd.DataFrame(dist_rows).sort_values(
                    by=["Total Volume (mL)", "Registered Donors", "District"],
                    ascending=[False, False, True],
                )
                st.dataframe(dist_stats_df, hide_index=True, width="stretch")

                # District-wise donor count bar chart
                active_donors_df = dist_stats_df[dist_stats_df["Registered Donors"] > 0]
                if not active_donors_df.empty:
                    chart_dist_donors = (
                        alt.Chart(active_donors_df)
                        .mark_bar(color="#c62828", cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                        .encode(
                            x=alt.X("District:N", sort="-y", title=None),
                            y=alt.Y("Registered Donors:Q", title="Registered Donors"),
                            tooltip=[
                                "District",
                                "Registered Donors",
                                "Available Donors",
                                "Donations",
                                "Total Volume (mL)",
                                "Total Volume (L)",
                            ],
                        )
                        .properties(height=280, title="Registered Donors by District")
                    )
                    st.altair_chart(chart_dist_donors, width="stretch")

                st.download_button(
                    "⬇️ Download District Statistics (CSV)",
                    data=dist_stats_df.to_csv(index=False).encode("utf-8"),
                    file_name=f"district_donation_stats_{date.today().isoformat()}.csv",
                    mime="text/csv",
                )
            else:
                st.info("No district statistics available yet.")

        # -------------------------------------------------------------------
        # TAB 2: DONORS
        # -------------------------------------------------------------------
        with tab_donors:
            st.subheader("🩸 Registered Donors")

            if donors:
                fc1, fc2 = st.columns(2)
                with fc1:
                    d_bg_filter = st.selectbox(
                        "Filter by Blood Group",
                        ["All"] + BLOOD_GROUPS,
                        key="admin_donor_bg_filter",
                    )
                with fc2:
                    d_dist_filter = st.selectbox(
                        "Filter by District",
                        ["All Districts"] + KARNATAKA_DISTRICTS + extra_districts,
                        key="admin_donor_dist_filter",
                    )

                filtered_donors = [
                    d
                    for d in donors
                    if (d_bg_filter == "All" or d["blood_group"] == d_bg_filter)
                    and (
                        d_dist_filter == "All Districts"
                        or normalize_district(d["district"]) == normalize_district(d_dist_filter)
                    )
                ]

                st.caption(f"Showing {len(filtered_donors)} of {len(donors)} donor(s)")

                for donor in filtered_donors:
                    with st.expander(
                        f"Donor #{donor['id']} - {donor['full_name']} ({donor['blood_group']} • {normalize_district(donor['district'])})"
                    ):
                        c1, c2 = st.columns(2)
                        with c1:
                            st.write(f"**Age:** {donor['age']}")
                            st.write(f"**Blood Group:** {donor['blood_group']}")
                            st.write(f"**Mobile:** {donor['mobile']}")
                            st.write(f"**State:** {donor['state']}")
                        with c2:
                            st.write(
                                f"**District:** {normalize_district(donor['district'])}"
                            )
                            st.write(f"**Area:** {donor['area']}")
                            st.write(
                                f"**Last Donation:** {donor['last_donation_date'] or 'Not recorded'}"
                            )
                            st.write(
                                f"**Last Confirmed:** {donor['last_confirmed_at'] or 'Never'}"
                            )
                            st.write(
                                f"**Consent:** {'Yes' if donor['consent'] else 'No'}"
                            )

                        if donor["needs_reconfirmation"]:
                            st.warning("⚠️ Status: Needs Reconfirmation")
                        elif donor["available"]:
                            st.success("✅ Status: Available")
                        else:
                            st.info("Status: Unavailable")

                st.divider()
                st.subheader("Update Donor Availability")

                donor_options = {
                    f"#{d['id']} - {d['full_name']} ({d['blood_group']} • {normalize_district(d['district'])})": d
                    for d in donors
                }
                selected_donor_name = st.selectbox(
                    "Select Donor",
                    list(donor_options.keys()),
                    key="admin_update_donor_sel",
                )
                selected_donor = donor_options[selected_donor_name]
                new_availability = st.selectbox(
                    "Set Availability",
                    ["Available", "Unavailable"],
                    index=0 if selected_donor["available"] else 1,
                    key="admin_update_donor_avail",
                )

                if st.button("Update Donor Availability"):
                    status_value = 1 if new_availability == "Available" else 0
                    now_iso = datetime.now().isoformat(timespec="seconds")
                    c = get_connection()
                    if status_value == 1:
                        c.execute(
                            """
                            UPDATE donors
                            SET available = 1, needs_reconfirmation = 0, last_confirmed_at = ?
                            WHERE id = ?
                            """,
                            (now_iso, selected_donor["id"]),
                        )
                    else:
                        c.execute(
                            "UPDATE donors SET available = 0 WHERE id = ?",
                            (selected_donor["id"],),
                        )
                    c.execute(
                        """
                        INSERT INTO availability_history (donor_id, availability)
                        VALUES (?, ?)
                        """,
                        (selected_donor["id"], status_value),
                    )
                    c.commit()
                    c.close()
                    st.success("Donor availability updated!")
                    st.rerun()
            else:
                st.info("No donors registered yet.")

        # -------------------------------------------------------------------
        # TAB 3: EMERGENCY REQUESTS, BLOOD BANK COORDINATION & DONOR RESPONSES
        # -------------------------------------------------------------------
        with tab_requests:
            st.subheader("🚨 Emergency Blood Requests & Donor Response Tracking")

            if requests:
                bank_choices = {"None / Not Assigned": None}
                for b in blood_banks:
                    bank_choices[
                        f"#{b['id']} - {b['name']} ({normalize_district(b['district'])})"
                    ] = b["id"]

                for req in requests:
                    req_dist = normalize_district(
                        req["hospital_district"] or req["hospital_location"]
                    )
                    est_ml = req["estimated_volume_ml"] or (
                        req["units"] * DEFAULT_ML_PER_UNIT
                    )
                    req_responses = [
                        r for r in responses if r["request_id"] == req["id"]
                    ]
                    n_total = len(req_responses)
                    n_acc = sum(
                        1 for r in req_responses if r["response_status"] == "Accepted"
                    )
                    n_don = sum(
                        1 for r in req_responses if r["response_status"] == "Donated"
                    )
                    n_dec = sum(
                        1 for r in req_responses if r["response_status"] == "Declined"
                    )
                    n_pen = sum(
                        1 for r in req_responses if r["response_status"] == "Pending"
                    )

                    title = (
                        f"Request #{req['id']} — {req['blood_group']} • {req_dist} • "
                        f"{req['emergency_level']} • {req['status']} "
                        f"({n_acc + n_don}/{n_total} accepted)"
                    )
                    with st.expander(title):
                        ic1, ic2 = st.columns(2)
                        with ic1:
                            st.write(f"**Patient:** {req['patient_name']}")
                            st.write(f"**Blood Group:** {req['blood_group']}")
                            st.write(
                                f"**Units / Est. Volume:** {req['units']} unit(s) "
                                f"(~{format_volume(est_ml)})"
                            )
                            st.write(f"**Emergency Level:** {req['emergency_level']}")
                        with ic2:
                            st.write(f"**Hospital:** {req['hospital_name']}")
                            st.write(f"**District:** {req_dist}")
                            st.write(f"**Location:** {req['hospital_location']}")
                            st.write(f"**Contact:** {req['contact_number']}")
                            st.write(f"**Required Date:** {req['required_date']}")

                        st.markdown("---")
                        st.markdown("**1. Request Status & Blood Bank Coordination**")

                        cc1, cc2 = st.columns(2)
                        with cc1:
                            status_index = (
                                REQUEST_STATUSES.index(req["status"])
                                if req["status"] in REQUEST_STATUSES
                                else 0
                            )
                            new_status = st.selectbox(
                                "Request Status",
                                REQUEST_STATUSES,
                                index=status_index,
                                key=f"status_{req['id']}",
                            )
                            coord_curr = req["coordination_status"] or "Not Assigned"
                            coord_idx = (
                                COORDINATION_STATUSES.index(coord_curr)
                                if coord_curr in COORDINATION_STATUSES
                                else 0
                            )
                            new_coord_status = st.selectbox(
                                "Blood Bank Coordination Status",
                                COORDINATION_STATUSES,
                                index=coord_idx,
                                key=f"coord_status_{req['id']}",
                            )
                        with cc2:
                            bank_keys = list(bank_choices.keys())
                            curr_bank_idx = 0
                            for idx, label in enumerate(bank_keys):
                                if bank_choices[label] == req["assigned_blood_bank_id"]:
                                    curr_bank_idx = idx
                                    break
                            selected_bank_label = st.selectbox(
                                "Assign Blood Bank",
                                bank_keys,
                                index=curr_bank_idx,
                                key=f"assign_bank_{req['id']}",
                            )
                            new_coord_notes = st.text_input(
                                "Coordination Notes",
                                value=req["coordination_notes"] or "",
                                key=f"coord_notes_{req['id']}",
                                placeholder="e.g., 2 units reserved, pickup at 4 PM",
                            )

                        if st.button(
                            "Save Status & Coordination",
                            key=f"save_req_{req['id']}",
                        ):
                            c = get_connection()
                            c.execute(
                                """
                                UPDATE emergency_requests
                                SET status = ?,
                                    assigned_blood_bank_id = ?,
                                    coordination_status = ?,
                                    coordination_notes = ?
                                WHERE id = ?
                                """,
                                (
                                    new_status,
                                    bank_choices[selected_bank_label],
                                    new_coord_status,
                                    new_coord_notes.strip(),
                                    req["id"],
                                ),
                            )
                            c.commit()
                            c.close()
                            st.success("Request status and blood bank coordination saved!")
                            st.rerun()

                        st.markdown("---")
                        st.markdown("**2. Donor Response Tracking**")

                        rm1, rm2, rm3, rm4, rm5 = st.columns(5)
                        rm1.metric("Notified", n_total)
                        rm2.metric("Pending", n_pen)
                        rm3.metric("Accepted", n_acc)
                        rm4.metric("Donated", n_don)
                        rm5.metric("Declined", n_dec)

                        match_all_dist = st.checkbox(
                            "Include available donors from all districts (same blood group)",
                            key=f"match_all_{req['id']}",
                        )
                        nc1, nc2 = st.columns(2)
                        with nc1:
                            if st.button(
                                "📣 Notify Matching Donors",
                                key=f"notify_btn_{req['id']}",
                                width="stretch",
                            ):
                                c = get_connection()
                                if match_all_dist:
                                    matches = c.execute(
                                        """
                                        SELECT id FROM donors
                                        WHERE blood_group = ?
                                          AND available = 1
                                          AND consent = 1
                                          AND needs_reconfirmation = 0
                                        """,
                                        (req["blood_group"],),
                                    ).fetchall()
                                else:
                                    aliases = district_query_aliases(req_dist)
                                    ph = ",".join("?" for _ in aliases)
                                    matches = c.execute(
                                        f"""
                                        SELECT id FROM donors
                                        WHERE blood_group = ?
                                          AND LOWER(TRIM(district)) IN ({ph})
                                          AND available = 1
                                          AND consent = 1
                                          AND needs_reconfirmation = 0
                                        """,
                                        (req["blood_group"], *aliases),
                                    ).fetchall()

                                added = 0
                                for m in matches:
                                    cur = c.execute(
                                        """
                                        INSERT OR IGNORE INTO emergency_request_responses
                                            (request_id, donor_id, response_status)
                                        VALUES (?, ?, 'Pending')
                                        """,
                                        (req["id"], m["id"]),
                                    )
                                    added += cur.rowcount
                                c.commit()
                                c.close()
                                if matches:
                                    st.success(
                                        f"Found {len(matches)} matching donor(s); added {added} new alert(s)."
                                    )
                                    st.rerun()
                                else:
                                    st.warning(
                                        f"No available {req['blood_group']} donors found in {req_dist}. "
                                        "Try checking 'Include available donors from all districts'."
                                    )

                        with nc2:
                            if donors:
                                manual_donor_map = {
                                    f"#{d['id']} {d['full_name']} ({d['blood_group']}, {normalize_district(d['district'])})": d["id"]
                                    for d in donors
                                }
                                picked_label = st.selectbox(
                                    "Or manually add donor to notify list",
                                    list(manual_donor_map.keys()),
                                    key=f"manual_donor_{req['id']}",
                                )
                                if st.button(
                                    "Add Donor Alert",
                                    key=f"manual_add_btn_{req['id']}",
                                ):
                                    c = get_connection()
                                    c.execute(
                                        """
                                        INSERT OR IGNORE INTO emergency_request_responses
                                            (request_id, donor_id, response_status)
                                        VALUES (?, ?, 'Pending')
                                        """,
                                        (req["id"], manual_donor_map[picked_label]),
                                    )
                                    c.commit()
                                    c.close()
                                    st.success("Donor added to response tracker!")
                                    st.rerun()

                        if req_responses:
                            for rr in req_responses:
                                rc1, rc2, rc3, rc4 = st.columns([2.2, 1.4, 2, 1])
                                with rc1:
                                    st.write(
                                        f"**{rr['donor_name']}** ({rr['blood_group']})  \n"
                                        f"📞 {rr['donor_mobile']} • {normalize_district(rr['donor_district'])}"
                                    )
                                with rc2:
                                    r_idx = (
                                        RESPONSE_STATUSES.index(rr["response_status"])
                                        if rr["response_status"] in RESPONSE_STATUSES
                                        else 0
                                    )
                                    upd_r_status = st.selectbox(
                                        "Status",
                                        RESPONSE_STATUSES,
                                        index=r_idx,
                                        key=f"rr_status_{rr['id']}",
                                        label_visibility="collapsed",
                                    )
                                with rc3:
                                    upd_r_note = st.text_input(
                                        "Note",
                                        value=rr["response_note"] or "",
                                        key=f"rr_note_{rr['id']}",
                                        placeholder="Response note...",
                                        label_visibility="collapsed",
                                    )
                                with rc4:
                                    if st.button("Save", key=f"rr_save_{rr['id']}"):
                                        now_iso = datetime.now().isoformat(
                                            timespec="seconds"
                                        )
                                        c = get_connection()
                                        c.execute(
                                            """
                                            UPDATE emergency_request_responses
                                            SET response_status = ?,
                                                response_note = ?,
                                                responded_at = ?,
                                                updated_at = ?
                                            WHERE id = ?
                                            """,
                                            (
                                                upd_r_status,
                                                upd_r_note.strip(),
                                                now_iso
                                                if upd_r_status != "Pending"
                                                else None,
                                                now_iso,
                                                rr["id"],
                                            ),
                                        )
                                        c.commit()
                                        c.close()
                                        st.success("Saved!")
                                        st.rerun()
                        else:
                            st.info("No donors notified for this request yet.")

                # All responses summary table + CSV
                if responses:
                    st.divider()
                    st.subheader("All Donor Responses Summary")
                    total_r = len(responses)
                    responded_r = sum(
                        1 for r in responses if r["response_status"] != "Pending"
                    )
                    rate = (responded_r / total_r * 100.0) if total_r else 0.0
                    sm1, sm2, sm3 = st.columns(3)
                    sm1.metric("Total Alerts Sent", total_r)
                    sm2.metric("Responses Received", responded_r)
                    sm3.metric("Response Rate", f"{rate:.1f}%")

                    all_resp_df = pd.DataFrame(
                        [
                            {
                                "Request ID": r["request_id"],
                                "Patient": r["patient_name"],
                                "Hospital": r["hospital_name"],
                                "Donor": r["donor_name"],
                                "Blood Group": r["blood_group"],
                                "District": normalize_district(r["donor_district"]),
                                "Status": r["response_status"],
                                "Note": r["response_note"] or "",
                                "Responded At": r["responded_at"] or "—",
                            }
                            for r in responses
                        ]
                    )
                    st.dataframe(all_resp_df, hide_index=True, width="stretch")
                    st.download_button(
                        "⬇️ Download Donor Responses (CSV)",
                        data=all_resp_df.to_csv(index=False).encode("utf-8"),
                        file_name=f"donor_responses_{date.today().isoformat()}.csv",
                        mime="text/csv",
                    )
            else:
                st.info("No emergency requests available.")

        # -------------------------------------------------------------------
        # TAB 4: ACTUAL BLOOD DONATION RECORDS (mL & L)
        # -------------------------------------------------------------------
        with tab_donations:
            st.subheader("💉 Actual Blood Donation Records")
            st.write(
                "Record completed blood donations with exact quantity in "
                "**millilitres (mL)** — automatically tracked in **litres (L)**."
            )

            donor_source = st.radio(
                "Donor Source",
                ["Registered Donor", "Walk-in / Camp Donor"],
                horizontal=True,
                key="don_source_radio",
            )

            with st.form("record_donation_form"):
                fc1, fc2 = st.columns(2)
                with fc1:
                    if donor_source == "Registered Donor" and donors:
                        reg_donor_map = {
                            f"#{d['id']} - {d['full_name']} ({d['blood_group']} • {normalize_district(d['district'])})": d
                            for d in donors
                        }
                        picked_reg = st.selectbox(
                            "Select Registered Donor",
                            list(reg_donor_map.keys()),
                        )
                        chosen_d = reg_donor_map[picked_reg]
                        don_donor_id = chosen_d["id"]
                        don_donor_name = chosen_d["full_name"]
                        default_bg_idx = (
                            BLOOD_GROUPS.index(chosen_d["blood_group"])
                            if chosen_d["blood_group"] in BLOOD_GROUPS
                            else 0
                        )
                        norm_d_dist = normalize_district(chosen_d["district"])
                        default_dist_idx = (
                            KARNATAKA_DISTRICTS.index(norm_d_dist)
                            if norm_d_dist in KARNATAKA_DISTRICTS
                            else 0
                        )
                    else:
                        if donor_source == "Registered Donor" and not donors:
                            st.info("No registered donors yet; recording as walk-in.")
                        don_donor_id = None
                        don_donor_name = st.text_input("Donor Full Name")
                        default_bg_idx = 0
                        default_dist_idx = KARNATAKA_DISTRICTS.index("Gadag")

                    don_bg = st.selectbox(
                        "Blood Group",
                        BLOOD_GROUPS,
                        index=default_bg_idx,
                    )
                    don_district = st.selectbox(
                        "Donation District (Karnataka)",
                        KARNATAKA_DISTRICTS,
                        index=default_dist_idx,
                    )
                    don_date = st.date_input("Donation Date", value=date.today())

                with fc2:
                    vol_preset = st.selectbox(
                        "Blood Bag Preset",
                        ["350 mL (Standard 1 Unit)", "450 mL (Large 1 Unit)", "Custom mL"],
                    )
                    custom_ml = st.number_input(
                        "Exact Volume (mL) — used for Custom mL",
                        min_value=50,
                        max_value=1000,
                        value=350,
                        step=50,
                    )
                    don_component = st.selectbox("Component Type", COMPONENT_TYPES)

                    bb_map = {"None / Direct Hospital": None}
                    for b in blood_banks:
                        bb_map[
                            f"#{b['id']} - {b['name']} ({normalize_district(b['district'])})"
                        ] = b["id"]
                    don_bb_label = st.selectbox("Blood Bank (optional)", list(bb_map.keys()))

                    req_map = {"None / Voluntary Donation": None}
                    for r in requests:
                        req_map[
                            f"#{r['id']} - {r['patient_name']} ({r['blood_group']})"
                        ] = r["id"]
                    don_req_label = st.selectbox(
                        "Linked Emergency Request (optional)",
                        list(req_map.keys()),
                    )

                don_notes = st.text_input(
                    "Camp / Hospital / Location Notes (optional)"
                )

                opt_c1, opt_c2 = st.columns(2)
                with opt_c1:
                    update_last_don = st.checkbox(
                        "Update donor's last donation date",
                        value=True,
                    )
                with opt_c2:
                    add_to_bank_stock = st.checkbox(
                        "Add donated volume to selected blood bank stock",
                        value=True,
                    )

                submit_don = st.form_submit_button(
                    "Record Actual Donation",
                    width="stretch",
                )

            if submit_don:
                if vol_preset.startswith("350"):
                    final_ml = 350
                    final_units = 1.0
                elif vol_preset.startswith("450"):
                    final_ml = 450
                    final_units = 1.0
                else:
                    final_ml = int(custom_ml)
                    final_units = round(final_ml / DEFAULT_ML_PER_UNIT, 2)

                if not don_donor_name.strip():
                    st.error("Please enter the donor name.")
                else:
                    chosen_bb_id = bb_map[don_bb_label]
                    chosen_req_id = req_map[don_req_label]
                    c = get_connection()
                    try:
                        c.execute(
                            """
                            INSERT INTO donation_records (
                                donor_id, donor_name, blood_bank_id, request_id,
                                blood_group, district, donation_date, volume_ml,
                                units, component_type, location_notes, recorded_by
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Admin')
                            """,
                            (
                                don_donor_id,
                                don_donor_name.strip(),
                                chosen_bb_id,
                                chosen_req_id,
                                don_bg,
                                don_district,
                                don_date.isoformat(),
                                final_ml,
                                final_units,
                                don_component,
                                don_notes.strip(),
                            ),
                        )

                        if don_donor_id and update_last_don:
                            c.execute(
                                "UPDATE donors SET last_donation_date = ? WHERE id = ?",
                                (don_date.isoformat(), don_donor_id),
                            )

                        if chosen_bb_id and add_to_bank_stock:
                            ensure_blood_bank_inventory(c, chosen_bb_id)
                            now_iso = datetime.now().isoformat(timespec="seconds")
                            c.execute(
                                """
                                UPDATE blood_bank_inventory
                                SET units = units + ?,
                                    volume_ml = volume_ml + ?,
                                    updated_at = ?
                                WHERE blood_bank_id = ? AND blood_group = ?
                                """,
                                (
                                    max(1, int(round(final_units))),
                                    final_ml,
                                    now_iso,
                                    chosen_bb_id,
                                    don_bg,
                                ),
                            )

                        if don_donor_id and chosen_req_id:
                            now_iso = datetime.now().isoformat(timespec="seconds")
                            c.execute(
                                """
                                INSERT INTO emergency_request_responses
                                    (request_id, donor_id, response_status, response_note, responded_at, updated_at)
                                VALUES (?, ?, 'Donated', ?, ?, ?)
                                ON CONFLICT(request_id, donor_id) DO UPDATE SET
                                    response_status = 'Donated',
                                    responded_at = excluded.responded_at,
                                    updated_at = excluded.updated_at
                                """,
                                (
                                    chosen_req_id,
                                    don_donor_id,
                                    f"Donated {format_volume(final_ml)}",
                                    now_iso,
                                    now_iso,
                                ),
                            )

                        c.commit()
                        st.success(
                            f"Donation recorded: **{format_volume(final_ml)}** "
                            f"({don_bg}) from {don_donor_name.strip()}!"
                        )
                        st.rerun()
                    except Exception as e:
                        c.rollback()
                        st.error(f"Could not save donation record: {e}")
                    finally:
                        c.close()

            st.divider()
            st.subheader("Donation History Log")

            if donations:
                dm1, dm2, dm3 = st.columns(3)
                dm1.metric("Total Records", len(donations))
                dm2.metric("Total Millilitres", f"{total_collected_ml:,} mL")
                dm3.metric("Total Litres", f"{ml_to_litres(total_collected_ml):.2f} L")

                don_df = pd.DataFrame(
                    [
                        {
                            "ID": d["id"],
                            "Date": d["donation_date"],
                            "Donor": d["donor_name"],
                            "Blood Group": d["blood_group"],
                            "Component": d["component_type"],
                            "District": normalize_district(d["district"]),
                            "Blood Bank": d["blood_bank_name"] or "—",
                            "Units": d["units"],
                            "Volume (mL)": int(d["volume_ml"]),
                            "Volume (L)": ml_to_litres(d["volume_ml"]),
                            "Notes": d["location_notes"] or "",
                        }
                        for d in donations
                    ]
                )
                st.dataframe(don_df, hide_index=True, width="stretch")

                dc_dl, dc_del = st.columns([2, 2])
                with dc_dl:
                    st.download_button(
                        "⬇️ Download All Donation Records (CSV)",
                        data=don_df.to_csv(index=False).encode("utf-8"),
                        file_name=f"blood_donations_{date.today().isoformat()}.csv",
                        mime="text/csv",
                    )
                with dc_del:
                    del_map = {
                        f"#{d['id']} - {d['donor_name']} ({d['blood_group']}, {d['volume_ml']} mL on {d['donation_date']})": d["id"]
                        for d in donations
                    }
                    del_pick = st.selectbox(
                        "Select record to delete (if entered by mistake)",
                        list(del_map.keys()),
                        key="del_don_sel",
                    )
                    if st.button("🗑️ Delete Selected Record", key="del_don_btn"):
                        c = get_connection()
                        c.execute(
                            "DELETE FROM donation_records WHERE id = ?",
                            (del_map[del_pick],),
                        )
                        c.commit()
                        c.close()
                        st.warning("Donation record deleted.")
                        st.rerun()
            else:
                st.info("No actual blood donations recorded yet.")

        # -------------------------------------------------------------------
        # TAB 5: BLOOD BANKS MANAGEMENT
        # -------------------------------------------------------------------
        with tab_banks:
            st.subheader("🏥 Blood Bank Management & Inventory")

            with st.expander("➕ Register New Blood Bank", expanded=(len(blood_banks) == 0)):
                with st.form("add_blood_bank_form"):
                    bc1, bc2 = st.columns(2)
                    with bc1:
                        bb_name = st.text_input("Blood Bank Name")
                        bb_type = st.selectbox("Type", BLOOD_BANK_TYPES)
                        bb_district = st.selectbox(
                            "District (Karnataka)",
                            KARNATAKA_DISTRICTS,
                            index=KARNATAKA_DISTRICTS.index("Gadag"),
                        )
                        bb_area = st.text_input("Area / Town")
                    with bc2:
                        bb_contact = st.text_input("Contact Number (10-12 digits)")
                        bb_email = st.text_input("Email (optional)")
                        bb_license = st.text_input("License Number (optional)")
                        bb_hours = st.text_input("Operating Hours", value="24x7")
                    bb_address = st.text_input("Full Address (optional)")
                    bb_notes = st.text_input("Notes (optional)")
                    bb_verified = st.checkbox("Mark as Verified", value=True)
                    add_bb_btn = st.form_submit_button(
                        "Add Blood Bank",
                        width="stretch",
                    )

                if add_bb_btn:
                    if not bb_name.strip():
                        st.error("Please enter the blood bank name.")
                    elif not bb_contact.strip().isdigit() or not (
                        10 <= len(bb_contact.strip()) <= 12
                    ):
                        st.error("Enter a valid 10 to 12 digit phone number.")
                    else:
                        c = get_connection()
                        try:
                            cur = c.execute(
                                """
                                INSERT INTO blood_banks (
                                    name, bank_type, district, area, address,
                                    contact_number, email, license_number,
                                    operating_hours, is_verified, notes
                                )
                                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                                """,
                                (
                                    bb_name.strip(),
                                    bb_type,
                                    bb_district,
                                    bb_area.strip(),
                                    bb_address.strip(),
                                    bb_contact.strip(),
                                    bb_email.strip() or None,
                                    bb_license.strip() or None,
                                    bb_hours.strip() or "24x7",
                                    int(bb_verified),
                                    bb_notes.strip() or None,
                                ),
                            )
                            ensure_blood_bank_inventory(c, cur.lastrowid)
                            c.commit()
                            st.success(f"Blood bank '{bb_name.strip()}' added!")
                            st.rerun()
                        except Exception as e:
                            c.rollback()
                            st.error(f"Could not add blood bank: {e}")
                        finally:
                            c.close()

            st.divider()

            if blood_banks:
                for b in blood_banks:
                    b_inv = [i for i in inventory if i["blood_bank_id"] == b["id"]]
                    b_total_ml = sum(int(i["volume_ml"] or 0) for i in b_inv)
                    b_total_units = sum(int(i["units"] or 0) for i in b_inv)

                    with st.expander(
                        f"🏥 #{b['id']} {b['name']} — {normalize_district(b['district'])} "
                        f"({b_total_units} units | {format_volume(b_total_ml)})"
                    ):
                        st.write(
                            f"**Type:** {b['bank_type']} | **Phone:** {b['contact_number']} | "
                            f"**Hours:** {b['operating_hours']} | "
                            f"**License:** {b['license_number'] or '—'}"
                        )
                        if b["address"]:
                            st.write(f"**Address:** {b['address']}")

                        inv_df = pd.DataFrame(
                            [
                                {
                                    "Blood Group": i["blood_group"],
                                    "Units": int(i["units"]),
                                    "Volume (mL)": int(i["volume_ml"]),
                                    "Volume (L)": ml_to_litres(i["volume_ml"]),
                                    "Updated": i["updated_at"],
                                }
                                for i in sorted(b_inv, key=lambda x: x["blood_group"])
                            ]
                        )
                        st.dataframe(inv_df, hide_index=True, width="stretch")

                        st.markdown("**Update Blood Group Stock**")
                        uc1, uc2, uc3, uc4 = st.columns([1.4, 1.2, 1.4, 1.2])
                        with uc1:
                            upd_bg = st.selectbox(
                                "Blood Group",
                                BLOOD_GROUPS,
                                key=f"inv_bg_{b['id']}",
                            )
                        with uc2:
                            upd_units = st.number_input(
                                "Units",
                                min_value=0,
                                max_value=5000,
                                value=0,
                                key=f"inv_units_{b['id']}",
                            )
                        with uc3:
                            upd_ml = st.number_input(
                                "Volume (mL)",
                                min_value=0,
                                max_value=5000000,
                                value=int(upd_units) * DEFAULT_ML_PER_UNIT,
                                step=50,
                                key=f"inv_ml_{b['id']}",
                                help="Defaults to Units × 350 mL. Edit to enter exact mL.",
                            )
                        with uc4:
                            st.write("")
                            st.write("")
                            if st.button("Update Stock", key=f"inv_save_{b['id']}"):
                                now_iso = datetime.now().isoformat(timespec="seconds")
                                c = get_connection()
                                ensure_blood_bank_inventory(c, b["id"])
                                c.execute(
                                    """
                                    UPDATE blood_bank_inventory
                                    SET units = ?, volume_ml = ?, updated_at = ?
                                    WHERE blood_bank_id = ? AND blood_group = ?
                                    """,
                                    (int(upd_units), int(upd_ml), now_iso, b["id"], upd_bg),
                                )
                                c.commit()
                                c.close()
                                st.success(
                                    f"Updated {upd_bg} to {upd_units} unit(s) / {format_volume(upd_ml)}"
                                )
                                st.rerun()

                        if st.button("🗑️ Delete Blood Bank", key=f"del_bb_{b['id']}"):
                            c = get_connection()
                            c.execute("DELETE FROM blood_banks WHERE id = ?", (b["id"],))
                            c.commit()
                            c.close()
                            st.warning("Blood bank deleted.")
                            st.rerun()
            else:
                st.info("No blood banks registered yet. Add one above to get started.")

        # -------------------------------------------------------------------
        # TAB 6: MONTHLY BLOOD COLLECTION REPORTS
        # -------------------------------------------------------------------
        with tab_reports:
            st.subheader("📄 Monthly Blood Collection Reports")
            st.write(
                "Generate, view, and download monthly collection reports in "
                "**millilitres (mL)** and **litres (L)** across Karnataka districts."
            )

            if donations:
                don_all_df = pd.DataFrame(
                    [
                        {
                            "id": d["id"],
                            "Date": d["donation_date"],
                            "Year": int(str(d["donation_date"])[:4]),
                            "MonthNum": int(str(d["donation_date"])[5:7]),
                            "Month": str(d["donation_date"])[:7],
                            "Donor": d["donor_name"],
                            "Donor ID": d["donor_id"],
                            "Blood Group": d["blood_group"],
                            "Component": d["component_type"],
                            "District": normalize_district(d["district"]),
                            "Blood Bank": d["blood_bank_name"] or "Direct / Camp",
                            "Units": float(d["units"]),
                            "Volume (mL)": int(d["volume_ml"]),
                            "Volume (L)": ml_to_litres(d["volume_ml"]),
                        }
                        for d in donations
                    ]
                )

                years = sorted(don_all_df["Year"].unique().tolist(), reverse=True)
                rf1, rf2, rf3, rf4 = st.columns(4)
                with rf1:
                    rep_year = st.selectbox("Year", ["All Years"] + years, key="rep_year")
                with rf2:
                    rep_month = st.selectbox(
                        "Month",
                        ["All Months"] + MONTH_NAMES,
                        key="rep_month",
                    )
                with rf3:
                    rep_dist = st.selectbox(
                        "District",
                        ["All Districts"] + KARNATAKA_DISTRICTS + extra_districts,
                        key="rep_dist",
                    )
                with rf4:
                    rep_bg = st.selectbox(
                        "Blood Group",
                        ["All Blood Groups"] + BLOOD_GROUPS,
                        key="rep_bg",
                    )

                fdf = don_all_df.copy()
                if rep_year != "All Years":
                    fdf = fdf[fdf["Year"] == int(rep_year)]
                if rep_month != "All Months":
                    m_num = MONTH_NAMES.index(rep_month) + 1
                    fdf = fdf[fdf["MonthNum"] == m_num]
                if rep_dist != "All Districts":
                    fdf = fdf[fdf["District"] == normalize_district(rep_dist)]
                if rep_bg != "All Blood Groups":
                    fdf = fdf[fdf["Blood Group"] == rep_bg]

                if not fdf.empty:
                    tot_ml = int(fdf["Volume (mL)"].sum())
                    tot_l = ml_to_litres(tot_ml)
                    avg_ml = int(round(fdf["Volume (mL)"].mean()))
                    uniq_donors = fdf["Donor"].nunique()

                    rk1, rk2, rk3, rk4, rk5 = st.columns(5)
                    rk1.metric("Donations", len(fdf))
                    rk2.metric("Total (mL)", f"{tot_ml:,} mL")
                    rk3.metric("Total (L)", f"{tot_l:.2f} L")
                    rk4.metric("Avg / Donation", f"{avg_ml} mL")
                    rk5.metric("Unique Donors", uniq_donors)

                    st.markdown("**Monthly Summary Table**")
                    monthly_rows = []
                    for m_key, grp in fdf.groupby("Month"):
                        m_ml = int(grp["Volume (mL)"].sum())
                        top_bg = grp["Blood Group"].mode().iloc[0]
                        top_dist = grp["District"].mode().iloc[0]
                        monthly_rows.append(
                            {
                                "Month": m_key,
                                "Donations": len(grp),
                                "Total Units": round(float(grp["Units"].sum()), 2),
                                "Total Volume (mL)": m_ml,
                                "Total Volume (L)": ml_to_litres(m_ml),
                                "Avg (mL)": int(round(grp["Volume (mL)"].mean())),
                                "Top Blood Group": top_bg,
                                "Top District": top_dist,
                            }
                        )
                    monthly_summary_df = pd.DataFrame(monthly_rows).sort_values(
                        "Month", ascending=False
                    )
                    st.dataframe(monthly_summary_df, hide_index=True, width="stretch")

                    # Chart inside Monthly Reports
                    m_chart = (
                        alt.Chart(monthly_summary_df.sort_values("Month"))
                        .mark_bar(color="#c62828", cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
                        .encode(
                            x=alt.X("Month:N", title="Month"),
                            y=alt.Y("Total Volume (L):Q", title="Volume (Litres)"),
                            tooltip=[
                                "Month",
                                "Donations",
                                "Total Volume (mL)",
                                "Total Volume (L)",
                                "Top Blood Group",
                                "Top District",
                            ],
                        )
                        .properties(height=260, title="Monthly Collection Volume (Litres)")
                    )
                    st.altair_chart(m_chart, width="stretch")

                    bc_col, dc_col = st.columns(2)
                    with bc_col:
                        st.markdown("**By Blood Group**")
                        bg_sum = (
                            fdf.groupby("Blood Group", as_index=False)
                            .agg(
                                Donations=("id", "count"),
                                Total_mL=("Volume (mL)", "sum"),
                            )
                            .sort_values("Total_mL", ascending=False)
                        )
                        bg_sum["Total_L"] = (bg_sum["Total_mL"] / 1000.0).round(2)
                        bg_sum.columns = [
                            "Blood Group",
                            "Donations",
                            "Total (mL)",
                            "Total (L)",
                        ]
                        st.dataframe(bg_sum, hide_index=True, width="stretch")

                    with dc_col:
                        st.markdown("**By District**")
                        ds_sum = (
                            fdf.groupby("District", as_index=False)
                            .agg(
                                Donations=("id", "count"),
                                Total_mL=("Volume (mL)", "sum"),
                            )
                            .sort_values("Total_mL", ascending=False)
                        )
                        ds_sum["Total_L"] = (ds_sum["Total_mL"] / 1000.0).round(2)
                        ds_sum.columns = [
                            "District",
                            "Donations",
                            "Total (mL)",
                            "Total (L)",
                        ]
                        st.dataframe(ds_sum, hide_index=True, width="stretch")

                    dl1, dl2 = st.columns(2)
                    with dl1:
                        st.download_button(
                            "⬇️ Download Monthly Summary (CSV)",
                            data=monthly_summary_df.to_csv(index=False).encode("utf-8"),
                            file_name=f"monthly_summary_report_{date.today().isoformat()}.csv",
                            mime="text/csv",
                            width="stretch",
                        )
                    with dl2:
                        export_detail = fdf.drop(columns=["Year", "MonthNum"])
                        st.download_button(
                            "⬇️ Download Detailed Records (CSV)",
                            data=export_detail.to_csv(index=False).encode("utf-8"),
                            file_name=f"monthly_detailed_donations_{date.today().isoformat()}.csv",
                            mime="text/csv",
                            width="stretch",
                        )
                else:
                    st.warning("No donation records match the selected filters.")
            else:
                st.info(
                    "No donation records yet. Once you record actual donations in "
                    "**Donation Records**, monthly reports and CSV downloads will appear here."
                )

        # -------------------------------------------------------------------
        # TAB 7: MEDICAL DOCUMENT REVIEW
        # -------------------------------------------------------------------
        with tab_docs:
            st.subheader("📁 Medical Document Verification")
            if medical_docs:
                for doc in medical_docs:
                    with st.expander(
                        f"#{doc['id']} — {doc['donor_name']} ({doc['blood_group']}) — "
                        f"{doc['filename']} [{doc['review_status']}]"
                    ):
                        st.write(f"**District:** {normalize_district(doc['district'])}")
                        st.write(f"**Uploaded:** {doc['uploaded_at']}")
                        st.download_button(
                            "⬇️ Download Document",
                            data=doc["file_data"],
                            file_name=doc["filename"],
                            mime=doc["file_type"],
                            key=f"admin_dl_doc_{doc['id']}",
                        )
                        rev_statuses = ["Pending Review", "Approved", "Needs Resubmission", "Rejected"]
                        rev_idx = (
                            rev_statuses.index(doc["review_status"])
                            if doc["review_status"] in rev_statuses
                            else 0
                        )
                        new_rev_status = st.selectbox(
                            "Review Status",
                            rev_statuses,
                            index=rev_idx,
                            key=f"admin_doc_stat_{doc['id']}",
                        )
                        new_rev_notes = st.text_input(
                            "Review Notes",
                            value=doc["review_notes"] or "",
                            key=f"admin_doc_note_{doc['id']}",
                        )
                        if st.button("Save Review", key=f"admin_doc_save_{doc['id']}"):
                            c = get_connection()
                            c.execute(
                                """
                                UPDATE medical_documents
                                SET review_status = ?,
                                    review_notes = ?,
                                    reviewer_name = 'Admin',
                                    reviewed_at = ?
                                WHERE id = ?
                                """,
                                (
                                    new_rev_status,
                                    new_rev_notes.strip(),
                                    datetime.now().isoformat(timespec="seconds"),
                                    doc["id"],
                                ),
                            )
                            c.commit()
                            c.close()
                            st.success("Document review updated!")
                            st.rerun()
            else:
                st.info("No medical documents uploaded yet.")
