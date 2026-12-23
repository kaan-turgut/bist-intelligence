"""Plotly figures in the dashboard's visual style."""

import pandas as pd
import plotly.graph_objects as go

from bist.dashboard.metrics import BLUE, GREEN, NAVY, RED, SLATE

GRID = "#EDF1F6"
# Ordered so that neighbours stay distinguishable with color-vision deficiencies.
SERIES = ["#257DE0", "#F47230", "#00B894", "#F2A600", "#EE7FAC", "#008A17", "#6A4CE2", "#EC4647"]
FONT = "-apple-system, BlinkMacSystemFont, 'Segoe UI', system-ui, 'Helvetica Neue', Arial, sans-serif"
ROW = 25  # pixels per horizontal bar
CONFIG = {"displayModeBar": False, "scrollZoom": False}


def _layout(fig, height, legend=False, left=8, right=12, bottom=8):
    fig.update_layout(
        height=height, margin={"l": left, "r": right, "t": 6, "b": bottom, "pad": 4},
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font={"family": FONT, "size": 12, "color": SLATE},
        showlegend=legend,
        legend={"orientation": "h", "x": 0, "xanchor": "left", "y": 0, "yref": "container",
                "yanchor": "bottom", "font": {"size": 13}},
        hoverlabel={"bgcolor": "#FFFFFF", "bordercolor": "#DDE3EC",
                    "font": {"family": FONT, "color": NAVY, "size": 12}},
        dragmode=False, bargap=0.36, barcornerradius=4, clickmode="event+select",
    )
    axis = {"gridcolor": GRID, "zeroline": False, "automargin": True,
            "title": None, "fixedrange": True}
    fig.update_xaxes(**axis)
    fig.update_yaxes(**axis)
    if legend:
        fig.update_layout(margin_b=max(bottom, 40))
    return fig


def make_clickable(fig):
    """Let clicks select marks while the plot itself stays still.

    Plotly ignores clicks when both axes are fixed, and Streamlit turns click selection off
    in drag-select mode. So panning is on, but the x limits leave nowhere to pan to.
    """
    low, high = fig.layout.xaxis.range
    fig.update_layout(dragmode="pan")
    fig.update_xaxes(fixedrange=False, minallowed=low, maxallowed=high)


def _signed(values, color=GREEN):
    """Losses and declines in red; the bar's direction and label say the same."""
    return [RED if pd.notna(v) and v < 0 else color for v in values]


def guide(fig, x=None, y=None, label=None):
    """A dashed reference line behind the marks."""
    line = {"color": "#7C8AA5", "width": 1.5, "dash": "dash"}
    if x is not None:
        fig.add_shape(type="line", x0=x, x1=x, y0=0, y1=1, yref="paper", line=line, layer="between")
    if y is not None:
        fig.add_shape(type="line", x0=0, x1=1, y0=y, y1=y, xref="paper", line=line, layer="between")
    if label:
        fig.add_annotation(
            x=x, y=1, yref="paper", yanchor="top", xanchor="left", xshift=4, showarrow=False,
            text=label, font={"size": 11, "color": SLATE}, bgcolor="rgba(255,255,255,0.8)",
        )


def _quarters(fig, keys):
    """Write quarters on one line and each year once, below its first quarter."""
    keys = sorted({str(key) for key in keys})
    if not keys or not all(len(key) == 6 and key[4] == "Q" for key in keys):
        return
    seen, labels = set(), []
    for key in keys:
        # A leading Q4 has no room for its year next to the following Q1's.
        plain = key[:4] in seen or (key == keys[0] and key[5] == "4" and len(keys) > 1)
        labels.append(key[4:] if plain else f"{key[4:]}<br>{key[:4]}")
        seen.add(key[:4])
    fig.update_xaxes(tickmode="array", tickvals=keys, ticktext=labels, tickangle=0)


def lines(x, series, height, tickformat, hoverformat=None, colors=None, dates=False, labels=False,
          width=2, suffix="", prefix=""):
    """`series` maps a legend name to y values; `x` is shared unless values are (x, y) pairs."""
    fig = go.Figure()
    colors = colors or ([BLUE] if len(series) == 1 else SERIES)
    hover = hoverformat or tickformat
    for i, (name, values) in enumerate(series.items()):
        xs, ys = values if isinstance(values, tuple) else (x, values)
        color = colors[i % len(colors)]
        single = len(series) == 1
        fig.add_scatter(
            x=xs, y=ys, name=name, mode="lines+markers+text" if labels else "lines",
            line={"color": color, "width": width, },
            marker={"color": color, "size": 10, "line": {"color": "#FFFFFF", "width": 2}},
            texttemplate=f"%{{y:{tickformat}}}" if labels else None,
            fill="tozeroy" if single and not labels else None,
            fillgradient={"type": "vertical", "colorscale": [
                [0, "rgba(59,91,219,0.02)"], [1, "rgba(59,91,219,0.20)"]]}
            if single and not labels else None,
            textposition="top center",
            textfont={"color": NAVY}, cliponaxis=False,
            hovertemplate=f"{prefix}%{{y:{hover}}}{suffix}<extra>{name}</extra>",
        )
        if len(ys) and not labels:  # mark the latest point
            fig.add_scatter(
                x=list(xs)[-1:], y=list(ys)[-1:], showlegend=False,
                mode="markers+text" if single else "markers", textposition="top center",
                texttemplate=f"%{{y:{tickformat}}}{suffix}", textfont={"color": NAVY},
                hoverinfo="skip", cliponaxis=False,
                marker={"color": color, "size": 10, "line": {"color": "#FFFFFF", "width": 2}},
            )
    _layout(fig, height, legend=len(series) > 1, right=20)
    fig.update_layout(hovermode="x unified" if len(series) > 1 else "x")
    fig.update_yaxes(tickformat=tickformat, ticksuffix=suffix, nticks=6)
    if dates:
        fig.update_xaxes(showgrid=False, tickformat="%b %Y", hoverformat="%d %b %Y", nticks=10)
    else:
        fig.update_xaxes(showgrid=False, type="category", categoryorder="category ascending",
                         autotickangles=[0, -35])
        _quarters(fig, [key for trace in fig.data for key in trace.x])
    return fig


def columns(x, series, height, tickformat, colors=(GREEN,), labels=False, line=None,
            signed=False):
    """Vertical bars, one group per series, with an optional (name, values, color) line."""
    fig = go.Figure()
    for (name, values), color in zip(series.items(), colors, strict=False):
        fig.add_bar(
            x=x, y=values, name=name, marker_color=_signed(values, color) if signed else color,
            texttemplate=f"%{{y:{tickformat}}}" if labels else None, textposition="outside",
            textfont={"color": NAVY}, cliponaxis=False,
            hovertemplate=f"%{{y:{tickformat}}}<extra>{name}</extra>",
        )
    if line:
        name, values, color = line
        fig.add_scatter(
            x=x, y=values, name=name, mode="lines", line={"color": color, "width": 2},
            hovertemplate=f"%{{y:{tickformat}}}<extra>{name}</extra>",
        )
    several = len(series) + bool(line) > 1
    _layout(fig, height, legend=several)
    fig.update_layout(hovermode="x unified" if several else "closest")
    fig.update_xaxes(showgrid=False, type="category", autotickangles=[0, -35])
    _quarters(fig, x)
    fig.update_yaxes(tickformat=tickformat, nticks=6)
    return fig


def words(name):
    """'capex_plan' as 'Capex plan'; names that are not codes stay as they are."""
    name = str(name)
    return name[:1].upper() + name[1:].replace("_", " ") if name.islower() else name


def short(text, limit=20):
    text = words(text)
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def bars(names, series, tickformat, height, colors=(GREEN,), labels=True, limit=20,
         signed=False):
    """Horizontal bars, first row on top. Taller than `height` when there are many rows.

    A color may be a list with one entry per bar.
    """
    names = [str(name) for name in names]
    row = ROW * (1 if len(series) == 1 else 1.6)
    fig = go.Figure()
    for (name, values), color in zip(series.items(), colors, strict=False):
        fig.add_bar(
            y=names, x=list(values), name=name, orientation="h",
            marker_color=_signed(values, color) if signed else color,
            texttemplate=f"%{{x:{tickformat}}}" if labels else None, textposition="outside",
            textfont={"color": NAVY}, cliponaxis=False,
            customdata=[[n, words(n)] for n in names],
            hovertemplate=f"<b>%{{x:{tickformat}}}</b><br>%{{customdata[1]}}<extra>{name}</extra>",
        )
    legend = len(series) > 1
    _layout(fig, max(height, int(len(names) * row) + (70 if legend else 40)), legend=legend)
    fig.update_yaxes(
        type="category", autorange="reversed", showgrid=False, tickmode="array",
        tickvals=names, ticktext=[short(n, limit) for n in names],
    )
    fig.update_xaxes(tickformat=tickformat, nticks=6)
    values = [v for column in series.values() for v in column if pd.notna(v)]
    low, high = min([0, *values]), max([0, *values])
    if labels:
        # Leave room for the labels printed past the ends of the longest bars.
        pad = 0.26 * ((high - low) or 1)
        fig.update_xaxes(range=[low - 1.1 * pad if low < 0 else 0, high + pad],
                         showticklabels=False, showgrid=False, zeroline=low < 0,
                         zerolinecolor="#C5CEDC")
    return fig


def stacked_bars(names, series, colors, height):
    fig = go.Figure()
    for (name, values), color in zip(series.items(), colors, strict=True):
        fig.add_bar(
            y=names, x=values, name=name, orientation="h", marker_color=color,
            marker_line={"color": "#FFFFFF", "width": 2}, texttemplate="%{x:,}",
            textposition="inside", insidetextanchor="middle", textangle=0,
            insidetextfont={"color": "#FFFFFF" if color == GREEN else NAVY},
            hovertemplate=f"%{{x:,}} companies<extra>{name}</extra>",
        )
    _layout(fig, height, legend=True)
    fig.update_layout(
        barmode="stack", margin_b=8, margin_t=30,
        legend={"y": 1, "yanchor": "top", "yref": "container", "traceorder": "normal"},
    )
    fig.update_yaxes(autorange="reversed", showgrid=False)
    fig.update_xaxes(visible=False)
    return fig


def scatter(x, y, height, custom, hover, color=BLUE, size=9, x_title=None, y_title=None):
    """`custom` holds one tuple per point (first item is its key) for `hover` and selection."""
    fig = go.Figure(go.Scatter(
        x=x, y=y, mode="markers", customdata=custom, hovertemplate=hover + "<extra></extra>",
        marker={"color": color, "size": size, "opacity": 0.78,
                "line": {"color": "#FFFFFF", "width": 1}},
        unselected={"marker": {"opacity": 0.18}}, cliponaxis=False,
    ))
    _layout(fig, height, right=16)
    fig.update_layout(hovermode="closest", hoverdistance=24)
    title = {"font": {"size": 12, "color": SLATE}, "standoff": 6}
    low, high = (min(x), max(x)) if len(x) else (0, 1)
    pad = 0.05 * ((high - low) or 1)
    fig.update_xaxes(title={"text": x_title, **title}, nticks=8, range=[low - pad, high + pad])
    fig.update_yaxes(title={"text": y_title, **title}, nticks=7)
    return fig
