import argparse
import re
from datetime import date
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from matplotlib.collections import LineCollection
from matplotlib.dates import DateFormatter, MonthLocator, date2num
from matplotlib.offsetbox import AnnotationBbox, OffsetImage
from PIL import Image

DATA_PATH = Path("./data.csv")
ICONS_DIR = Path("./icons")
OUTPUT_DIR = Path("./images")

JAPANESE_FONTS = [
    "Hiragino Sans",
    "Hiragino Kaku Gothic ProN",
    "IPAexGothic",
    "IPAGothic",
    "Noto Sans CJK JP",
    "Noto Sans JP",
]


def setup_fonts() -> None:
    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in JAPANESE_FONTS:
        if name in available:
            plt.rcParams["font.family"] = name
            return
    print("Warning: Japanese font not found; Japanese labels may not render correctly.")


def sanitize_filename(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "_", name)


def month_offset(dates: pd.Series, months: int) -> pd.Series:
    return dates + pd.DateOffset(months=months)


def load_data(path: Path) -> pd.DataFrame:
    df = pd.read_csv(
        path,
        dtype={"Name": str},
        parse_dates=["Date"],
    )
    return df.sort_values(["Date", "Name"]).reset_index(drop=True)


def ordered_names(df: pd.DataFrame) -> list[str]:
    first = df.groupby("Name", as_index=False)["Date"].min()
    # Match R's dplyr::arrange(Date, Name) locale collation (case-insensitive).
    first["SortName"] = first["Name"].str.casefold()
    first = first.sort_values(["Date", "SortName"])
    return first["Name"].tolist()


def continuous_segments(df: pd.DataFrame) -> pd.DataFrame:
    """Return rows that form a line to the following month (like R's Start/End)."""
    df = df.sort_values(["Name", "Date"])
    next_date = df.groupby("Name")["Date"].shift(-1)
    has_next = next_date == month_offset(df["Date"], 1)
    return pd.DataFrame(
        {
            "Name": df.loc[has_next, "Name"],
            "Start": df.loc[has_next, "Date"],
            "End": next_date[has_next],
        }
    )


def hcl_colors(n: int) -> list[tuple[float, float, float]]:
    """Approximate ggplot2's scales::hue_pal() (hcl(h=seq(15, 375), c=100, l=65))."""
    if n == 0:
        return []
    hues = np.linspace(15, 375, n + 1)[:-1]
    chroma = 100.0
    lightness = 65.0

    # Polar LCH -> LUV (D65) -> XYZ -> sRGB
    u = chroma * np.cos(np.deg2rad(hues))
    v = chroma * np.sin(np.deg2rad(hues))

    # D65 reference white u'n, v'n
    un, vn = 0.19783000664283, 0.46831999493879
    up = u / (13.0 * lightness) + un
    vp = v / (13.0 * lightness) + vn
    y = ((lightness + 16.0) / 116.0) ** 3
    x = y * (9.0 * up) / (4.0 * vp)
    z = y * (12.0 - 3.0 * up - 20.0 * vp) / (4.0 * vp)

    r = 3.2404542 * x - 1.5371385 * y - 0.4985314 * z
    g = -0.9692660 * x + 1.8760108 * y + 0.0415560 * z
    b = 0.0556434 * x - 0.2040259 * y + 1.0572252 * z

    rgb = np.stack([r, g, b], axis=1)
    rgb = np.clip(rgb, 0.0, None)
    rgb = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * rgb ** (1 / 2.4) - 0.055)
    rgb = np.clip(rgb, 0.0, 1.0)
    return [tuple(c) for c in rgb]


def load_icon(name: str, icons_dir: Path) -> np.ndarray | None:
    path = icons_dir / f"{sanitize_filename(name)}.png"
    if not path.exists():
        return None
    with Image.open(path) as im:
        return np.asarray(im.convert("RGBA"))


def draw_chart(
    df: pd.DataFrame,
    names: list[str],
    segments: pd.DataFrame,
    icons_dir: Path,
    xmin: pd.Timestamp,
    xmax: pd.Timestamp,
    icon_size: float,
    major_months: list[int],
    figsize: tuple[float, float],
    output_paths: list[tuple[Path, int]],
) -> None:
    setup_fonts()

    n = len(names)
    y_pos = {name: i for i, name in enumerate(names)}
    colors = hcl_colors(n)
    color_map = dict(zip(names, colors))

    fig = plt.figure(figsize=figsize)
    width_in, height_in = figsize
    # Match R plot.R / theme_bw margins (in inches at 300dpi -> 35, 24, 23, 81 px)
    left = 0.117 / width_in
    right = 1.0 - 0.08 / width_in
    bottom = 0.27 / height_in
    top = 1.0 - 0.077 / height_in
    ax = fig.add_axes([left, bottom, right - left, top - bottom])

    plot_df = df[df["Name"].isin(y_pos)].copy()
    plot_df["y"] = plot_df["Name"].map(y_pos)

    # Horizontal lines between consecutive active months
    seg = segments[segments["Name"].isin(y_pos)].copy()
    line_segments = []
    line_colors = []
    for row in seg.itertuples(index=False):
        y = y_pos[row.Name]
        line_segments.append([(date2num(row.Start), y), (date2num(row.End), y)])
        line_colors.append(color_map[row.Name])
    if line_segments:
        lc = LineCollection(line_segments, colors=line_colors, linewidths=1.5, zorder=2)
        ax.add_collection(lc)

    # Points
    point_colors = [color_map[name] for name in plot_df["Name"]]
    ax.scatter(
        plot_df["Date"],
        plot_df["y"],
        c=point_colors,
        s=18,
        linewidths=0,
        zorder=3,
    )

    # Icons and labels at each user's first appearance
    first_dates = plot_df.groupby("Name")["Date"].min()
    icon_cache: dict[str, np.ndarray | None] = {}
    for name in names:
        if name not in first_dates:
            continue
        y = y_pos[name]
        d = first_dates[name]

        ax.text(
            d - pd.Timedelta(days=15),
            y,
            name,
            ha="right",
            va="center",
            fontsize=8.5,
            color="black",
            zorder=5,
        )

        if name not in icon_cache:
            icon_cache[name] = load_icon(name, icons_dir)
        icon = icon_cache[name]
        if icon is not None:
            # Target displayed size is 0.1 inch; OffsetImage zoom is in 72dpi points.
            zoom = (icon_size * 72.0) / icon.shape[1]
            image_box = OffsetImage(icon, zoom=zoom)
            ab = AnnotationBbox(
                image_box,
                (d, y),
                frameon=False,
                pad=0,
                box_alignment=(0.5, 0.5),
                zorder=4,
            )
            ax.add_artist(ab)

    # Axes limits: R scale_x_date default expansion is 5% on both sides
    span = xmax - xmin
    pad = span * 0.05
    ax.set_xlim(xmin - pad, xmax + pad)
    ax.set_ylim(-0.6, n - 1 + 0.6)

    # Grid and axes styling (theme_bw)
    ax.set_axisbelow(True)
    ax.xaxis.set_major_locator(MonthLocator(bymonth=major_months))
    ax.xaxis.set_minor_locator(MonthLocator(bymonth=list(range(1, 13))))
    ax.xaxis.set_major_formatter(DateFormatter("%Y/%m"))
    ax.grid(axis="x", which="major", color="#EBEBEB", linewidth=0.5, zorder=0)
    ax.grid(axis="x", which="minor", color="#EBEBEB", linewidth=0.25, zorder=0)

    ax.tick_params(
        axis="x",
        which="major",
        direction="out",
        length=3,
        width=0.6,
        colors="#4D4D4D",
        labelsize=8.8,
        pad=3,
    )
    ax.tick_params(axis="x", which="minor", length=0)
    ax.tick_params(axis="y", left=False, labelleft=False)

    for spine in ax.spines.values():
        spine.set_color("#333333")
        spine.set_linewidth(0.6)
    ax.set_facecolor("white")
    fig.patch.set_facecolor("white")

    for out_path, dpi in output_paths:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(out_path, dpi=dpi)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate active users gantt charts.")
    parser.add_argument("--data", type=Path, default=DATA_PATH)
    parser.add_argument("--icons-dir", type=Path, default=ICONS_DIR)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()

    df = load_data(args.data)
    names = ordered_names(df)
    segments = continuous_segments(df)

    # Full period
    xmin_full = df["Date"].min() - pd.DateOffset(months=6)
    xmax_full = df["Date"].max() + pd.Timedelta(days=1) + pd.DateOffset(months=1)

    draw_chart(
        df=df,
        names=names,
        segments=segments,
        icons_dir=args.icons_dir,
        xmin=xmin_full,
        xmax=xmax_full,
        icon_size=0.1,
        major_months=[2, 8],
        figsize=(10, 10),
        output_paths=[
            (args.output_dir / "activeusers_gantt.png", 300),
            (args.output_dir / "activeusers_gantt_thumb.png", 72),
        ],
    )

    # Last 6 months + current month (same logic as R: floor_date(today, "month") - 6 months)
    today = pd.Timestamp(date.today())
    six_months_ago = today.replace(day=1) - pd.DateOffset(months=6)
    df_half = df[df["Date"] > six_months_ago].copy()
    names_half = ordered_names(df_half)
    segments_half = continuous_segments(df_half)

    xmin_half = df_half["Date"].min() - pd.DateOffset(months=2)
    xmax_half = df_half["Date"].max() + pd.Timedelta(days=1) + pd.DateOffset(months=1)

    draw_chart(
        df=df_half,
        names=names_half,
        segments=segments_half,
        icons_dir=args.icons_dir,
        xmin=xmin_half,
        xmax=xmax_half,
        icon_size=0.1,
        major_months=[1, 4, 7, 10],
        figsize=(4, 4),
        output_paths=[
            (args.output_dir / "activeusers_gantt_half.png", 300),
            (args.output_dir / "activeusers_gantt_half_thumb.png", 72),
        ],
    )


if __name__ == "__main__":
    main()
