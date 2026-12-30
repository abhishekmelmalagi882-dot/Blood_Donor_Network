# Community Blood Donor Network

A mobile-friendly **Streamlit** web platform (with optional **FastAPI** backend) for coordinating voluntary blood donors, blood banks, emergency requests, and blood collection analytics across **Karnataka's 31 districts**.

## Key Features
- **Same Familiar Streamlit Interface**: Keeps the red `#c62828` theme, English UI, and sidebar navigation, enhanced with responsive CSS for phones, tablets, and desktops.
- **Karnataka District Dropdown**: Official dropdown for all 31 districts of Karnataka across registration, donor search, emergency requests, blood banks, donation records, and reports (with automatic normalization for legacy entries).
- **Blood Bank Coordination**: Public blood bank directory with live blood group stock, plus admin management and linking blood banks to emergency requests.
- **Actual Blood Donation Records**: Record completed donations (registered or walk-in/camp donors), linked to blood banks and emergency requests, with automatic last-donation updates.
- **Blood Quantity Tracking (mL & L)**: Tracks every donation and stock entry in exact **millilitres (mL)** and automatically displays **litres (L)**.
- **Donor Response Tracking**: Notify matching donors per request, let logged-in donors accept/decline with notes, and track response statuses and response rate in the Admin Dashboard.
- **Monthly Blood Collection Reports**: Filter by year, month, district, and blood group; view monthly summaries, breakdowns, and export CSV reports.
- **District-wise Donation Statistics**: Complete district-level aggregation of donors, available donors, blood banks, emergency requests, donations, mL, and L with CSV export.
- **Admin Dashboard Charts**: Interactive Altair charts for blood group distribution, emergency request status, monthly blood collection trends (litres), donor response breakdown, blood bank stock, and district statistics.

---

## Option 1: Open Immediately on Your Phone (Same Wi-Fi)
1. Double-click **`start_website.bat`**.
2. A window will print two URLs:
   - **Local URL**: `http://localhost:8501` (this computer)
   - **Network URL**: `http://192.168.x.x:8501` (open this on your **phone** or any other device connected to the same Wi-Fi!)
3. If your phone cannot reach it, allow **Python / port 8501** through Windows Defender Firewall (Private Network).

## Option 2: Host as a Free Public Website (Access Anywhere on Any Device)
Deploy directly to **Streamlit Community Cloud** with zero code changes:
1. Create a **GitHub** repository and push this folder (`.gitignore` already excludes `.venv/` and `.streamlit/secrets.toml`).
2. Go to [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
3. Click **New app**, pick your repository, set **Main file path** to `app.py`, and click **Deploy**.
4. In **App Settings → Secrets**, add:
   ```toml
   admin_password = "YourStrongAdminPassword"
   ```
5. You'll receive a permanent public HTTPS link (e.g., `https://your-app.streamlit.app`) that works on **any phone, tablet, or computer anywhere** — and you can even tap **Add to Home Screen** on your phone so it feels like an app!

> **Note on cloud persistence:** Streamlit Community Cloud uses a temporary filesystem across app restarts. If you need permanent cloud data storage across redeploys, consider hosting on a service with a persistent disk (e.g., Render / Railway with a mounted volume for `blood_donor.db`) or moving SQLite to a hosted database like PostgreSQL / Supabase later.

## Optional: Run the FastAPI Backend
```powershell
.venv\Scripts\uvicorn.exe api:app --host 0.0.0.0 --port 8000
```
API docs will be available at `http://localhost:8000/docs`.
