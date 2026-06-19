# Hospital KPI Performance Dashboard

A live Streamlit dashboard that pulls hospital KPI data directly from a Google Sheet
and visualizes performance across departments — OPD, IP, ICU, Emergency, OT, Billing,
Pharmacy, Laboratory, Radiology, Clinical Quality, and Medical Staff.

## Files

| File | Purpose |
|---|---|
| `app.py` | Main Streamlit app — UI, filters, charts |
| `kpi_utils.py` | Parsing logic that turns messy spreadsheet text (`>=80%`, `1-2/day`, `Monitor`, etc.) into numbers and on-track/off-track status |
| `requirements.txt` | Python dependencies for Streamlit Cloud |
| `.streamlit/config.toml` | App theme |
| `.streamlit/secrets.toml.example` | Template for your Google Sheet ID — copy to `secrets.toml` and fill in |
| `sample_data.csv` | Sample data matching your sheet's structure, useful for local testing or as a fallback upload |

## 1. Prepare your Google Sheet

1. Make sure the header row exactly matches: `Sl.No, Department, Particulars, Today, MTD, Target, Last Month, Ref Sheet`
   (only `Department`, `Particulars`, `Today`, `MTD`, `Target`, `Last Month` are required — extra columns are ignored).
2. Share the sheet: **Share → Anyone with the link → Viewer**.
3. Copy the share link. It looks like:
   ```
   https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz/edit?gid=123456789#gid=123456789
   ```
   - The long ID after `/d/` is your **SHEET_ID**.
   - The number after `gid=` is your **SHEET_GID** (it's `0` if you don't see a gid, meaning the first tab).

## 2. Configure secrets

Copy the example file and fill in your sheet's ID:

```bash
cp .streamlit/secrets.toml.example .streamlit/secrets.toml
```

Edit `.streamlit/secrets.toml`:

```toml
SHEET_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz"
SHEET_GID = "0"
```

`secrets.toml` is gitignored — never commit it. You'll re-enter these same two values
in Streamlit Cloud's **Settings → Secrets** when you deploy (see step 4).

Alternatively, you can skip secrets entirely and just paste the Google Sheet CSV URL
directly into the text box in the app's sidebar at runtime.

## 3. Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

Open the local URL Streamlit prints (usually `http://localhost:8501`).

## 4. Deploy to Streamlit Community Cloud

1. Push this folder to a **GitHub repository** (public or private).
   Do **not** push your real `secrets.toml` — it's gitignored by default.
2. Go to [share.streamlit.io](https://share.streamlit.io) → **New app**.
3. Pick your repo, branch, and set the main file path to `app.py`.
4. Before/after deploying, go to **Settings → Secrets** in the app dashboard and paste:
   ```toml
   SHEET_ID = "1AbCdEfGhIjKlMnOpQrStUvWxYz"
   SHEET_GID = "0"
   ```
5. Click **Deploy**. The app will auto-redeploy on every push to your repo's branch.

## How target parsing works

Your `Target` column uses many different formats. `kpi_utils.py` interprets them like this:

| Target text | Interpreted as |
|---|---|
| `>=150/day`, `>=80%` | Minimum threshold (on-track if Today ≥ value) |
| `<=4 hrs`, `<5%` | Maximum threshold (on-track if Today ≤ value) |
| `1-2/day`, `8-15/day` | Range (on-track if Today falls inside) |
| `100%`, `0` | Exact match required |
| `Monitor`, `Track Only` | No numeric rule — shown as informational only |
| `>=8,00,000` | Indian comma-formatted numbers are parsed correctly (→ 800000) |

**Known limitation:** a few targets in the source data are inherently ambiguous about
units (e.g. `ICU Revenue /Day: 1.5-5 /day` likely means lakhs, not literal rupees).
These are parsed at face value — cross-check ambiguous financial/volume targets against
your sheet directly. The app's "Notes on how targets are interpreted" expander explains
this on-screen too.

## Troubleshooting

- **KeyError on a column name** → your sheet's header row doesn't exactly match what's
  expected. Check for typos, extra spaces, or a different column order. The app will now
  show a clear error listing the columns it actually found, instead of crashing.
- **403/permission error loading the sheet** → the sheet isn't shared as "Anyone with the
  link can view," or the CSV export URL is wrong.
- **Numbers look wrong for a specific KPI** → check the "Notes on how targets are
  interpreted" section at the bottom of the app, and verify that row's Target text format
  is one of the supported patterns above.
