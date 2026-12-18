import io
import re
import zipfile
from pathlib import Path

import pandas as pd
import matplotlib.pyplot as plt
import streamlit as st
import requests
from matplotlib.patches import Polygon as MplPolygon
from matplotlib.collections import PatchCollection
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle, PageBreak

st.set_page_config(page_title="School Leader Sampling Analysis", page_icon="📊", layout="wide")

REQUIRED_CHARTS = [
    ("NumberOfPupils", "Number of pupils", "box"),
    ("PhaseOfEducation (name)", "Phase of education", "pie"),
    ("GOR (name)", "Government Office Region", "map"),
    ("Gender (name)", "Gender", "pie"),
    ("ReligiousCharacter (name)", "Religious character", "pie"),
    ("PercentageFSM", "Percentage FSM", "box"),
    ("TrustSchoolFlag (name)", "Trust support status", "pie"),
]
OPTIONAL_COLUMNS = ["EstablishmentName", "LA (name)", "EstablishmentStatus (name)"]
GEOJSON_URL = "https://raw.githubusercontent.com/martinjc/UK-GeoJSON/master/json/administrative/eng/regions.json"

st.title("School Leader Sampling Analysis")
st.caption("Upload a GIAS establishment dataset and a list of sampled school URNs to create a contextual profile.")

with st.expander("What this tool does", expanded=False):
    st.markdown("""
    - Matches sampled schools to the GIAS establishment dataset using `URN`.
    - Checks for duplicate and unmatched URNs and missing values.
    - Produces seven charts and a regional map.
    - Creates a PDF report and an Excel workbook.

    Files are processed for the current app session. This application does not intentionally save uploaded files or reports to a persistent database.
    """)

def read_csv_bytes(data, usecols=None, nrows=None):
    last_error = None
    for encoding in ("cp1252", "utf-8-sig", "latin1"):
        try:
            return pd.read_csv(io.BytesIO(data), encoding=encoding, low_memory=False,
                               usecols=usecols, nrows=nrows, dtype={"URN": "string"})
        except UnicodeDecodeError as exc:
            last_error = exc
    raise last_error

def read_gias(upload):
    raw = upload.getvalue()
    name = upload.name.lower()
    if name.endswith(".zip"):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            csvs = [n for n in archive.namelist() if n.lower().endswith(".csv") and not n.startswith("__MACOSX/")]
            if not csvs:
                raise ValueError("The ZIP file does not contain a CSV file.")
            chosen = next((n for n in csvs if "establishment" in n.lower()), csvs[0])
            csv_bytes = archive.read(chosen)
    elif name.endswith(".csv"):
        csv_bytes = raw
    elif name.endswith((".xlsx", ".xls")):
        frame = pd.read_excel(io.BytesIO(raw), dtype={"URN": "string"})
        return frame
    else:
        raise ValueError("Please upload a GIAS ZIP, CSV or Excel file.")

    header = read_csv_bytes(csv_bytes, nrows=0)
    desired = ["URN"] + [c for c, _, _ in REQUIRED_CHARTS] + OPTIONAL_COLUMNS
    cols = [c for c in desired if c in header.columns]
    if "URN" not in cols:
        raise ValueError("The GIAS file must contain a column named URN.")
    return read_csv_bytes(csv_bytes, usecols=cols)

def read_sample(upload):
    raw = upload.getvalue()
    if upload.name.lower().endswith(".csv"):
        frame = read_csv_bytes(raw)
    elif upload.name.lower().endswith((".xlsx", ".xls")):
        frame = pd.read_excel(io.BytesIO(raw), dtype={"URN": "string"})
    else:
        raise ValueError("Please upload the sample list as an Excel or CSV file.")
    if "URN" not in frame.columns:
        raise ValueError("The sample file must contain a column named URN.")
    return frame

def normalise_urn(series):
    return (series.astype("string").str.strip()
            .str.replace(r"\.0$", "", regex=True)
            .replace({"": pd.NA, "nan": pd.NA, "None": pd.NA}))

def region_key(value):
    s = str(value).lower().strip()
    s = s.replace("&", "and").replace(",", "").replace("-", " ")
    s = re.sub(r"\s+", " ", s)
    aliases = {
        "east of england": "east",
        "east": "east",
        "yorkshire and the humber": "yorkshire and the humber",
        "yorkshire and humberside": "yorkshire and the humber",
    }
    return aliases.get(s, s)

def make_pie(series, title):
    vals = series.fillna("Not recorded").astype(str).str.strip().replace("", "Not recorded")
    counts = vals.value_counts()
    fig, ax = plt.subplots(figsize=(7.5, 5.2))
    if len(counts) > 8:
        top = counts.iloc[:7].copy()
        top.loc["Other"] = counts.iloc[7:].sum()
        counts = top
    ax.pie(counts.values, labels=counts.index, autopct="%1.1f%%", startangle=90,
           textprops={"fontsize": 9})
    ax.set_title(f"{title} (n={int(vals.notna().sum())})")
    ax.axis("equal")
    fig.tight_layout()
    return fig

def make_box(series, title, ylabel):
    vals = pd.to_numeric(series, errors="coerce").dropna()
    fig, ax = plt.subplots(figsize=(7.5, 4.8))
    if vals.empty:
        ax.text(.5, .5, "No numeric data available", ha="center", va="center")
        ax.set_axis_off()
    else:
        ax.boxplot(vals, showfliers=True)
        ax.set_title(f"{title} (n={len(vals):,})")
        ax.set_ylabel(ylabel)
        ax.set_xticks([1])
        ax.set_xticklabels([title])
        ax.grid(axis="y", alpha=.25)
    fig.tight_layout()
    return fig

def make_region_map(series):
    counts = (series.fillna("Not recorded").astype(str).str.strip()
              .replace("", "Not recorded").value_counts().rename_axis("GOR")
              .reset_index(name="Sampled schools"))
    response = requests.get(GEOJSON_URL, timeout=25)
    response.raise_for_status()
    geo = response.json()
    features = geo.get("features", [])
    if not features:
        raise ValueError("The region boundary file contains no features.")
    props = features[0].get("properties", {})
    name_field = next((k for k in props if k.lower() in ("name", "rgn19nm", "region", "region_name")), None)
    if name_field is None:
        name_field = next((k for k in props if "name" in k.lower()), None)
    if name_field is None:
        raise ValueError("Could not identify region names in the boundary data.")

    lookup = {region_key(f["properties"].get(name_field, "")): f["properties"].get(name_field, "")
              for f in features}
    counts["geo_name"] = counts["GOR"].map(lambda x: lookup.get(region_key(x)))
    # Common source-label variations
    counts.loc[counts["geo_name"].isna() & (counts["GOR"].str.lower() == "east of england"), "geo_name"] = lookup.get("east")

    fig, ax = plt.subplots(figsize=(7.5, 7))
    patches, patch_values = [], []
    value_by_geo = dict(zip(counts["geo_name"], counts["Sampled schools"]))
    for feature in features:
        geo_name = feature["properties"].get(name_field)
        value = value_by_geo.get(geo_name)
        geom = feature.get("geometry") or {}
        polygons = geom.get("coordinates", [])
        if geom.get("type") == "Polygon":
            polygons = [polygons]
        elif geom.get("type") != "MultiPolygon":
            continue
        for polygon in polygons:
            if not polygon:
                continue
            # First ring is the exterior.
            patches.append(MplPolygon(polygon[0], closed=True))
            patch_values.append(value if value is not None else 0)
    if not patches:
        raise ValueError("No region boundaries could be drawn.")
    collection = PatchCollection(patches, cmap="Blues", edgecolor="white", linewidth=.8)
    collection.set_array(pd.Series(patch_values, dtype=float).to_numpy())
    ax.add_collection(collection)
    all_xy = [p.get_xy() for p in patches]
    import numpy as np
    points = np.vstack(all_xy)
    ax.set_xlim(points[:, 0].min() - .3, points[:, 0].max() + .3)
    ax.set_ylim(points[:, 1].min() - .3, points[:, 1].max() + .3)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title("Sampled schools by Government Office Region")
    fig.colorbar(collection, ax=ax, shrink=.65, label="Number of sampled schools")
    fig.tight_layout()
    return fig, counts

def fig_png_bytes(fig):
    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=160, bbox_inches="tight")
    buffer.seek(0)
    return buffer.getvalue()

def build_pdf(charts, matched_count, unmatched_count, summary, gor_table=None):
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=36, leftMargin=36, topMargin=36, bottomMargin=36)
    styles = getSampleStyleSheet()
    story = [Paragraph("School Leader Sampling Analysis", styles["Title"]),
             Spacer(1, 8),
             Paragraph(f"Matched sampled schools: {matched_count:,} &nbsp;&nbsp; | &nbsp;&nbsp; Unmatched URNs: {unmatched_count:,}", styles["Normal"]),
             Spacer(1, 14),
             Paragraph("Data quality summary", styles["Heading2"])]
    data = [["Measure", "Count"]] + [[str(a), f"{b:,}" if isinstance(b, int) else str(b)] for a, b in summary]
    table = Table(data, colWidths=[330, 120])
    table.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#e8eef5")),
                               ("GRID", (0,0), (-1,-1), .4, colors.grey),
                               ("FONTNAME", (0,0), (-1,0), "Helvetica-Bold"),
                               ("PADDING", (0,0), (-1,-1), 6)]))
    story += [table, Spacer(1, 14)]
    for title, png in charts:
        story += [Paragraph(title, styles["Heading2"]), Image(io.BytesIO(png), width=450, height=300, kind="proportional"), Spacer(1, 10)]
    if gor_table is not None:
        story += [PageBreak(), Paragraph("Regional counts", styles["Heading2"])]
        rows = [["Government Office Region", "Sampled schools"]] + gor_table[["GOR", "Sampled schools"]].astype(str).values.tolist()
        t = Table(rows, repeatRows=1, colWidths=[330, 120])
        t.setStyle(TableStyle([("BACKGROUND", (0,0), (-1,0), colors.HexColor("#e8eef5")),
                               ("GRID", (0,0), (-1,-1), .4, colors.grey), ("PADDING", (0,0), (-1,-1), 5)]))
        story.append(t)
    doc.build(story)
    buffer.seek(0)
    return buffer.getvalue()

with st.form("upload_form", clear_on_submit=False):
    st.subheader("1. Upload your files")
    c1, c2 = st.columns(2)
    with c1:
        gias_file = st.file_uploader("GIAS establishment dataset", type=["zip", "csv", "xlsx", "xls"])
    with c2:
        sample_file = st.file_uploader("Sampled school URN list", type=["xlsx", "xls", "csv"])
    submitted = st.form_submit_button("Generate sampling breakdown", type="primary", use_container_width=True)

if submitted:
    if not gias_file or not sample_file:
        st.error("Please upload both files before generating the breakdown.")
    else:
        try:
            with st.spinner("Reading files and matching school URNs..."):
                gias = read_gias(gias_file)
                sample = read_sample(sample_file)
                gias["URN"] = normalise_urn(gias["URN"])
                sample["URN"] = normalise_urn(sample["URN"])
                sample_blank = int(sample["URN"].isna().sum())
                duplicate_sample = sample[sample["URN"].notna() & sample["URN"].duplicated(keep=False)].copy()
                duplicate_gias = gias[gias["URN"].notna() & gias["URN"].duplicated(keep=False)].copy()
                gias_unique = gias.dropna(subset=["URN"]).drop_duplicates("URN", keep="first")
                sample_unique = sample.dropna(subset=["URN"]).drop_duplicates("URN", keep="first")
                joined = sample_unique[["URN"]].merge(gias_unique, on="URN", how="left", indicator=True)
                unmatched = joined[joined["_merge"] == "left_only"][["URN"]].copy()
                matched = joined[joined["_merge"] == "both"].drop(columns="_merge").copy()

            st.success("Analysis completed.")
            metrics = st.columns(4)
            metrics[0].metric("Matched schools", f"{len(matched):,}")
            metrics[1].metric("Unmatched URNs", f"{len(unmatched):,}")
            metrics[2].metric("Duplicate sample URNs", f"{duplicate_sample['URN'].nunique():,}")
            metrics[3].metric("Blank sample URNs", f"{sample_blank:,}")

            st.subheader("2. Visualisations")
            chart_pngs = []
            gor_counts = None
            for column, title, kind in REQUIRED_CHARTS:
                st.markdown(f"#### {title}")
                if column not in matched.columns:
                    st.warning(f"Column not found in the uploaded GIAS file: `{column}`")
                    continue
                try:
                    if kind == "box":
                        ylabel = "Pupils" if column == "NumberOfPupils" else "Percentage FSM"
                        fig = make_box(matched[column], title, ylabel)
                    elif kind == "pie":
                        fig = make_pie(matched[column], title)
                    else:
                        fig, gor_counts = make_region_map(matched[column])
                    st.pyplot(fig, use_container_width=True)
                    chart_pngs.append((title, fig_png_bytes(fig)))
                    plt.close(fig)
                except Exception as exc:
                    st.warning(f"Could not create {title}: {exc}")

            st.subheader("3. Regional breakdown")
            if gor_counts is not None:
                st.dataframe(gor_counts[["GOR", "Sampled schools"]], use_container_width=True, hide_index=True)

            summary = [
                ("Rows in sample file", int(len(sample))),
                ("Unique nonblank sample URNs", int(sample["URN"].nunique())),
                ("Matched schools", int(len(matched))),
                ("Unmatched URNs", int(len(unmatched))),
                ("Blank URNs in sample file", sample_blank),
                ("Duplicate URNs in sample file", int(duplicate_sample["URN"].nunique())),
                ("Duplicate URNs in GIAS file", int(duplicate_gias["URN"].nunique())),
            ]

            excel_buffer = io.BytesIO()
            with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
                matched.to_excel(writer, sheet_name="Matched schools", index=False)
                pd.DataFrame(summary, columns=["Measure", "Value"]).to_excel(writer, sheet_name="Summary", index=False)
                unmatched.to_excel(writer, sheet_name="Unmatched URNs", index=False)
                duplicate_sample.to_excel(writer, sheet_name="Duplicate sample URNs", index=False)
                duplicate_gias.to_excel(writer, sheet_name="Duplicate GIAS URNs", index=False)
                if gor_counts is not None:
                    gor_counts.to_excel(writer, sheet_name="GOR counts", index=False)
            excel_buffer.seek(0)

            pdf_bytes = build_pdf(chart_pngs, len(matched), len(unmatched), summary, gor_counts)
            st.subheader("4. Download your outputs")
            d1, d2 = st.columns(2)
            with d1:
                st.download_button("Download PDF report", data=pdf_bytes,
                                   file_name="school_leader_sampling_report.pdf",
                                   mime="application/pdf", use_container_width=True)
            with d2:
                st.download_button("Download Excel workbook", data=excel_buffer.getvalue(),
                                   file_name="school_leader_sampling_breakdown.xlsx",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   use_container_width=True)
            with st.expander("View matched school data"):
                st.dataframe(matched, use_container_width=True)
            with st.expander("View unmatched URNs"):
                st.dataframe(unmatched, use_container_width=True)
        except Exception as exc:
            st.error(f"Unable to complete the analysis: {exc}")
            st.exception(exc)

st.divider()
st.caption("Please check the data-quality summary and category labels before using the outputs. The regional map requires an internet connection to retrieve public boundary data.")
