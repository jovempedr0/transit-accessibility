"""Visual style shared by the accessibility notebooks.

The same palette and the same `style_ax` were copied across the three notebooks, which
meant a report figure came out with a different grid tone from the others whenever
someone adjusted only one copy. Here they have a single home.

The style is deliberately sober — near-white background, no frame, thin grid behind
the data, left-aligned title — because the figures go into a printed document and not
onto a screen.
"""
from pathlib import Path

import matplotlib.pyplot as plt

# --- palette ------------------------------------------------------------------
# Three ink levels (text, secondary text, supporting text) and three surface
# levels (grid, axis, background). Semantic colours after.
INK = "#0b0b0b"
INK2 = "#52514e"
MUTED = "#898781"
GRID = "#e1e0d9"
AXIS = "#c3c2b7"
SURF = "#fcfcfb"

BLUE = "#2a78d6"
GOOD = "#0ca30c"
BAD = "#d03b3b"
WARN = "#eda100"

#: Accessibility classes, best to worst. The order is that of the chart and the legend.
CLASS_COLOR = {
    "Excellent": "#1a7a3a",
    "Good": "#8bc34a",
    "Fair": "#f6c445",
    "Poor": "#e8823a",
    "No access": BAD,
}

#: LISA quadrants. 'ns' is outside the dictionary because it is not a cluster — it is
#: the absence of one, and on the maps it enters as a background grey (`LISA_NS`).
LISA_COLOR = {"HH": "#1a7a3a", "LL": "#c0202a", "HL": WARN, "LH": "#7a5cc0"}
LISA_LABEL = {
    "HH": "HH · served core",
    "LL": "LL · access desert",
    "HL": "HL · served outlier",
    "LH": "LH · gap outlier",
}
LISA_NS = "#dcdcd6"


def use_report_style():
    """Apply the report's rcParams. Call once, at the top of the notebook."""
    plt.rcParams.update({
        "figure.dpi": 120,
        "savefig.dpi": 150,
        "figure.facecolor": SURF,
        "axes.facecolor": SURF,
        "savefig.facecolor": SURF,
        "savefig.bbox": "tight",
        "font.size": 10,
        "font.family": "sans-serif",
    })


def style_ax(ax, title=None, xlabel=None, ylabel=None, source=None, grid_axis="y"):
    """
    Apply the report style to an axis and return the axis itself.

    Parameters:
        ax: matplotlib axis.
        title (str | None): title, left-aligned like a newspaper chart.
        xlabel (str | None), ylabel (str | None): axis labels.
        source (str | None): provenance line below the x axis. Not decoration:
            every figure that leaves here goes into a report where the question "where
            did this number come from?" must be answerable from the image itself.
        grid_axis (str): 'x', 'y', 'both', or any other value to draw no grid.

    Returns:
        ax
    """
    if title:
        ax.set_title(title, fontsize=13, color=INK, fontweight="bold", pad=10, loc="left")
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=10, color=INK2)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=10, color=INK2)
    if grid_axis in ("x", "y", "both"):
        ax.grid(True, axis=grid_axis, color=GRID, lw=0.7, zorder=0)
    ax.set_axisbelow(True)
    ax.tick_params(colors=MUTED, labelsize=9, length=0)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)
    if source:
        ax.text(0, -0.18, source, transform=ax.transAxes, fontsize=8, color=MUTED)
    return ax


class FigureSaver:
    """
    Save a city's figures and maps into a results directory, prefixing the file
    name with the city.

    The prefix used to be written by hand in every call (`'brno_equity_lorenz.png'`),
    which is exactly the kind of literal that survives a copy-paste between notebooks
    and makes one city's figure overwrite another's.

    Parameters:
        outdir (Path): output directory, created if it does not exist.
        city (str): city name; becomes the lowercase prefix.
    """

    def __init__(self, outdir: Path, city: str):
        self.outdir = Path(outdir)
        self.outdir.mkdir(parents=True, exist_ok=True)
        self.prefix = city.lower()

    def path(self, name: str) -> Path:
        """Full path of an output file, already prefixed with the city."""
        return self.outdir / f"{self.prefix}_{name}"

    def figure(self, fig, name: str) -> Path:
        """Save a matplotlib figure as `<city>_<name>` and return the path."""
        dst = self.path(name)
        fig.savefig(dst)
        print("saved", dst)
        return dst

    def folium(self, fmap, name: str) -> Path:
        """Save a folium map as `<city>_<name>` and return the path."""
        dst = self.path(name)
        fmap.save(str(dst))
        print("saved", dst)
        return dst
