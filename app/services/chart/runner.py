"""chart service — render matplotlib charts from an uploaded dataframe.

args:
  file_id:    str | "latest"
  chart_type: "bar" | "line" | "scatter" | "pie" | "hist" | "auto"  (default "auto")
  x:          column name for the x-axis (optional; defaults to first column)
  y:          column name OR list of column names for the y-axis
  agg:        "sum" | "mean" | "count" | None  — if set, group by x and aggregate y
  title:      string (optional)
  top_n:      int — keep only the top N rows after sorting/aggregating (optional)
"""
from __future__ import annotations

import logging
import os
import uuid
from typing import Any, Dict, List, Optional

from app.config.settings import settings
from app.core.store import get_file
from app.services.types import ServiceContext, ServiceResult

logger = logging.getLogger(__name__)

GENERATED_SUBDIR = "generated"
ALLOWED_CHARTS = {"bar", "line", "scatter", "pie", "hist", "auto"}
ALLOWED_AGG = {"sum", "mean", "count", "median", "min", "max", None}


def _generated_dir() -> str:
    base = settings.UPLOAD_FOLDER_PATH or "./uploads"
    path = os.path.join(base, GENERATED_SUBDIR)
    os.makedirs(path, exist_ok=True)
    return path


def _normalize_y(y: Any, df_cols: List[str]) -> List[str]:
    if y is None:
        return []
    if isinstance(y, str):
        return [y] if y in df_cols else []
    if isinstance(y, list):
        return [c for c in y if isinstance(c, str) and c in df_cols]
    return []


def _pick_auto_chart(df, x: Optional[str], ys: List[str]) -> str:
    import pandas as pd

    if not ys:
        return "hist" if x and pd.api.types.is_numeric_dtype(df[x]) else "bar"
    if x and pd.api.types.is_numeric_dtype(df[x]) and pd.api.types.is_numeric_dtype(df[ys[0]]):
        return "scatter"
    if x and len(df) > 30:
        return "line"
    return "bar"


async def run(ctx: ServiceContext, args: Dict[str, Any]) -> ServiceResult:
    file_id = args.get("file_id") or "latest"
    if file_id == "latest" and ctx.attached_file_ids:
        file_id = ctx.attached_file_ids[-1]

    record = get_file(file_id)
    if not record:
        return ServiceResult(success=False, error=f"file_id '{file_id}' not found")
    if record.get("kind") != "tabular":
        return ServiceResult(success=False, error=f"file '{record.get('filename')}' is not tabular")

    df = record.get("df")
    if df is None or len(df) == 0:
        return ServiceResult(success=False, error="dataframe is empty or missing")

    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    chart_type = (args.get("chart_type") or "auto").lower()
    if chart_type not in ALLOWED_CHARTS:
        return ServiceResult(
            success=False,
            error=f"chart_type must be one of {sorted(ALLOWED_CHARTS)}",
        )

    df_cols: List[str] = [str(c) for c in df.columns]
    df = df.copy()
    df.columns = df_cols

    x = args.get("x")
    if x and x not in df_cols:
        return ServiceResult(success=False, error=f"x column '{x}' not found")
    if not x:
        x = df_cols[0]

    ys = _normalize_y(args.get("y"), df_cols)
    if not ys:
        for c in df_cols:
            if c == x:
                continue
            try:
                if df[c].dtype.kind in {"i", "f"}:
                    ys = [c]
                    break
            except Exception:
                pass

    agg = args.get("agg")
    if agg not in ALLOWED_AGG:
        agg = None

    plot_df = df.copy()
    if agg and ys:
        try:
            grouped = plot_df.groupby(x)[ys]
            plot_df = getattr(grouped, agg)().reset_index()
        except Exception as e:
            logger.warning("aggregation failed: %s", e)

    top_n = args.get("top_n")
    if isinstance(top_n, int) and top_n > 0 and ys:
        try:
            plot_df = plot_df.sort_values(by=ys[0], ascending=False).head(top_n)
        except Exception:
            plot_df = plot_df.head(top_n)

    if chart_type == "auto":
        chart_type = _pick_auto_chart(plot_df, x, ys)

    title = args.get("title") or f"{chart_type} of {ys or [x]} by {x}"

    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=140)
    try:
        if chart_type == "bar" and ys:
            plot_df.plot(kind="bar", x=x, y=ys, ax=ax, legend=len(ys) > 1)
        elif chart_type == "line" and ys:
            plot_df.plot(kind="line", x=x, y=ys, ax=ax, legend=len(ys) > 1, marker="o")
        elif chart_type == "scatter" and ys:
            plot_df.plot(kind="scatter", x=x, y=ys[0], ax=ax)
        elif chart_type == "hist":
            target = ys[0] if ys else x
            plot_df[target].dropna().plot(kind="hist", bins=20, ax=ax)
            ax.set_xlabel(target)
        elif chart_type == "pie" and ys:
            try:
                series = plot_df.set_index(x)[ys[0]]
                series.plot(kind="pie", ax=ax, autopct="%1.1f%%")
                ax.set_ylabel("")
            except Exception:
                plot_df[ys[0]].plot(kind="pie", ax=ax, autopct="%1.1f%%")
        else:
            return ServiceResult(
                success=False,
                error=f"could not render chart_type={chart_type} with x={x} y={ys}",
            )

        ax.set_title(title)
        try:
            for label in ax.get_xticklabels():
                label.set_rotation(30)
                label.set_horizontalalignment("right")
        except Exception:
            pass

        fig.tight_layout()
        fname = f"chart_{uuid.uuid4().hex[:10]}.png"
        fpath = os.path.join(_generated_dir(), fname)
        fig.savefig(fpath, dpi=140, bbox_inches="tight")
    except Exception as e:
        logger.exception("matplotlib failed")
        plt.close(fig)
        return ServiceResult(success=False, error=f"chart render failed: {e}")
    finally:
        plt.close(fig)

    image_url = f"/generated/{fname}"

    summary = (
        f"Rendered a {chart_type} chart titled {title!r} from {record.get('filename')}, "
        f"plotting {ys or [x]} against {x}"
        + (f" (aggregated by {agg})" if agg else "")
        + f". {len(plot_df)} rows used. URL: {image_url}"
    )

    return ServiceResult(
        success=True,
        content=summary,
        metadata={
            "image_url": image_url,
            "chart_type": chart_type,
            "x": x,
            "y": ys,
            "agg": agg,
            "title": title,
            "rows_plotted": int(len(plot_df)),
            "file_id": record.get("file_id"),
            "filename": record.get("filename"),
        },
    )
