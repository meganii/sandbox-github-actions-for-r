import argparse
import hashlib
import json
import re
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from matplotlib.collections import LineCollection
from matplotlib.patches import Circle
from PIL import Image, ImageDraw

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

PAPER = "#FBF8F1"
INK = "#2F3A38"
MUTED = "#8A8172"
ACCENT = "#2F7F7A"
ACCENT_DARK = "#1F5F5B"
EMPTY_DOT = "#E8E0D2"
RULE = "#DED2C0"
WARM_ACCENT = "#C96F4A"


def load_icon(name: str, icons_dir: Path) -> Image.Image | None:
    path = icons_dir / f"{sanitize_filename(name)}.png"
    if not path.exists():
        return None
    with Image.open(path) as im:
        return im.convert("RGBA")


def circular_avatar(icon: Image.Image, size: int) -> np.ndarray:
    """Circular avatar cropped to fill the circle (used inside the grid)."""
    scale = 4
    big = size * scale
    resized = icon.resize((big, big), Image.Resampling.LANCZOS)
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, big - 1, big - 1), fill=255)
    resized.putalpha(mask)
    return np.asarray(resized.resize((size, size), Image.Resampling.LANCZOS))


def circular_label_avatar(icon: Image.Image, size: int) -> np.ndarray:
    """Circular badge showing the whole icon without cropping its top/bottom."""
    scale = 4
    big = size * scale
    canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))

    # Fill the circle with the icon's average border colour so the image blends in.
    rgb = np.asarray(icon.convert("RGB"))
    border = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg = tuple(int(v) for v in border.mean(axis=0).round())
    ImageDraw.Draw(canvas).ellipse((0, 0, big - 1, big - 1), fill=bg + (255,))

    inner = int(big / np.sqrt(2))
    resized = icon.resize((inner, inner), Image.Resampling.LANCZOS)
    offset = (big - inner) // 2
    canvas.alpha_composite(resized, (offset, offset))
    return np.asarray(canvas.resize((size, size), Image.Resampling.LANCZOS))


def ordered_recent_names(df_recent: pd.DataFrame) -> list[str]:
    return ordered_names(df_recent)


def draw_full_timeline(df, names, months, icons_dir, out_path, dpi=200):
    setup_fonts()
    margin_left, margin_right, margin_top, margin_bottom = 20, 24, 16, 24
    header_h, row_pitch, col_pitch = 50, 25, 15
    icon_px, icon_gap, name_area, count_area = 22, 7, 160, 32
    mat_x = margin_left + icon_px + icon_gap + name_area + 12
    mat_w = len(months) * col_pitch
    count_x = mat_x + mat_w + 10
    n_users = len(names)
    mat_h = n_users * row_pitch
    width = count_x + count_area + margin_right
    height = margin_top + header_h + mat_h + margin_bottom
    fig = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor=PAPER)
    ax = fig.add_axes([0, 0, 1, 1], facecolor=PAPER)
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.axis("off")
    top_y = height - margin_top - header_h
    bottom_y = top_y - mat_h
    pt = lambda px: px * 72.0 / dpi
    row_center = lambda r: top_y - (r + 0.5) * row_pitch
    col_center = lambda c: mat_x + c * col_pitch + col_pitch / 2
    month_to_col = {m: i for i, m in enumerate(months)}
    active_by_name = {name: {month_to_col[m.to_period("M")] for m in group["Date"]}
                      for name, group in df.groupby("Name")}
    # alternating row bands spanning labels + chart
    band_x0 = margin_left - 8
    band_x1 = count_x + count_area + 8
    for r in range(n_users):
        if r % 2 == 1:
            yc = row_center(r)
            ax.add_patch(plt.Rectangle((band_x0, yc - row_pitch / 2), band_x1 - band_x0, row_pitch,
                                       facecolor="#F3ECDF", edgecolor="none", zorder=0))
    # faint empty slots
    ix, iy = [], []
    for r, name in enumerate(names):
        yc = row_center(r)
        active = active_by_name.get(name, set())
        for c in range(len(months)):
            if c not in active:
                ix.append(col_center(c)); iy.append(yc)
    ax.scatter(ix, iy, s=pt(2.6) ** 2, c="#DED4C3", linewidths=0, zorder=1)
    # bars
    segs = []
    dots_x, dots_y = [], []
    for r, name in enumerate(names):
        yc = row_center(r)
        cols = sorted(active_by_name.get(name, set()))
        if not cols: continue
        start = prev = cols[0]
        for c in cols[1:]:
            if c == prev + 1:
                prev = c
            else:
                if start == prev:
                    dots_x.append(col_center(start)); dots_y.append(yc)
                else:
                    segs.append([(col_center(start), yc), (col_center(prev), yc)])
                start = prev = c
        if start == prev:
            dots_x.append(col_center(start)); dots_y.append(yc)
        else:
            segs.append([(col_center(start), yc), (col_center(prev), yc)])
    if segs:
        ax.add_collection(LineCollection(segs, colors=ACCENT, linewidths=pt(6.2),
                                         capstyle="round", zorder=3))
    if dots_x:
        ax.scatter(dots_x, dots_y, s=pt(7.0) ** 2, c=ACCENT, linewidths=0, zorder=3)
    # labels
    label_cache = {}
    for r, name in enumerate(names):
        yc = row_center(r)
        icon_x = margin_left
        ax.text(icon_x + icon_px + icon_gap, yc, name, ha="left", va="center",
                fontsize=pt(13), color=INK, zorder=4)
        if name not in label_cache:
            icon = load_icon(name, icons_dir)
            label_cache[name] = circular_label_avatar(icon, icon_px) if icon else None
        lav = label_cache[name]
        if lav is not None:
            ax.imshow(lav, extent=(icon_x, icon_x + icon_px, yc - icon_px / 2, yc + icon_px / 2),
                      interpolation="bilinear", zorder=3, aspect="auto")
        ax.text(count_x + count_area, yc, str(len(active_by_name.get(name, set()))),
                ha="right", va="center", fontsize=pt(10), color=MUTED, zorder=4)
    # header
    for c, month in enumerate(months):
        ax.text(col_center(c), top_y + 13, str(month.month), ha="center", va="center",
                fontsize=pt(9), color=MUTED, zorder=6)
    years = {}
    for c, month in enumerate(months):
        years.setdefault(month.year, []).append(c)
    for year, cols in years.items():
        x0 = mat_x + min(cols) * col_pitch; x1 = mat_x + (max(cols) + 1) * col_pitch
        ax.text((x0 + x1) / 2, top_y + 34, str(year), ha="center", va="center",
                fontsize=pt(14), fontweight="bold", color=INK, zorder=6)
    lines = []
    for year, cols in years.items():
        if min(cols) == 0: continue
        x = mat_x + min(cols) * col_pitch
        lines.append([(x, bottom_y - 4), (x, top_y + 4)])
    ax.add_collection(LineCollection(lines, colors="#D6C8B2", linewidths=pt(1.0), zorder=2))
    ax.text(count_x + count_area, top_y + 13, "月数", ha="right", va="center",
            fontsize=pt(9), color=MUTED, zorder=6)
    last_x = col_center(len(months) - 1)
    ax.plot([last_x, last_x], [bottom_y - 4, top_y - 2], color=WARM_ACCENT,
            linewidth=pt(1.2), alpha=0.6, zorder=2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi, facecolor=PAPER)
    plt.close(fig)


def draw_recent(
    df: pd.DataFrame,
    months: pd.PeriodIndex,
    icons_dir: Path,
    out_path: Path,
    dpi: int = 200,
    highlight_last: bool = True,
) -> None:
    setup_fonts()

    df_recent = df[df["Date"].dt.to_period("M").isin(months)].copy()
    names = ordered_recent_names(df_recent)
    n_users = len(names)

    margin_left = 26
    margin_right = 26
    margin_top = 18
    margin_bottom = 24
    header_h = 66
    row_pitch = 56
    col_pitch = 52
    avatar_px = 38
    label_icon_px = 34
    icon_gap = 8
    name_area = 175
    count_area = 30
    footer_h = 52

    mat_x = margin_left + label_icon_px + icon_gap + name_area + 16
    mat_w = len(months) * col_pitch
    count_x = mat_x + mat_w + 12
    width = count_x + count_area + margin_right

    mat_h = n_users * row_pitch
    height = margin_top + header_h + mat_h + footer_h + margin_bottom

    fig = plt.figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor=PAPER)
    ax = fig.add_axes([0, 0, 1, 1], facecolor=PAPER)
    ax.set_xlim(0, width)
    ax.set_ylim(0, height)
    ax.axis("off")

    top_y = height - margin_top - header_h
    bottom_y = top_y - mat_h

    def row_center(r: int) -> float:
        return top_y - (r + 0.5) * row_pitch

    def col_center(c: int) -> float:
        return mat_x + c * col_pitch + col_pitch / 2

    def pt(px: float) -> float:
        return px * 72.0 / dpi

    month_to_col = {m: i for i, m in enumerate(months)}
    active_by_name: dict[str, set[int]] = {}
    for name, group in df_recent.groupby("Name"):
        active_by_name[name] = {month_to_col[m.to_period("M")] for m in group["Date"]}

    icon_cache: dict[str, Image.Image | None] = {}
    avatar_cache: dict[tuple[str, int], np.ndarray | None] = {}
    label_cache: dict[tuple[str, int], np.ndarray | None] = {}

    def get_icon(name: str) -> Image.Image | None:
        if name not in icon_cache:
            icon_cache[name] = load_icon(name, icons_dir)
        return icon_cache[name]

    def get_avatar(name: str, size: int) -> np.ndarray | None:
        key = (name, size)
        if key not in avatar_cache:
            icon = get_icon(name)
            avatar_cache[key] = circular_avatar(icon, size) if icon else None
        return avatar_cache[key]

    def get_label_avatar(name: str, size: int) -> np.ndarray | None:
        key = (name, size)
        if key not in label_cache:
            icon = get_icon(name)
            label_cache[key] = circular_label_avatar(icon, size) if icon else None
        return label_cache[key]

    # Monthly participant counts
    month_counts = [0] * len(months)
    for name in names:
        for c in active_by_name.get(name, set()):
            month_counts[c] += 1

    # Draw monthly cells
    for r, name in enumerate(names):
        yc = row_center(r)
        active = active_by_name.get(name, set())
        for c in range(len(months)):
            xc = col_center(c)
            if c in active:
                ax.add_patch(
                    Circle(
                        (xc, yc),
                        radius=avatar_px / 2 + 1.5,
                        facecolor="#FFFFFF",
                        edgecolor=RULE,
                        linewidth=pt(1.0),
                        zorder=2,
                    )
                )
                avatar = get_avatar(name, avatar_px)
                if avatar is not None:
                    ax.imshow(
                        avatar,
                        extent=(
                            xc - avatar_px / 2,
                            xc + avatar_px / 2,
                            yc - avatar_px / 2,
                            yc + avatar_px / 2,
                        ),
                        interpolation="bilinear",
                        zorder=3,
                        aspect="auto",
                    )
            else:
                ax.scatter(
                    [xc],
                    [yc],
                    s=pt(6.0) ** 2,
                    c=EMPTY_DOT,
                    linewidths=0,
                    zorder=1,
                )

        # Left label: avatar + name
        icon_x = margin_left
        label_avatar = get_label_avatar(name, label_icon_px)
        if label_avatar is not None:
            ax.imshow(
                label_avatar,
                extent=(
                    icon_x,
                    icon_x + label_icon_px,
                    yc - label_icon_px / 2,
                    yc + label_icon_px / 2,
                ),
                interpolation="bilinear",
                zorder=3,
                aspect="auto",
            )
        ax.text(
            icon_x + label_icon_px + icon_gap,
            yc,
            name,
            ha="left",
            va="center",
            fontsize=pt(15),
            color=INK,
            zorder=4,
        )

        # Total active months during the period
        ax.text(
            count_x + count_area,
            yc,
            str(len(active)),
            ha="right",
            va="center",
            fontsize=pt(12),
            color=MUTED,
            zorder=4,
        )

    # Year label and month labels
    year = months[0].year
    if months[0].year == months[-1].year:
        year_label = str(year)
    else:
        year_label = f"{months[0].year} / {months[-1].year}"
    ax.text(
        mat_x + mat_w / 2,
        top_y + 42,
        year_label,
        ha="center",
        va="center",
        fontsize=pt(22),
        fontweight="bold",
        color=INK,
        zorder=4,
    )
    for c, month in enumerate(months):
        xc = col_center(c)
        is_last = highlight_last and c == len(months) - 1
        ax.text(
            xc,
            top_y + 18,
            f"{month.month}月",
            ha="center",
            va="center",
            fontsize=pt(13),
            fontweight="bold" if is_last else "normal",
            color=WARM_ACCENT if is_last else MUTED,
            zorder=4,
        )
        if is_last:
            ax.plot(
                [xc - col_pitch / 2 + 8, xc + col_pitch / 2 - 8],
                [top_y + 7, top_y + 7],
                color=WARM_ACCENT,
                linewidth=pt(2.4),
                solid_capstyle="round",
                zorder=5,
            )

    ax.text(
        count_x + count_area,
        top_y + 18,
        "月数",
        ha="right",
        va="center",
        fontsize=pt(11),
        color=MUTED,
        zorder=4,
    )

    # Separator before footer and monthly counts
    footer_rule_y = bottom_y - 12
    ax.plot(
        [margin_left, count_x + count_area],
        [footer_rule_y, footer_rule_y],
        color=RULE,
        linewidth=pt(1.0),
        zorder=2,
    )
    ax.text(
        margin_left,
        footer_rule_y - 22,
        "月ごとの参加人数",
        ha="left",
        va="center",
        fontsize=pt(12),
        color=MUTED,
        zorder=4,
    )
    for c, count in enumerate(month_counts):
        ax.text(
            col_center(c),
            footer_rule_y - 22,
            str(count),
            ha="center",
            va="center",
            fontsize=pt(14),
            fontweight="bold",
            color=ACCENT_DARK,
            zorder=4,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi, facecolor=PAPER)
    plt.close(fig)


def year_fingerprint(
    year: int,
    df_year: pd.DataFrame,
    icons_dir: Path,
    source_hash: str,
) -> str:
    h = hashlib.sha256()
    h.update(f"{year}\n{source_hash}\n".encode("utf-8"))
    for row in df_year.sort_values(["Date", "Name"]).itertuples(index=False):
        h.update(f"{row.Name}\t{row.Date:%Y-%m-%d}\n".encode("utf-8"))
    for name in sorted(df_year["Name"].unique()):
        h.update(name.encode("utf-8"))
        h.update(b"\0")
        path = icons_dir / f"{sanitize_filename(name)}.png"
        if path.exists():
            h.update(path.read_bytes())
        else:
            h.update(b"<missing>")
        h.update(b"\0")
    return h.hexdigest()


def make_thumbnail(src_path: Path, dst_path: Path, width: int) -> None:
    with Image.open(src_path) as im:
        height = round(im.height * width / im.width)
        resized = im.resize((width, height), Image.Resampling.LANCZOS).convert("RGB")
        resized.save(dst_path)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate monthly attendance heatmaps.")
    parser.add_argument("--data", type=Path, default=Path("./data.csv"))
    parser.add_argument("--icons-dir", type=Path, default=Path("./icons"))
    parser.add_argument("--output-dir", type=Path, default=Path("./images"))
    parser.add_argument(
        "--force",
        action="store_true",
        help="Regenerate yearly heatmaps even when their data has not changed.",
    )
    args = parser.parse_args()

    df = load_data(args.data)
    all_months = pd.period_range(
        df["Date"].min().to_period("M"), df["Date"].max().to_period("M"), freq="M"
    )
    names = ordered_names(df)

    overview_path = args.output_dir / "activeusers_timeline.png"
    draw_full_timeline(df, names, all_months, args.icons_dir, overview_path)
    overview_thumb = args.output_dir / "activeusers_timeline_thumb.png"
    make_thumbnail(overview_path, overview_thumb, width=720)
    print(f"Wrote {overview_path} and {overview_thumb}")

    manifest_path = args.output_dir / ".heatmap_manifest.json"
    manifest: dict[str, str] = {}
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    source_hash = hashlib.sha256(Path(__file__).resolve().read_bytes()).hexdigest()
    latest_month = all_months[-1]
    new_manifest: dict[str, str] = {}
    years = sorted({m.year for m in all_months})

    for year in years:
        year_months = pd.PeriodIndex([m for m in all_months if m.year == year], freq="M")
        df_year = df[df["Date"].dt.year == year].copy()
        fingerprint = year_fingerprint(year, df_year, args.icons_dir, source_hash)
        new_manifest[str(year)] = fingerprint

        heatmap_path = args.output_dir / f"activeusers_attendance_{year}.png"
        thumb_path = args.output_dir / f"activeusers_attendance_{year}_thumb.png"
        unchanged = (
            not args.force
            and manifest.get(str(year)) == fingerprint
            and heatmap_path.exists()
            and thumb_path.exists()
        )
        if unchanged:
            print(f"Unchanged {heatmap_path}")
            continue

        draw_recent(
            df_year,
            year_months,
            args.icons_dir,
            heatmap_path,
            highlight_last=latest_month in year_months,
        )
        make_thumbnail(heatmap_path, thumb_path, width=480)
        print(f"Wrote {heatmap_path} and {thumb_path}")

    if new_manifest != manifest:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(
            json.dumps(new_manifest, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
