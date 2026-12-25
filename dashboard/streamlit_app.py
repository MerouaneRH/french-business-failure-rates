"""Dashboard of French business failure rates, in French for its readers."""

import charts
import data
import pandas as pd
import streamlit as st

ALL = data.ALL
FORMS = {"Sociétés commerciales": "commercial_company", "Entrepreneurs individuels": "sole_trader"}
COHORT_YEARS = [2010, 2014, 2018, 2022]

st.set_page_config(page_title="Défaillances d'entreprises", layout="wide")
st.markdown(
    """
    <style>
    .block-container {max-width: 1160px; padding-top: 2.5rem; padding-bottom: 4rem;}
    h1 {font-size: 2.1rem !important; font-weight: 650 !important; letter-spacing: -0.02em;}
    h2 {font-size: 1.25rem !important; font-weight: 600 !important; padding-top: 2.2rem !important;}
    .lead {opacity: 0.65; font-size: 1.02rem; max-width: 46rem; margin-bottom: 1.2rem;}
    .tiles {display: grid; grid-template-columns: 1.4fr 1fr 1fr 1fr; margin: 1.4rem 0 0.4rem;
            border-top: 1px solid currentColor;}
    .tile {padding: 1rem 1.2rem 1.1rem 0;}
    .tile .label {opacity: 0.65; font-size: 0.86rem;}
    .tile .value { font-size: 1.7rem; font-weight: 600; line-height: 1.35;}
    .tile.first .value {font-size: 3.2rem; line-height: 1.1;}
    .tile .note {opacity: 0.65; font-size: 0.86rem;}
    .ranking {width: 100%; border-collapse: collapse; margin-bottom: 1.2rem;}
    .ranking td {border: 0; border-bottom: 1px solid rgba(128, 128, 128, 0.25);
                 padding: 0.32rem 0; font-size: 0.95rem;}
    .ranking td:last-child {text-align: right; font-variant-numeric: tabular-nums;}
    @media (max-width: 760px) {.tiles {grid-template-columns: 1fr 1fr;}}
    </style>
    """,
    unsafe_allow_html=True,
)


def signed(value: float, decimals: int = 1) -> str:
    return f"{'+' if value > 0 else ''}{charts.french(value, decimals)}".replace("-", "−")


def month_name(day: pd.Timestamp) -> str:
    names = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre"
    return f"{names.split()[day.month - 1]} {day.year}"


def tile(label: str, value: str, note: str = "", first: bool = False) -> str:
    return (
        f'<div class="tile{" first" if first else ""}"><div class="label">{label}</div>'
        f'<div class="value">{value}</div><div class="note">{note}</div></div>'
    )


def table(frame: pd.DataFrame, columns: dict[str, str]) -> None:
    """Every chart can also be read as a table."""
    shown = frame[list(columns)].copy()
    for name in shown.select_dtypes("number"):
        if name not in ("creation_year", "months_since_creation"):
            decimals = 2 if name.endswith("_pct") else 0
            shown[name] = shown[name].map(lambda value, d=decimals: charts.french(value, d))
    with st.expander("Voir le tableau"):
        st.dataframe(shown.rename(columns=columns), hide_index=True, width="stretch")


sector_names, department_names = data.sectors(), data.departments()
all_months = data.months()
complete = all_months[~all_months["is_provisional"].astype(bool)]["month_end"]

st.title("Défaillances d'entreprises en France")
st.markdown(
    '<p class="lead">Nombre d\'entreprises placées en redressement ou en liquidation judiciaire en '
    "12 mois, pour 100 entreprises actives, par secteur et par département.</p>",
    unsafe_allow_html=True,
)

month_column, sector_column, department_column = st.columns(3)
month = month_column.selectbox(
    "12 mois à fin",
    list(all_months["month_end"]),
    index=int((all_months["month_end"] == complete.iloc[0]).argmax()),
    format_func=month_name,
)
sector = sector_column.selectbox(
    "Secteur",
    [ALL, *sector_names],
    format_func=lambda code: sector_names.get(code, "Tous les secteurs"),
)
department = department_column.selectbox(
    "Département",
    [ALL, *department_names],
    format_func=lambda code: (
        f"{department_names[code]} ({code})" if code != ALL else "France entière"
    ),
)

rates = data.month_slice(month.strftime("%Y-%m-%d"))
rates["sector_name"] = rates["sector_code"].map(sector_names)


def cell(sector_code: str, department_code: str) -> pd.Series:
    chosen = (rates["sector_code"] == sector_code) & (rates["department_code"] == department_code)
    return rates[chosen].iloc[0]


current, france = cell(sector, department), cell(ALL, ALL)
history = data.history(sector, department)
published = history.dropna(subset=["published_failures"])
comparable = published[published["month_end"] <= month]

if current["is_small_count"]:
    rate_note = "moins de 5 défaillances : taux non affiché"
elif pd.isna(current["active_companies"]):
    rate_note = "l'INSEE ne publie pas le stock de cette année"
elif department != ALL and sector != ALL:
    same_sector = cell(sector, ALL)["failure_rate_pct"]
    rate_note = f"même secteur, France entière : {charts.french(same_sector, 2)} %"
elif department != ALL or sector != ALL:
    rate_note = f"France, tous secteurs : {charts.french(france['failure_rate_pct'], 2)} %"
else:
    rate_note = ""
scope = ", hors agriculture" if sector == ALL else ""
tiles = [
    tile(
        "Taux de défaillance", f"{charts.french(current['failure_rate_pct'], 2)} %", rate_note, True
    ),
    tile(
        "Défaillances sur 12 mois",
        charts.french(current["failures_12m"]),
        f"à fin {month_name(month)}{scope}",
    ),
    tile(
        "Entreprises actives",
        charts.french(current["active_companies"]),
        f"stock INSEE {int(current['stock_year'])}{scope}",
    ),
]
gap = None
if comparable.empty:
    tiles.append(
        tile("Écart avec la Banque de France", "n. d.", "pas de chiffre publié à ce niveau")
    )
else:
    last = comparable.iloc[-1]
    gap = last["counted_gap_pct"]
    included = ", agriculture comprise" if sector == ALL else ""
    note = f"12 mois à fin {month_name(last['month_end'])}{included}"
    tiles.append(tile("Écart avec la Banque de France", f"{signed(gap)} %", note))
st.markdown(f'<div class="tiles">{"".join(tiles)}</div>', unsafe_allow_html=True)
if month not in set(complete):
    st.caption("Mois provisoire : une partie des jugements récents n'est pas encore publiée.")
if department in ("57", "67", "68"):
    st.caption(
        "Alsace-Moselle : les annonces sans SIREN ne sont pas comptées, car le droit local permet "
        "aussi la faillite de particuliers."
    )
if department != ALL and gap is not None and abs(gap) > 8:
    st.caption("Écart élevé avec le chiffre publié : lisez ce taux avec prudence.")
if department != ALL and published.empty and sector == ALL:
    st.caption("Aucun chiffre publié ne permet de contrôler ce département.")

place = "France entière" if department == ALL else department_names[department]
st.header("Quels secteurs sont les plus touchés ?")
st.caption(f"Défaillances sur 12 mois pour 100 entreprises actives. {place}, {month_name(month)}.")
by_sector = rates[(rates["department_code"] == department) & (rates["sector_code"] != ALL)]
st.altair_chart(
    charts.sector_bars(by_sector.dropna(subset=["failure_rate_pct"]), sector),
    width="stretch",
)
hidden = int(by_sector["is_small_count"].sum())
if hidden:
    st.caption(f"{hidden} secteur(s) non affiché(s) : moins de 5 défaillances.")
RATE_COLUMNS = {
    "failure_rate_pct": "Taux (%)",
    "failures_12m": "Défaillances",
    "active_companies": "Entreprises actives",
}
table(
    by_sector.sort_values("failure_rate_pct", ascending=False),
    {"sector_name": "Secteur"} | RATE_COLUMNS,
)

st.header("Où ?")
what = "Tous les secteurs" if sector == ALL else sector_names[sector]
st.caption(
    f"Défaillances sur 12 mois pour 100 entreprises actives. {what}, {month_name(month)}. "
    "L'échelle de couleur change avec le secteur."
)
by_department = rates[(rates["sector_code"] == sector) & (rates["department_code"] != ALL)].copy()
by_department["department_name"] = by_department["department_code"].map(department_names)
map_column, list_column = st.columns([1.9, 1])
map_column.altair_chart(
    charts.department_map(data.outlines(), by_department, department),
    width="stretch",
)
grey = (
    "En gris : moins de 5 défaillances, ou stock INSEE absent. "
    if by_department["failure_rate_pct"].isna().any()
    else ""
)
map_column.caption(f"{grey}Paris et sa petite couronne sont agrandis à droite.")
if sector != ALL:
    map_column.caption(
        "Les annonces sans SIREN n'ont pas de secteur et manquent ici. Elles sont rares à Paris, "
        "mais dépassent 15 % des défaillances dans certains départements ruraux."
    )
ranked = by_department.dropna(subset=["failure_rate_pct"]).sort_values(
    "failure_rate_pct", ascending=False
)
# A department without any published figure (Mayotte) cannot be checked: it is not ranked.
controlled = set(data.reconciliation()["department_code"])
checked = ranked[ranked["department_code"].isin(controlled)]
for title, part in (
    ("Les plus élevés", ranked.head(8)),
    ("Les plus faibles", ranked.tail(5)[::-1]),
):
    list_column.markdown(f"**{title}**")
    lines = "".join(
        f"<tr><td>{row.department_name}</td>"
        f"<td>{charts.french(row.failure_rate_pct, 2)} %</td></tr>"
        for row in part.itertuples()
    )
    list_column.markdown(f'<table class="ranking">{lines}</table>', unsafe_allow_html=True)
table(ranked, {"department_code": "Code", "department_name": "Département"} | RATE_COLUMNS)

st.header("Depuis 2014")
compared = "" if published.empty else ", comparé au chiffre de la Banque de France"
farming = ", agriculture comprise" if sector == ALL and not published.empty else ""
st.caption(
    f"Nombre de défaillances sur 12 mois{compared}. "
    f"{place}, {what[0].lower() + what[1:]}{farming}. "
    "Les taux ne se comparent pas d'une année à l'autre : le nombre d'entreprises actives de "
    "l'INSEE a augmenté de 54 % entre 2014 et 2024."
)
st.altair_chart(charts.history_lines(history, month), width="stretch")
table(
    history.sort_values("month_end", ascending=False).assign(
        month=lambda f: f["month_end"].dt.strftime("%m/%Y")
    ),
    {
        "month": "12 mois à fin",
        "failures_12m": f"Ce projet{scope}",
        "counted_failures": "Ce projet, comparable",
        "published_failures": "Banque de France",
    },
)

st.header("Combien échouent après leur création ?")
form = st.radio("Forme juridique", list(FORMS), horizontal=True, label_visibility="collapsed")
st.caption(
    "Part des entreprises créées une année donnée qui ont connu au moins une défaillance. Les "
    "défaillances ont fortement baissé en 2020 et 2021, ce qui abaisse les courbes qui traversent "
    "ces années. N'en déduisez pas que les entreprises récentes sont plus solides."
)
cohort = data.cohorts(FORMS[form])
st.altair_chart(charts.cohort_lines(cohort, COHORT_YEARS), width="stretch")
if FORMS[form] == "sole_trader":
    st.caption(
        "Beaucoup de micro-entrepreneurs n'ont jamais eu d'activité et restent au dénominateur. "
        "Ne comparez pas ces chiffres à ceux des sociétés."
    )
table(
    cohort[cohort["months_since_creation"] % 12 == 0],
    {
        "creation_year": "Année de création",
        "months_since_creation": "Mois écoulés",
        "companies": "Entreprises créées",
        "failed_companies": "Défaillantes",
        "failed_share_pct": "Part (%)",
    },
)

st.header("Peut-on s'y fier ?")
gaps = data.reconciliation()
total = gaps[(gaps["sector_code"] == ALL) & (gaps["department_code"] == ALL)].iloc[0]
by_place = gaps[gaps["department_code"] != ALL]["counted_gap_pct"]
verdict = (
    "Le total est juste."
    if abs(total["counted_gap_pct"]) <= 3
    else "Le total s'écarte du chiffre publié."
)
text_column, gap_column = st.columns([1, 1.15])
text_column.markdown(
    f"""
**{verdict}** {charts.french(total["counted_failures"])} défaillances comptées, contre
{charts.french(total["published_failures"])} publiées par la Banque de France
({signed(total["counted_gap_pct"])} %), sur 12 mois à fin {month_name(total["period_end"])}.
Par département, l'écart moyen est de {charts.french(by_place.abs().mean(), 1)} %, et va de
{signed(by_place.min())} % à {signed(by_place.max())} %.

**Les taux par secteur sont trop bas.** Une annonce sans numéro SIREN n'a pas de secteur connu.
Le graphique montre la part qui manque.

**Ce n'est pas une probabilité.** Le taux rapporte des défaillances à un stock. Une entreprise
défaillante est comptée même si l'INSEE ne la voyait pas active.
"""
)
gap_column.caption("Défaillances publiées qui manquent dans chaque secteur, en %")
missing = gaps[
    (gaps["department_code"] == ALL) & gaps["sector_code"].isin(list(sector_names))
].copy()
missing["sector_name"] = missing["sector_code"].map(sector_names)
missing["missing_pct"] = (-missing["counted_gap_pct"]).clip(lower=0)
gap_column.altair_chart(charts.gap_bars(missing), width="stretch")

st.divider()
st.caption(
    "Sources : BODACC, SIRENE, INSEE (stocks d'unités légales économiquement actives), Banque de "
    "France. Fond de carte : data.gouv.fr, IGN et contributeurs OpenStreetMap, licence ODbL."
)
