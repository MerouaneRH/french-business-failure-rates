"""Charts. One blue for the data, greys for everything else."""

import altair as alt
import pandas as pd

# Streamlit cannot tell for sure whether the page is light or dark, so every colour is readable on
# both, and the texts are left to the theme of Streamlit.
BLUE = "#338ced"
QUIET = "#969ca4"  # bars that are not selected, reference line
NO_VALUE = "rgba(128, 128, 128, 0.22)"
SEPARATOR = "rgba(128, 128, 128, 0.7)"
SEQUENTIAL = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0f4a96"]
ORDINAL = ["#84b9f3", "#519ced", "#2370cd", "#1757ac"]
FRENCH_NUMBERS = {
    "decimal": ",",
    "thousands": "\u202f",
    "grouping": [3],
    "currency": ["", "\u00a0€"],
}


def french(value: float, decimals: int = 0) -> str:
    """French notation: 5 987 736 and 1,16."""
    if pd.isna(value):
        return "n. d."
    return f"{value:,.{decimals}f}".replace(",", "\u202f").replace(".", ",")


def styled(chart: alt.Chart) -> alt.Chart:
    return (
        chart.configure(background="transparent", locale={"number": FRENCH_NUMBERS})
        .configure_view(stroke=None)
        .configure_axis(labelFontSize=12, titleFontSize=12, titleFontWeight="normal")
        .configure_legend(titleFontWeight="normal")
    )


def ranked_bars(
    frame: pd.DataFrame, value: str, decimals: int, tooltip: list, color, size: int, step: int
) -> alt.Chart:
    """Horizontal bars, largest first. The figure is part of the row label."""
    data = frame.assign(
        row=[
            f"{n}   {french(v, decimals)} %"
            for n, v in zip(frame["sector_name"], frame[value], strict=True)
        ]
    )
    chart = (
        alt.Chart(data)
        .mark_bar(size=size, cornerRadiusEnd=4)
        .encode(
            y=alt.Y(
                "row:N",
                sort=alt.EncodingSortField(value, order="descending"),
                axis=alt.Axis(title=None, labelLimit=460, ticks=False, domain=False),
            ),
            x=alt.X(f"{value}:Q", axis=None),
            color=color,
            tooltip=tooltip,
        )
    )
    return styled(chart.properties(height=alt.Step(step)))


def sector_bars(frame: pd.DataFrame, selected: str) -> alt.Chart:
    """Rate by sector. The selected sector keeps the blue, the others turn grey."""
    color = alt.value(BLUE)
    if selected in set(frame["sector_code"]):
        color = alt.condition(alt.datum.sector_code == selected, alt.value(BLUE), alt.value(QUIET))
    tooltip = [
        alt.Tooltip("sector_name:N", title="Secteur"),
        alt.Tooltip("failure_rate_pct:Q", title="Taux (%)", format=".2f"),
        alt.Tooltip("failures_12m:Q", title="Défaillances", format=",.0f"),
        alt.Tooltip("active_companies:Q", title="Entreprises actives", format=",.0f"),
    ]
    return ranked_bars(frame, "failure_rate_pct", 2, tooltip, color, size=16, step=30)


def department_map(features: list[dict], frame: pd.DataFrame, selected: str) -> alt.Chart:
    """Rate by department. The figures are written in each outline before drawing."""
    codes = {feature["properties"]["code"] for feature in features}
    # A department without a line in the data stays on the map, in grey.
    figures = frame.set_index("department_code").reindex(sorted(codes))
    drawn = []
    for feature in features:
        code = feature["properties"]["code"]
        line = figures.loc[code]
        hidden = pd.isna(line["failure_rate_pct"])
        values = {
            "name": f"{feature['properties']['name']} ({code})",
            "rate": None if hidden else float(line["failure_rate_pct"]),
            "failures": french(line["failures_12m"]) if not hidden else "non affiché",
            "active": french(line["active_companies"]),
            "selected": code == selected,
        }
        drawn.append({"type": "Feature", "geometry": feature["geometry"], **values})

    def layer(name: str, chosen: list[dict]) -> alt.Chart:
        # Streamlit turns the shared data of a chart into a table, which breaks outlines. Data that
        # belongs to one layer, and has a name, is left as it is.
        return alt.Chart(alt.InlineData(values=chosen, name=name)).project(type="identity")

    tooltip = [
        alt.Tooltip("name:N", title="Département"),
        alt.Tooltip("rate:Q", title="Taux (%)", format=".2f"),
        alt.Tooltip("failures:N", title="Défaillances"),
        alt.Tooltip("active:N", title="Entreprises actives"),
    ]
    without_value = (
        layer("without_value", [item for item in drawn if item["rate"] is None])
        .mark_geoshape(fill=NO_VALUE, stroke=SEPARATOR, strokeWidth=0.5)
        .encode(tooltip=tooltip)
    )
    areas = (
        layer("with_value", [item for item in drawn if item["rate"] is not None])
        .mark_geoshape(stroke=SEPARATOR, strokeWidth=0.5)
        .encode(
            color=alt.Color(
                "rate:Q",
                scale=alt.Scale(range=SEQUENTIAL, zero=False),
                legend=alt.Legend(
                    title="Taux (%)",
                    orient="top",
                    direction="horizontal",
                    gradientLength=220,
                    tickCount=5,
                    format=".1f",
                ),
            ),
            tooltip=tooltip,
        )
    )
    outline = layer("selected", [item for item in drawn if item["selected"]]).mark_geoshape(
        filled=False, stroke="#f47230", strokeWidth=2.5
    )
    return styled((without_value + areas + outline).properties(height=560))


def history_lines(frame: pd.DataFrame, month: pd.Timestamp) -> alt.Chart:
    """Our count as a line, the published one as a dashed reference.

    Where a published figure exists, both lines cover the same companies and stop at its last month.
    """
    compared = frame["published_failures"].notna().any()
    if compared:
        frame = frame.dropna(subset=["published_failures"])
    frame = frame.assign(ours=frame["counted_failures" if compared else "failures_12m"])
    ours, theirs = "Ce projet", "Banque de France"
    data = pd.concat(
        [
            frame.assign(source=ours, value=frame["ours"]),
            frame.assign(source=theirs, value=frame["published_failures"]),
        ]
    ).dropna(subset=["value"])
    names = [ours, theirs] if data["source"].nunique() > 1 else [ours]
    hover = alt.selection_point(
        fields=["month_end"], nearest=True, on="pointerover", empty=False, clear="pointerout"
    )
    x = alt.X("month_end:T", axis=alt.Axis(title=None, format="%Y", tickCount="year", grid=False))
    y = alt.Y(
        "value:Q",
        axis=alt.Axis(title=None, format=",.0f", tickCount=5, domain=False, ticks=False),
        scale=alt.Scale(zero=True),
    )
    legend = alt.Legend(title=None, orient="top", symbolStrokeWidth=2) if len(names) > 1 else None
    lines = (
        alt.Chart(data)
        .mark_line(strokeWidth=2, strokeJoin="round", strokeCap="round")
        .encode(
            x=x,
            y=y,
            color=alt.Color(
                "source:N",
                scale=alt.Scale(domain=names, range=[BLUE, QUIET][: len(names)]),
                legend=legend,
            ),
            strokeDash=alt.StrokeDash(
                "source:N",
                scale=alt.Scale(domain=names, range=[[1, 0], [6, 4]][: len(names)]),
                legend=legend,
            ),
        )
    )
    rule = (
        alt.Chart(frame)
        .mark_rule(color=QUIET)
        .encode(
            x="month_end:T",
            opacity=alt.condition(hover, alt.value(0.6), alt.value(0)),
            tooltip=[
                alt.Tooltip("month_end:T", title="12 mois à fin", format="%m/%Y"),
                alt.Tooltip("ours:Q", title=ours, format=",.0f"),
                alt.Tooltip("published_failures:Q", title=theirs, format=",.0f"),
            ],
        )
        .add_params(hover)
    )
    chosen = (
        alt.Chart(frame[frame["month_end"] == month].dropna(subset=["ours"]))
        .mark_point(filled=True, size=80, color=BLUE, opacity=1)
        .encode(x="month_end:T", y="ours:Q")
    )
    return styled((lines + rule + chosen).properties(height=300))


def cohort_lines(frame: pd.DataFrame, years: list[int]) -> alt.Chart:
    """A few creation years from light (old) to dark (recent), named at the end of each line."""
    data = frame[frame["creation_year"].isin(years)].assign(
        years_since=lambda f: f["months_since_creation"] / 12,
        year=lambda f: f["creation_year"].astype(str),
    )
    ramp = ORDINAL[-len(years) :]
    encoding = alt.Chart(data).encode(
        x=alt.X(
            "years_since:Q",
            axis=alt.Axis(
                title="Années depuis la création", grid=False, tickMinStep=1, format=".0f"
            ),
        ),
        y=alt.Y(
            "failed_share_pct:Q",
            axis=alt.Axis(
                title=None,
                format=".0f",
                labelExpr="datum.label + ' %'",
                tickCount=5,
                domain=False,
                ticks=False,
            ),
        ),
        color=alt.Color(
            "year:N",
            scale=alt.Scale(domain=[str(year) for year in years], range=ramp),
            legend=alt.Legend(title="Année de création", orient="top", symbolStrokeWidth=2),
        ),
        tooltip=[
            alt.Tooltip("year:N", title="Créées en"),
            alt.Tooltip("months_since_creation:Q", title="Mois écoulés"),
            alt.Tooltip("failed_share_pct:Q", title="Part défaillante (%)", format=".1f"),
            alt.Tooltip("companies:Q", title="Entreprises créées", format=",.0f"),
        ],
    )
    lines = encoding.mark_line(strokeWidth=2, strokeJoin="round", strokeCap="round")
    points = encoding.mark_point(size=120, filled=True, opacity=0)
    ends = (
        alt.Chart(data.sort_values("months_since_creation").groupby("year").tail(1))
        .mark_text(align="left", dx=6, fontSize=12, color="#7d858e")
        .encode(x="years_since:Q", y="failed_share_pct:Q", text="year:N")
    )
    return styled((lines + points + ends).properties(height=300))


def gap_bars(frame: pd.DataFrame) -> alt.Chart:
    """Share of the published failures that a sector misses."""
    tooltip = [
        alt.Tooltip("sector_name:N", title="Secteur"),
        alt.Tooltip("published_failures:Q", title="Publié", format=",.0f"),
        alt.Tooltip("counted_failures:Q", title="Compté ici", format=",.0f"),
        alt.Tooltip("missing_pct:Q", title="Manque (%)", format=".1f"),
    ]
    return ranked_bars(frame, "missing_pct", 1, tooltip, alt.value(QUIET), size=12, step=26)
