import io
import argparse
from pathlib import Path

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd
import requests
from matplotlib.ticker import FuncFormatter, MultipleLocator

DEFAULT_URL = (
    "https://github.com/meganii/sandbox-github-actions-scheduler/"
    "releases/latest/download/pages.parquet"
)
DEFAULT_OUTPUT = Path("./images/stats.png")
PAGE_UNIT = 1000

PAPER = "#FBF8F1"
INK = "#2F3A38"
MUTED = "#8A8172"
GRID = "#E4DBCB"
ACCENT = "#2F7F7A"
WARM_ACCENT = "#C96F4A"


def fetch_pages(url: str) -> pd.DataFrame:
    response = requests.get(url, timeout=60)
    response.raise_for_status()

    df = pd.read_parquet(
        io.BytesIO(response.content),
        columns=["title", "created", "updated"],
    )

    # 旧 stats/pages.json は created 昇順だったので明示的に並べ替える
    df = df.sort_values(["created", "title"]).reset_index(drop=True)
    df.insert(0, "page_num", range(1, len(df) + 1))

    df["created"] = (
        pd.to_datetime(df["created"], unit="s", utc=True)
        .dt.tz_localize(None)
        .dt.normalize()
    )
    df["updated"] = (
        pd.to_datetime(df["updated"], unit="s", utc=True)
        .dt.tz_localize(None)
        .dt.normalize()
    )
    return df


def monthly_counts(df: pd.DataFrame) -> pd.DataFrame:
    periods = df["created"].dt.to_period("M")
    month_index = pd.period_range(periods.min(), periods.max(), freq="M")
    counts = periods.value_counts().reindex(month_index, fill_value=0).sort_index()
    return pd.DataFrame({"month": counts.index.to_timestamp(), "n": counts.to_numpy()})


def milestones(df: pd.DataFrame, page_unit: int = PAGE_UNIT) -> pd.DataFrame:
    df2 = df[df["page_num"] % page_unit == 0].copy()
    previous = df2["created"].shift(1)
    previous.iloc[0] = pd.Timestamp("2020-01-19")
    days = (df2["created"] - previous).dt.days
    df2["Δpages/days"] = (page_unit / days).round(1)
    return df2[["page_num", "created", "Δpages/days"]]


def plot_stats(df: pd.DataFrame, month_counts: pd.DataFrame, df2: pd.DataFrame, out_path: Path) -> None:
    fig, (ax1, ax2) = plt.subplots(
        2,
        1,
        figsize=(13, 8.8),
        dpi=200,
        sharex=True,
        facecolor=PAPER,
        gridspec_kw={"hspace": 0.16, "height_ratios": [1.15, 1]},
    )
    plt.subplots_adjust(left=0.09, right=0.97, top=0.94, bottom=0.15)

    for ax in (ax1, ax2):
        ax.set_facecolor(PAPER)
        ax.grid(True, color=GRID, linewidth=0.8, zorder=0)
        ax.set_axisbelow(True)
        for spine in ("top", "right", "left"):
            ax.spines[spine].set_visible(False)
        ax.spines["bottom"].set_color(GRID)
        ax.tick_params(colors=MUTED, labelsize=11)

    # Total pages
    ax1.plot(df["created"], df["page_num"], color=ACCENT, linewidth=2.0, zorder=3)
    ax1.scatter(
        df2["created"],
        df2["page_num"],
        s=42,
        color=WARM_ACCENT,
        edgecolors=PAPER,
        linewidths=1.2,
        zorder=4,
    )
    ax1.set_title("Total pages", loc="left", fontsize=17, color=INK, pad=8, fontweight="bold")
    ax1.set_ylabel("page_num", fontsize=13, color=INK)
    ax1.tick_params(axis="x", which="both", bottom=False)
    ax1.yaxis.set_major_locator(MultipleLocator(5000))
    ax1.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))

    # Pages created per month
    ax2.bar(
        month_counts["month"],
        month_counts["n"],
        width=20,
        color=ACCENT,
        alpha=0.85,
        zorder=3,
    )
    ax2.set_title("Pages per month", loc="left", fontsize=17, color=INK, pad=8, fontweight="bold")
    ax2.set_ylabel("page_num", fontsize=13, color=INK)
    ax2.set_xlabel("Created Month", fontsize=14, color=INK, labelpad=10)
    ax2.yaxis.set_major_locator(MultipleLocator(400))
    ax2.yaxis.set_major_formatter(FuncFormatter(lambda value, _: f"{value:,.0f}"))

    # Shared x axis: show month labels every 3 months, with monthly minor ticks.
    min_month = month_counts["month"].min()
    max_month = month_counts["month"].max() + pd.DateOffset(months=1)
    ax2.set_xlim(min_month, max_month)
    ax2.xaxis.set_major_locator(mdates.MonthLocator(interval=3))
    ax2.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax2.xaxis.set_minor_locator(mdates.MonthLocator())
    ax2.tick_params(axis="x", which="major", rotation=45, labelright=False)
    for label in ax2.get_xticklabels():
        label.set_horizontalalignment("right")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=200, facecolor=PAPER)
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser(description="Plot Scrapbox project page statistics.")
    parser.add_argument("--url", default=DEFAULT_URL, help="URL of the pages.json statistics feed.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args()

    df = fetch_pages(args.url)
    month_counts = monthly_counts(df)
    df2 = milestones(df)
    plot_stats(df, month_counts, df2, args.output)
    print(f"Wrote {args.output}")


if __name__ == "__main__":
    main()
