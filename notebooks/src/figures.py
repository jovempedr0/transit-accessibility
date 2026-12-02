"""The accessibility report's figures, one function per figure.

Separated from the notebook along the same line that separates `accessibility.py`: the
notebook decides *what* to measure, these drawings decide *how* to show it. No function
here computes anything — all receive the finished numbers and return a `Figure`. If one
of them starts doing arithmetic, the arithmetic is in the wrong place.

This was ~12k characters of matplotlib repeated across the three notebooks, which in
practice meant that adjusting one city's legend left the other two different.
"""
import matplotlib.pyplot as plt
import numpy as np

from plot_style import (AXIS, BAD, BLUE, CLASS_COLOR, GRID, INK, INK2, LISA_COLOR,
                        LISA_LABEL, LISA_NS, MUTED, SURF, WARN, style_ax)
from utils_transport_public import cell_map

CENSUS = "Eurostat census 2021 (1 km)"


def coverage_gain(marginal, feeder_label, struct_label, covered_pct):
    """
    Marginal coverage gain of each layer — how much population each one reaches
    that the previous one did not.

    Parameters:
        marginal: two values in %, in the order [structuring, feeder].
        feeder_label, struct_label (str): mode names of each layer.
        covered_pct (float): total coverage, for the provenance line.

    Returns:
        matplotlib.figure.Figure
    """
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.bar([f"Structuring\n({struct_label})", f"Feeder\n({feeder_label})"],
           marginal, color=[BLUE, WARN], zorder=3)
    for i, value in enumerate(marginal):
        ax.text(i, value, f"+{value:.1f}%", ha="center", va="bottom",
                fontsize=10, color=INK2)
    style_ax(ax, title="Marginal population coverage added by each mode",
             ylabel="% of population in the study area",
             source=f"{CENSUS} · walking network distance · "
                    f"total covered {covered_pct:.1f}%")
    fig.tight_layout()
    return fig


def lorenz(xs, ys, gini_value, bottom50):
    """
    Lorenz curve of accessible service per inhabitant.

    The area between the curve and the diagonal **is** the Gini; annotating both on
    the same figure is what lets you read the number without trusting it blindly.

    Parameters:
        xs, ys: curve points (cumulative share of population and of service).
        gini_value (float): the index.
        bottom50 (float): share of the service that goes to the least-served half.

    Returns:
        matplotlib.figure.Figure
    """
    fig, ax = plt.subplots(figsize=(5.8, 5.8))
    ax.plot([0, 1], [0, 1], ls="--", lw=1.4, color=MUTED, zorder=2)
    ax.fill_between(xs, ys, xs, color=BLUE, alpha=0.12, lw=0, zorder=1)
    ax.plot(xs, ys, color=BLUE, lw=2.2, solid_capstyle="round", zorder=3)
    ax.vlines(0.5, bottom50, 0.5, color=MUTED, lw=1.0, ls=":", zorder=2)
    ax.plot(0.5, bottom50, "o", ms=5, color=BLUE, zorder=4)
    ax.annotate(f"least-served 50%\nreach {bottom50 * 100:.0f}% of the service",
                xy=(0.5, bottom50), xytext=(0.53, 0.15), va="bottom", ha="left",
                fontsize=9, color=INK2,
                arrowprops=dict(arrowstyle="-", color=MUTED, lw=0.8))
    ax.text(0.68, 0.72, "perfect equality", rotation=45, rotation_mode="anchor",
            va="bottom", ha="center", fontsize=9, color=MUTED)
    ax.text(0.05, 0.90, f"Gini = {gini_value:.2f}", fontsize=14, color=INK,
            fontweight="bold")
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.set_aspect("equal")
    style_ax(ax, title="Equity of access to public transport (Lorenz)",
             xlabel="cumulative share of population",
             ylabel="cumulative share of accessible service (21 days)",
             grid_axis="both",
             source=f"{CENSUS} · accessible departures on foot, 03–23 Aug 2026")
    fig.tight_layout()
    return fig


def class_shares(share):
    """
    Population by accessibility class (A–D + no access).

    Parameters:
        share (pd.Series): population per class, indexed like `CLASS_COLOR`.

    Returns:
        matplotlib.figure.Figure
    """
    pct = 100 * share / share.sum()
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.bar(list(CLASS_COLOR), pct.values, color=list(CLASS_COLOR.values()), zorder=3)
    for i, name in enumerate(CLASS_COLOR):
        ax.text(i, pct[name], f"{pct[name]:.1f}%", ha="center", va="bottom",
                fontsize=10, color=INK2)
    style_ax(ax, title="Population by transit accessibility level",
             ylabel="% of population in the study area",
             source=f"{CENSUS} · MCDA = proximity + service + structuring (AHP weights)")
    fig.tight_layout()
    return fig


def class_map(cells, share, *, city, centre, radius_km, struct_stops):
    """
    Print version of the class map — in km relative to the centre, so that the maps
    of the three cities share the same physical scale and are comparable by eye.

    Parameters:
        cells (pd.DataFrame): grid with `lon`, `lat` and `acc_class`.
        share (pd.Series): population per class, for the legend percentages.
        city (str): city name, for the title.
        centre (tuple), radius_km (float): clip.
        struct_stops (pd.DataFrame): structuring stops, marked for orientation.

    Returns:
        matplotlib.figure.Figure
    """
    fig, ax = plt.subplots(figsize=(6.4, 6.6))
    cell_map(ax, cells["lon"], cells["lat"],
             [CLASS_COLOR[c] for c in cells["acc_class"]],
             centre, radius_km=radius_km,
             stops=(struct_stops["stop_lat"], struct_stops["stop_lon"]), stop_size=5)
    handles = [plt.Line2D([], [], marker="s", ls="", ms=9, color=CLASS_COLOR[name],
                          label=f"{name} — {100 * share[name] / share.sum():.0f}%")
               for name in CLASS_COLOR]
    handles.append(plt.Line2D([], [], marker="o", ls="", ms=4, color="#5a5a5a",
                              label="structuring stop"))
    ax.legend(handles=handles, loc="upper left", fontsize=8, labelcolor=INK2,
              frameon=True, facecolor=SURF, edgecolor="none", framealpha=0.92)
    style_ax(ax, title=f"{city} — transit accessibility level (1 km cells)",
             xlabel="km from centre", ylabel="km from centre", grid_axis="both",
             source=f"{CENSUS} · MCDA with AHP weights · walking network distance")
    fig.tight_layout()
    return fig


def lisa_map(cells, *, city, centre, radius_km, moran_i):
    """
    Print version of the LISA cluster map. Grey = not significant, and it dominates
    the figure on purpose: most of the territory forms no cluster at all, and a map
    that hid this would overstate the result.

    Parameters:
        cells (pd.DataFrame): grid with `lon`, `lat` and `lisa`.
        city (str): city name.
        centre (tuple), radius_km (float): clip.
        moran_i (float): global Moran's I, for the provenance line.

    Returns:
        matplotlib.figure.Figure
    """
    palette = {**LISA_COLOR, "ns": LISA_NS}
    fig, ax = plt.subplots(figsize=(6.4, 6.6))
    cell_map(ax, cells["lon"], cells["lat"], [palette[k] for k in cells["lisa"]],
             centre, radius_km=radius_km)
    counts = cells["lisa"].value_counts()
    handles = [plt.Line2D([], [], marker="s", ls="", ms=9, color=LISA_COLOR[name],
                          label=f"{LISA_LABEL[name]} ({int(counts.get(name, 0))})")
               for name in LISA_COLOR]
    handles.append(plt.Line2D([], [], marker="s", ls="", ms=9, color=LISA_NS,
                              label=f"ns ({int(counts.get('ns', 0))})"))
    ax.legend(handles=handles, loc="upper left", fontsize=8, labelcolor=INK2,
              frameon=True, facecolor=SURF, edgecolor="none", framealpha=0.92)
    style_ax(ax, title=f"{city} — accessibility clusters (LISA, α = 0.05)",
             xlabel="km from centre", ylabel="km from centre", grid_axis="both",
             source=f"1 km grid · queen contiguity · 499 permutations · "
                    f"Moran's I = {moran_i:.2f}")
    fig.tight_layout()
    return fig


def moran_scatter(z, lag_z, labels, moran_i):
    """
    Moran scatterplot — the diagnostic behind the global index.

    The slope of the cloud **is** Moran's I, so a flat cloud and a high index cannot
    coexist: the figure is a way to check the number, not to illustrate it.

    Parameters:
        z, lag_z: deviation and spatial lag (output of `moran_lisa`).
        labels: LISA label of each cell.
        moran_i (float): the global index.

    Returns:
        matplotlib.figure.Figure
    """
    sd = z.std()
    zs, lag_zs = z / sd, lag_z / sd
    labels = np.asarray(labels)

    fig, ax = plt.subplots(figsize=(5.8, 5.6))
    ax.axhline(0, color=AXIS, lw=0.8, zorder=1)
    ax.axvline(0, color=AXIS, lw=0.8, zorder=1)
    ns = labels == "ns"
    ax.scatter(zs[ns], lag_zs[ns], s=6, c=GRID, alpha=0.6, lw=0, zorder=2,
               label="ns · not significant")
    for name in LISA_COLOR:
        m = labels == name
        ax.scatter(zs[m], lag_zs[m], s=12, c=LISA_COLOR[name], lw=0, zorder=3,
                   label=LISA_LABEL[name])
    slope = np.polyfit(zs, lag_zs, 1)[0]
    span = np.array([zs.min(), zs.max()])
    ax.plot(span, slope * span, color=INK, lw=1.6, zorder=4)
    ax.text(0.05, 0.92, f"Moran's I = {moran_i:.2f}", transform=ax.transAxes,
            fontsize=13, color=INK, fontweight="bold")
    style_ax(ax, title="Moran scatterplot — accessibility score",
             xlabel="standardised accessibility score (z)",
             ylabel="spatial lag (mean of neighbours)", grid_axis="both")
    ax.legend(loc="lower right", fontsize=7.5, frameon=False)
    fig.tight_layout()
    return fig


def lisa_sensitivity(sens):
    """
    Does the story survive the specification? One row per LISA specification, with
    the baseline highlighted.

    Parameters:
        sens (pd.DataFrame): output of the sensitivity table, with `I`, `HH pop%`,
            `LL pop%`, `HL` and `LH`, and the baseline row **in first position**.

    Returns:
        matplotlib.figure.Figure
    """
    ypos = np.arange(len(sens))[::-1]                 # baseline on top
    is_baseline = np.arange(len(sens)) == 0
    outliers = sens["HL"] + sens["LH"]
    # no 'wspace' in gridspec_kw: it makes the figure incompatible with tight_layout
    fig, (axl, axr) = plt.subplots(1, 2, figsize=(11, 3.9), sharey=True,
                                   gridspec_kw={"width_ratios": [1, 1.15]})

    axl.barh(ypos, sens["I"], color=np.where(is_baseline, BLUE, "#9dc0ea"),
             height=0.62, zorder=3)
    axl.axvline(sens["I"].iloc[0], color=MUTED, ls=":", lw=1.0, zorder=4)
    for y, value in zip(ypos, sens["I"]):
        axl.text(value + 0.012, y, f"{value:.2f}", va="center", fontsize=9, color=INK2)
    axl.set_xlim(0, max(0.9, sens["I"].max() * 1.18))
    style_ax(axl, title="Global Moran's I", grid_axis="x")
    axl.set_yticks(ypos)
    axl.set_yticklabels(sens.index, fontsize=9)

    height = 0.30
    bar_hh = axr.barh(ypos + height / 2, sens["HH pop%"], height=height,
                      color=LISA_COLOR["HH"], zorder=3)
    bar_ll = axr.barh(ypos - height / 2, sens["LL pop%"], height=height,
                      color=LISA_COLOR["LL"], zorder=3)
    for y, hh, ll, out in zip(ypos, sens["HH pop%"], sens["LL pop%"], outliers):
        axr.text(hh + 1, y + height / 2, f"{hh:.0f}%", va="center", fontsize=8.5,
                 color=INK2)
        axr.text(ll + 1, y - height / 2, f"{ll:.1f}%", va="center", fontsize=8.5,
                 color=INK2)
        axr.text(0.985, y, f"{int(out)} outlier cell" + ("s" if out != 1 else ""),
                 transform=axr.get_yaxis_transform(), ha="right", va="center",
                 fontsize=8, color=MUTED)
    axr.set_xlim(0, 100)
    style_ax(axr, title="Population in significant clusters",
             xlabel="% of population", grid_axis="x")
    fig.suptitle("LISA sensitivity — contiguity rule, order, grid scale, "
                 "significance threshold",
                 fontsize=13, color=INK, fontweight="bold", x=0.012, ha="left")
    fig.tight_layout(w_pad=1.2)   # before the figure legend, which sits outside the axes
    fig.legend([bar_hh, bar_ll], ["HH · served core", "LL · access desert"],
               loc="lower right", ncol=2, fontsize=8.5, frameon=False,
               bbox_to_anchor=(1.0, -0.06))
    return fig


def study_area_sensitivity(sweep, radii, official_radius_km):
    """
    How much the study-area radius drives the equity result. Left: Gini and coverage
    gap per radius; right: the stacked Lorenz curves.

    Parameters:
        sweep (accessibility.SweepResult): table and curves per radius.
        radii (list[float]): evaluated radii, in km.
        official_radius_km (float): the radius adopted by the analysis, marked on the figure.

    Returns:
        matplotlib.figure.Figure
    """
    radius_colour = {5.0: "#9dc0ea", 10.0: BLUE, 15.0: "#e8823a", 20.0: "#c0202a"}
    rec = sweep.table
    fig, (axl, axr) = plt.subplots(1, 2, figsize=(11, 4.2))

    xs = np.array(radii, float)
    line_gini, = axl.plot(xs, rec["Gini"], "-o", color=BLUE, lw=2, ms=6, zorder=3,
                          label="Gini (left)")
    for x, value in zip(xs, rec["Gini"]):
        axl.text(x, value + 0.006, f"{value:.3f}", ha="center", fontsize=9, color=INK2)
    axl.set_ylim(rec["Gini"].min() - 0.04, rec["Gini"].max() + 0.04)   # before the marker
    axl.axvline(official_radius_km, color=MUTED, ls=":", lw=1.2, zorder=2)
    axl.text(official_radius_km, axl.get_ylim()[0], " study area used in §0–5",
             va="bottom", fontsize=8.5, color=MUTED)
    style_ax(axl, title="Gini vs study area radius",
             xlabel="study area radius (km)", ylabel="Gini")

    axt = axl.twinx()
    line_gap, = axt.plot(xs, rec["no stop %"], "--s", color=BAD, lw=1.6, ms=5, zorder=3,
                         label="% with no stop in range (right)")
    axt.set_ylabel("% of residents with no stop in walking range", fontsize=10, color=INK2)
    axt.tick_params(colors=MUTED, labelsize=9, length=0)
    axt.spines["top"].set_visible(False)
    axl.legend(handles=[line_gini, line_gap], loc="upper left", fontsize=8.5,
               frameon=False)

    axr.plot([0, 1], [0, 1], ls="--", lw=1.3, color=MUTED, zorder=2)
    for radius in radii:
        cx, cy = sweep.lorenz[radius]
        axr.plot(cx, cy, lw=2.0, color=radius_colour.get(radius, INK2), zorder=3,
                 label=f"R = {radius:.0f} km · "
                       f"Gini {rec.loc[f'R = {radius:.0f} km', 'Gini']:.3f}")
    axr.set_xlim(0, 1)
    axr.set_ylim(0, 1)
    axr.set_aspect("equal")
    style_ax(axr, title="Lorenz curve per study area",
             xlabel="cumulative share of population",
             ylabel="cumulative share of accessible service", grid_axis="both")
    axr.legend(loc="upper left", fontsize=8.5, frameon=False)

    fig.suptitle("Study-area sensitivity — how much does the radius drive "
                 "the equity result?",
                 fontsize=13, color=INK, fontweight="bold", x=0.012, ha="left")
    fig.tight_layout(w_pad=2.0)
    return fig
