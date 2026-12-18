# School Leader Sampling Analysis

A public-link Streamlit application that matches sampled school URNs to a GIAS establishment dataset and generates seven visualisations, a PDF report and an Excel workbook.

## Files

- `app.py` — application
- `requirements.txt` — Python dependencies

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\\Scripts\\activate
pip install -r requirements.txt
streamlit run app.py
```

## Deploy with Streamlit Community Cloud

1. Create a GitHub repository (public if using the free Community Cloud workflow).
2. Upload `app.py` and `requirements.txt` to the repository root.
3. Sign in at https://share.streamlit.io/ with GitHub.
4. Choose **Create app**, select the repository, branch and `app.py`.
5. Deploy. Streamlit will provide a shareable URL.

The app has no login gate. Anyone with the URL can use it. Do not upload personal, confidential or otherwise restricted data unless your organisation has approved this hosting and sharing arrangement.

## Data inputs

- GIAS: ZIP containing a CSV, standalone CSV, or Excel workbook. The CSV ZIP workflow reads the first establishment CSV (preferring a filename containing `establishment`).
- Sample list: Excel or CSV with a column named `URN`.

The app recognises these GIAS columns:
`URN`, `NumberOfPupils`, `PhaseOfEducation (name)`, `GOR (name)`, `Gender (name)`, `ReligiousCharacter (name)`, `PercentageFSM`, and `TrustSchoolFlag (name)`.

## Privacy and operational notes

- Files are handled in the active Streamlit session; this app does not write uploaded datasets to a persistent database or disk.
- Uploaded data is still processed by the hosting provider's servers. "Not saved by the app" does not mean data never leaves the user's device.
- The regional map retrieves public England region boundary GeoJSON at runtime. If that external source is unavailable or region names do not match, the regional count table remains available, but the map may not render.
- Streamlit Community Cloud is a public hosting service. Confirm your organisation's data protection, security and acceptable-use requirements before publishing an open link.
- For production use with sensitive datasets, deploy behind organisational authentication on an approved hosting platform instead.
