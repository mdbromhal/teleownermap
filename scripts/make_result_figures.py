"""Paper figures for the results: dev cases, negative controls, RMD coverage, planted
structures, match accuracy, the merge comparison and the NANP/RMD name links.

Run `python scripts/make_result_figures.py` (needs the `figures` extra) to write PDF, PNG and
SVG files to results/figures/.

Every number is parsed from the generated files in results/ (never from the database), so a
figure can't disagree with the tables. A parse that finds an unexpected layout raises instead
of drawing a partial figure.

- dev_cases: one bar per licensee showing where ownership ends (named owners / public
  shareholders / unknown; the part that depends on where a reported share range falls is
  hatched), plus any controller the full view finds that the disclosed view does not.
  Disclosed and full give the same equity numbers for every case (decisions.md 2026-12-03);
  the script checks that and fails if it ever stops being true.
- negative_controls: per view, FRNs with no alarm, only correct alarms, false and correct, or
  only false alarms, and why each alarming owner alarmed (the reviewed labels).
- rmd_coverage: how many Robocall Mitigation Database providers we can see owners for,
  domestic and foreign stacked.
- planted: plants found per pattern and view, against the expected count.
- match_precision: precision of accepted matches and share of same-entity pairs below the
  threshold, with 95% Wilson intervals.
- merge: current vs NANP/RMD merge variants A and B: links at score >= 0.9 per matching run
  and precision with 95% Wilson intervals (numbers parsed as for `tab:merge`).
- staging_links: NANP and RMD name links to FCC/GLEIF companies: share linked and hand-label
  precision with 95% Wilson intervals (numbers parsed as for the `tab:staging-links` table).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
OUT_DIR = RESULTS / "figures"

plt.rcParams.update(
    {
        "font.family": "DejaVu Sans",
        "font.size": 7,
        "pdf.fonttype": 42,  # embed TrueType so the PDF text stays selectable
        "svg.hashsalt": "teleownermap",  # stable SVG ids, so reruns don't change the files
        "ps.fonttype": 42,
        "axes.edgecolor": "#999999",
        "axes.linewidth": 0.6,
        "xtick.color": "#666666",
        "ytick.color": "#222222",
        "xtick.major.width": 0.6,
        "ytick.major.size": 0,
        "svg.fonttype": "none",
    }
)

INK = "#191919"
MUTED = "#666666"
GRID = "#e5e5e5"
SURFACE = "#ffffff"
# Categorical slots 1-3 of the reference palette (validated adjacent and all-pairs, light).
BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
UNKNOWN = "#b8b8b8"  # absence of an owner, so neutral gray rather than a hue
RANGE = "#ffffff"
SEQ = ["#eef4fc", "#c6dcf6", "#8fbbee", "#4f94e4", "#257de0"]  # single-hue blue ramp

_PCT = r"(\d+(?:\.\d+)?)%"
_RANGE = re.compile(rf"^{_PCT}(?:–{_PCT})?$")


def pct_range(text: str) -> tuple[float, float]:
    """'15.0%' -> (0.15, 0.15); '0.0%–30.0%' -> (0.0, 0.3)."""
    m = _RANGE.match(text.strip())
    if not m:
        raise ValueError(f"not a percentage or range: {text!r}")
    lo = float(m.group(1)) / 100
    hi = float(m.group(2)) / 100 if m.group(2) else lo
    return lo, hi


def md_rows(lines: list[str]) -> list[list[str]]:
    """Cells of a markdown table's body rows (header and separator skipped)."""
    rows = [[c.strip() for c in ln.strip().strip("|").split("|")] for ln in lines]
    return [r for r in rows[2:] if not all(set(c) <= set("-: ") for c in r)]


def tables(text: str) -> list[list[str]]:
    """Each markdown table in `text` as its list of lines."""
    out: list[list[str]] = []
    cur: list[str] = []
    for ln in text.splitlines():
        if ln.startswith("|"):
            cur.append(ln)
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def save(fig, name: str) -> None:
    # pdf for the paper, png for slides, svg for the web
    for ext in ("pdf", "png", "svg"):
        # No creation date, so a rerun with the same numbers gives the same file.
        meta = {"pdf": {"CreationDate": None}, "svg": {"Date": None}}.get(ext, {})
        fig.savefig(OUT_DIR / f"{name}.{ext}", dpi=300, facecolor=SURFACE, metadata=meta)
    plt.close(fig)
    print(f"wrote {OUT_DIR / name}.pdf/.png/.svg")


def recessive(ax, axis: str = "x") -> None:
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.grid(axis=axis, color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


# --- Dev cases --------------------------------------------------------------------------------


@dataclass
class DevView:
    case: str
    licensee: str
    view: str
    metrics: dict[str, str] = field(default_factory=dict)
    endpoints: dict[str, tuple[float, float]] = field(default_factory=dict)

    def controllers(self) -> list[str]:
        reach = self.metrics.get("Control reach", "—")
        if reach == "—":
            return []
        return [re.sub(r"\s*\(\d+\)$", "", p.strip()) for p in reach.split(";")]

    def mix(self) -> dict[str, tuple[float, float]]:
        """Probability range that ownership ends at a named owner, the public, or unknown."""
        out = {"named": [0.0, 0.0], "public": [0.0, 0.0], "unknown": [0.0, 0.0]}
        for name, (lo, hi) in self.endpoints.items():
            kind = name.split(":", 1)[0] if ":" in name else "named"
            kind = kind if kind in out else "named"
            out[kind][0] += lo
            out[kind][1] += hi
        return {k: (min(lo, 1.0), min(hi, 1.0)) for k, (lo, hi) in out.items()}


def parse_dev_cases(path: Path = RESULTS / "dev_cases.md") -> list[DevView]:
    views: list[DevView] = []
    case = None
    section: list[str] = []

    def flush() -> None:
        if not section:
            return
        head = section[0]
        m = re.match(r"^### (.+) — (disclosed|full)$", head)
        if not m:
            raise ValueError(f"unexpected section heading: {head!r}")
        v = DevView(case=case, licensee=m.group(1), view=m.group(2))
        for t in tables("\n".join(section[1:])):
            header = [c.strip() for c in t[0].strip().strip("|").split("|")]
            for row in md_rows(t):
                if header == ["Metric", "Value"]:
                    v.metrics[row[0]] = row[1]
                elif header == ["Endpoint", "Probability"]:
                    v.endpoints[row[0]] = pct_range(row[1])
        if not v.endpoints:
            raise ValueError(f"no endpoint table for {case} {v.licensee} {v.view}")
        views.append(v)

    for ln in path.read_text().splitlines():
        if ln.startswith("## "):
            flush()
            section = []
            case = ln[3:].strip()
        elif ln.startswith("### "):
            flush()
            section = [ln]
        elif section:
            section.append(ln)
    flush()
    return views


@dataclass
class DevRow:
    label: str
    mix: dict[str, tuple[float, float]]
    hidden: list[str]


def dev_rows(views: list[DevView]) -> list[DevRow]:
    """One row per licensee; identical licensees within a case (the P5 shells) collapse."""
    by_key: dict[tuple[str, str], dict[str, DevView]] = {}
    for v in views:
        by_key.setdefault((v.case, v.licensee), {})[v.view] = v
    rows: list[tuple[str, list[str], DevRow]] = []
    for (case, licensee), pair in by_key.items():
        d, f = pair["disclosed"], pair["full"]
        if d.mix() != f.mix():
            raise ValueError(
                f"{case} {licensee}: disclosed and full equity differ; the figure's design "
                "assumes they match (decisions.md 2026-12-03), so revisit it"
            )
        hidden = [c for c in f.controllers() if c not in d.controllers()]
        row = DevRow(label=licensee, mix=f.mix(), hidden=hidden)
        prev = rows[-1] if rows else None
        if prev and prev[0] == case and prev[2].mix == row.mix and prev[2].hidden == hidden:
            prev[1].append(licensee)
            continue
        rows.append((case, [licensee], row))
    out = []
    for case, names, row in rows:
        if len(names) == 1:
            name = names[0]
        elif len(names) == 2:
            name = " / ".join(n.split(",")[0].split()[0] for n in names)
        else:
            name = f"{len(names)} licensees, same result"
        out.append(DevRow(label=f"{case}  {name}", mix=row.mix, hidden=row.hidden))
    return out


def _short(name: str, n: int = 34) -> str:
    return name if len(name) <= n else name[: n - 1].rstrip(" ,.") + "…"


def dev_cases_figure():
    rows = dev_rows(parse_dev_cases())
    fig, ax = plt.subplots(figsize=(6.8, 0.3 * len(rows) + 1.05))
    fig.subplots_adjust(left=0.30, right=0.70, top=1 - 0.6 / fig.get_figheight(),
                        bottom=0.42 / fig.get_figheight())  # fmt: skip
    gap = 0.004  # surface gap between segments, in axis units
    for i, r in enumerate(rows):
        y = len(rows) - 1 - i
        x = 0.0
        segs = [("named", BLUE, INK), ("public", ORANGE, INK), ("unknown", UNKNOWN, INK)]
        for kind, color, _ in segs:
            lo = r.mix[kind][0]
            if lo > 0:
                ax.barh(y, lo - gap, left=x, height=0.62, color=color, linewidth=0)
                if lo >= 0.12:
                    ax.text(x + 0.012, y, f"{lo:.0%}", va="center", ha="left",
                            color="#ffffff" if kind == "named" else INK, fontsize=6.5)  # fmt: skip
                x += lo
        rest = 1.0 - x
        if rest > 0.005:
            ax.add_patch(Rectangle((x, y - 0.31), rest - gap, 0.62, facecolor=RANGE,
                                   edgecolor=MUTED, hatch="////", linewidth=0.5))  # fmt: skip
            if rest >= 0.12:
                ax.text(x + rest / 2, y, f"{rest:.0%}", va="center", ha="center",
                        color=INK, fontsize=6.5,
                        bbox={"facecolor": SURFACE, "edgecolor": "none", "pad": 0.6})  # fmt: skip
        hidden = "; ".join(r.hidden) if r.hidden else "—"
        ax.text(1.03, y, hidden, va="center", ha="left", transform=ax.get_yaxis_transform(),
                color=INK if r.hidden else MUTED, fontsize=6.5)  # fmt: skip
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([_short(r.label) for r in reversed(rows)])
    ax.set_ylim(-0.6, len(rows) - 0.4)
    ax.set_xlim(0, 1)
    ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
    ax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"])
    ax.set_xlabel("Where ultimate ownership ends (probability)", color=MUTED)
    recessive(ax)
    ax.text(1.03, len(rows) - 0.4, "Controller found only in full view", va="bottom",
            ha="left", transform=ax.get_yaxis_transform(), color=MUTED, fontsize=6.5,
            fontweight="bold")  # fmt: skip
    handles = [
        Patch(facecolor=BLUE, label="Named owners"),
        Patch(facecolor=ORANGE, label="Public shareholders"),
        Patch(facecolor=UNKNOWN, label="Unknown owner"),
        Patch(
            facecolor=RANGE,
            edgecolor=MUTED,
            hatch="////",
            linewidth=0.5,
            label="Depends on where a reported range falls",
        ),  # fmt: skip
    ]
    fig.legend(handles=handles, loc="upper left", ncol=3, frameon=False, fontsize=6.5,
               bbox_to_anchor=(0.29, 1.0), handlelength=1.2, columnspacing=1.2)  # fmt: skip
    return fig


# --- RMD coverage -----------------------------------------------------------------------------

RMD_STAGES = (
    "Count",
    "Already in our database",
    "Any recorded owner",
    "Documented owner (equity/nominee)",
    "Documented chain ≥ 2 hops",
)
RMD_LABELS = (
    "All RMD providers",
    "In our database (FCC bulk or GLEIF)",
    "Any recorded owner",
    "Documented owner (equity/nominee)",
    "Documented chain ≥ 2 hops",
)


def _count(cell: str) -> int:
    return int(cell.split("(")[0].strip().replace(",", ""))


def parse_rmd(path: Path = RESULTS / "rmd_coverage.md") -> dict[str, dict[str, int]]:
    for t in tables(path.read_text()):
        header = [c.strip() for c in t[0].strip().strip("|").split("|")]
        if header[0] == "Providers" and all(s in header for s in RMD_STAGES):
            out = {}
            for row in md_rows(t):
                out[row[0]] = {s: _count(row[header.index(s)]) for s in RMD_STAGES}
            if not {"All", "Domestic", "Foreign"} <= out.keys():
                raise ValueError("RMD table lacks All/Domestic/Foreign rows")
            for s in RMD_STAGES:
                if out["Domestic"][s] + out["Foreign"][s] != out["All"][s]:
                    raise ValueError(f"RMD: domestic + foreign != all for {s!r}")
            return out
    raise ValueError(f"no provider coverage table in {path}")


def rmd_coverage_figure():
    data = parse_rmd()
    n = len(RMD_STAGES)
    fig, ax = plt.subplots(figsize=(6.0, 0.32 * n + 0.85))
    fig.subplots_adjust(left=0.33, right=0.84, top=1 - 0.4 / fig.get_figheight(),
                        bottom=0.4 / fig.get_figheight())  # fmt: skip
    total = data["All"]["Count"]
    for i, s in enumerate(RMD_STAGES):
        y = n - 1 - i
        dom, frn, allc = data["Domestic"][s], data["Foreign"][s], data["All"][s]
        ax.barh(y, dom, height=0.62, color=BLUE, linewidth=0)
        if frn:
            ax.barh(y, frn, left=dom + total * 0.003, height=0.62, color=ORANGE, linewidth=0)
        ax.text(allc + total * 0.012, y, f"{allc:,} ({allc / total:.1%})", va="center",
                ha="left", color=INK, fontsize=6.5)  # fmt: skip
    ax.set_yticks(range(n))
    ax.set_yticklabels(list(reversed(RMD_LABELS)))
    ax.set_ylim(-0.6, n - 0.4)
    ax.set_xlim(0, total * 1.02)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:,.0f}")
    ax.set_xlabel("Providers", color=MUTED)
    recessive(ax)
    fig.legend(handles=[Patch(facecolor=BLUE, label="Domestic"),
                        Patch(facecolor=ORANGE, label="Foreign")],
               loc="upper left", ncol=2, frameon=False, fontsize=6.5,
               bbox_to_anchor=(0.33, 1.0), handlelength=1.2)  # fmt: skip
    return fig


# --- Planted structures -----------------------------------------------------------------------

_FOUND = re.compile(r"^(\d+) \(expected (\d+)\)$")


def parse_planted(path: Path = RESULTS / "planted.md"):
    """(columns, rows) where each row is (label, plants, {column: (found, expected)})."""
    for t in tables(path.read_text()):
        header = [c.strip() for c in t[0].strip().strip("|").split("|")]
        if header[:3] == ["Pattern", "Variant", "Plants"]:
            cols = header[3:]
            rows = []
            for row in md_rows(t):
                if row[0] == "**all**":
                    continue
                cells = {}
                for c, cell in zip(cols, row[3:], strict=True):
                    m = _FOUND.match(cell)
                    if m:
                        cells[c] = (int(m.group(1)), int(m.group(2)))
                    elif cell != "—":
                        raise ValueError(f"planted: unexpected cell {cell!r}")
                rows.append((f"{row[0]}: {row[1]}", int(row[2]), cells))
            return cols, rows
    raise ValueError(f"no plants-found table in {path}")


PLANTED_COLS = {
    "documented": "Documented",
    "unverified": "+ unverified\nmatches",
    "named_upstream": "+ named\nupstream",
    "Shares contact details": "Shares contact\ndetails (lead)",
}


def planted_figure():
    cols, rows = parse_planted()
    if set(cols) != set(PLANTED_COLS):
        raise ValueError(f"planted columns changed: {cols}")
    fig, ax = plt.subplots(figsize=(5.2, 0.27 * len(rows) + 1.0))
    fig.subplots_adjust(left=0.36, right=0.98, top=1 - 0.55 / fig.get_figheight(),
                        bottom=0.12 / fig.get_figheight())  # fmt: skip
    for i, (_, plants, cells) in enumerate(rows):
        y = len(rows) - 1 - i
        for j, c in enumerate(cols):
            if c not in cells:
                ax.text(j, y, "n/a", ha="center", va="center", color=MUTED, fontsize=6)
                continue
            found, expected = cells[c]
            frac = found / plants
            color = SEQ[min(int(frac * (len(SEQ) - 1) + 0.5), len(SEQ) - 1)]
            ax.add_patch(Rectangle((j - 0.47, y - 0.44), 0.94, 0.88, facecolor=color,
                                   edgecolor=SURFACE, linewidth=1.5))  # fmt: skip
            mark = "" if found == expected else f" (exp. {expected})"
            ax.text(j, y, f"{found}/{plants}{mark}", ha="center", va="center", fontsize=6.5,
                    color="#ffffff" if frac > 0.6 else INK)  # fmt: skip
    ax.set_xlim(-0.5, len(cols) - 0.5)
    ax.set_ylim(-0.5, len(rows) - 0.5)
    ax.set_yticks(range(len(rows)))
    ax.set_yticklabels([r[0] for r in reversed(rows)])
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels([PLANTED_COLS[c] for c in cols])
    ax.xaxis.tick_top()
    ax.tick_params(axis="x", length=0, colors=INK)
    for s in ax.spines.values():
        s.set_visible(False)
    return fig


# --- Match precision --------------------------------------------------------------------------

_EST = re.compile(rf"^{_PCT} \({_PCT}–{_PCT}; (\d+) labeled\)$")
MATCH_RUNS = {"org_fcc": "Org ↔ org (FCC)", "org_gleif": "Org ↔ GLEIF",
              "person_fcc": "Person ↔ person (FCC)"}  # fmt: skip


# The paper leads with merge variant B (docs/decisions.md, 2026-12-04): its evaluation, when
# present, is the one the match_precision figure shows.
LEAD_MATCH_EVAL = RESULTS / "merged_b" / "match_eval.md"


def lead_match_eval() -> Path:
    return LEAD_MATCH_EVAL if LEAD_MATCH_EVAL.exists() else RESULTS / "match_eval.md"


def parse_match(path: Path | None = None):
    """{run: (precision (p, lo, hi, n), below-threshold share same (p, lo, hi, n))}."""
    path = path or lead_match_eval()
    for t in tables(path.read_text()):
        if t[0].startswith("| Run"):
            out = {}
            for row in md_rows(t):
                ests = []
                for cell in (row[1], row[3]):
                    m = _EST.match(cell)
                    if not m:
                        raise ValueError(f"match_eval: unexpected cell {cell!r}")
                    p, lo, hi = (float(m.group(k)) / 100 for k in (1, 2, 3))
                    ests.append((p, lo, hi, int(m.group(4))))
                out[row[0]] = tuple(ests)
            return out
    raise ValueError(f"no run table in {path}")


def match_precision_figure():
    data = parse_match()
    runs = [r for r in MATCH_RUNS if r in data]
    if set(runs) != set(data):
        raise ValueError(f"match runs changed: {sorted(data)}")
    fig, axes = plt.subplots(1, 2, figsize=(6.0, 0.36 * len(runs) + 1.05), sharey=True)
    h = fig.get_figheight()
    fig.subplots_adjust(left=0.2, right=0.98, wspace=0.12, top=1 - 0.5 / h, bottom=0.42 / h)
    titles = ("Precision: accepted matches (score ≥ 0.9)\nthat are the same entity",
              "Stored candidates below 0.9\nthat are the same entity")  # fmt: skip
    for k, ax in enumerate(axes):
        for i, r in enumerate(runs):
            y = len(runs) - 1 - i
            p, lo, hi, n = data[r][k]
            ax.plot([lo, hi], [y, y], color=BLUE, linewidth=2, solid_capstyle="round")
            ax.plot([p], [y], "o", color=BLUE, markersize=5, markeredgecolor=SURFACE,
                    markeredgewidth=1.2)  # fmt: skip
            ax.text(p, y + 0.22, f"{p:.0%} (n={n})", ha="center", va="bottom", fontsize=6.5,
                    color=INK)  # fmt: skip
        ax.set_xlim(0, 1.02)
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
        ax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"])
        ax.set_title(titles[k], fontsize=6.8, color=INK, loc="left")
        recessive(ax)
    axes[0].set_yticks(range(len(runs)))
    axes[0].set_yticklabels([MATCH_RUNS[r] for r in reversed(runs)])
    axes[0].set_ylim(-0.6, len(runs) - 0.2)
    lead = lead_match_eval() == LEAD_MATCH_EVAL
    fig.supxlabel("Estimate with 95% Wilson interval (hand-labeled sample"
                  + ("; variant B, November labels re-placed by B's scores: indicative)"
                     if lead else ")"), fontsize=6.5,
                  color=MUTED, y=0.02)  # fmt: skip
    return fig


# --- Negative controls ------------------------------------------------------------------------

_OF = re.compile(r"^(\d+) of (\d+)")
CORRECT_LABELS = ("actual owner", "family", "known holder")
WRONG_LABELS = ("stale filing", "data error", "outsider", "unresolved", "unlabeled")
# Color follows the label: blue steps for correct alarms, orange steps for wrong ones.
LABEL_COLORS = {
    "actual owner": "#1a5aa3", "family": BLUE, "known holder": "#8fbbee",
    "stale filing": "#f9a77c", "data error": ORANGE, "outsider": "#c4501a",
    "unresolved": "#8a3510", "unlabeled": "#5c2209",
}  # fmt: skip


def parse_neg_scores(path: Path = RESULTS / "negative_control_scores.md"):
    """({view: FRN outcome counts}, {view: {label: pairs}})."""
    frns: dict[str, dict[str, int]] = {}
    pairs: dict[str, dict[str, int]] = {}
    for t in tables(path.read_text()):
        header = [c.strip() for c in t[0].strip().strip("|").split("|")]
        if header[:2] == ["View", "Parent recovered"]:
            for row in md_rows(t):
                cell = dict(zip(header, row, strict=True))
                rec, total = (int(x) for x in _OF.match(cell["Parent recovered"]).groups())
                false, total2 = (int(x) for x in _OF.match(cell["False-alarm FRNs"]).groups())
                if total != total2:
                    raise ValueError("negative controls: FRN totals disagree")
                alarm = int(cell["FRNs with an alarm"])
                correct = int(cell["Only correct alarms"])
                both = int(cell["…also with a correct alarm"])
                if correct + false != alarm:
                    raise ValueError(f"negative controls: {row[0]} outcomes don't add up")
                frns[row[0]] = {"total": total, "recovered": rec, "no alarm": total - alarm,
                                "correct only": correct, "false and correct": both,
                                "false only": false - both}  # fmt: skip
        elif header[0] == "View" and set(CORRECT_LABELS + WRONG_LABELS) <= set(header):
            for row in md_rows(t):
                pairs[row[0]] = {h: int(v) for h, v in zip(header[1:], row[1:], strict=True)}
    if not frns or set(frns) != set(pairs):
        raise ValueError(f"negative-control rate or pair tables missing in {path}")
    return frns, pairs


def negative_controls_figure():
    frns, pairs = parse_neg_scores()
    views = list(frns)
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(6.8, 0.42 * len(views) + 1.55), sharey=True,
                                 gridspec_kw={"width_ratios": [1.15, 1]})  # fmt: skip
    h = fig.get_figheight()
    fig.subplots_adjust(left=0.15, right=0.98, wspace=0.08, top=1 - 0.42 / h, bottom=0.95 / h)
    ys = {v: len(views) - 1 - i for i, v in enumerate(views)}
    outcome = (("no alarm", "#e5e5e5", None), ("correct only", BLUE, None),
               ("false and correct", ORANGE, "////"), ("false only", ORANGE, None))  # fmt: skip
    for v in views:
        x, total = 0, frns[v]["total"]
        for key, color, hatch in outcome:
            n = frns[v][key]
            if n:
                a1.barh(ys[v], n - total * 0.004, left=x, height=0.6, color=color,
                        hatch=hatch, edgecolor=SURFACE if hatch else None, linewidth=0)  # fmt: skip
                if n >= total * 0.03:
                    a1.text(x + n / 2, ys[v], str(n), ha="center", va="center", fontsize=6.5,
                            color="#ffffff" if color == BLUE else INK,
                            bbox=None if not hatch else
                            {"facecolor": SURFACE, "edgecolor": "none", "pad": 0.5})  # fmt: skip
                x += n
    a1.set_xlim(0, max(f["total"] for f in frns.values()))
    a1.set_xlabel("FRNs", color=MUTED)
    a1.set_title("FRN outcome", fontsize=6.8, loc="left", color=INK)
    labels = [lbl for lbl in CORRECT_LABELS + WRONG_LABELS if any(p[lbl] for p in pairs.values())]
    for v in views:
        x = 0
        for lbl in labels:
            n = pairs[v][lbl]
            if n:
                a2.barh(ys[v], n - 0.15, left=x, height=0.6, color=LABEL_COLORS[lbl],
                        linewidth=0)  # fmt: skip
                if n >= 2:
                    dark = lbl in ("actual owner", "family", "data error", "outsider",
                                   "unresolved", "unlabeled")  # fmt: skip
                    a2.text(x + n / 2, ys[v], str(n), ha="center", va="center", fontsize=6.5,
                            color="#ffffff" if dark else INK)  # fmt: skip
                x += n
    a2.set_xlabel("Alarming (control, owner) pairs", color=MUTED)
    a2.set_title("Why each owner alarmed (reviewed labels)", fontsize=6.8, loc="left",
                 color=INK)  # fmt: skip
    for ax in (a1, a2):
        recessive(ax)
    a1.set_yticks(list(ys.values()))
    a1.set_yticklabels([v.capitalize() for v in ys])
    a1.set_ylim(-0.6, len(views) - 0.4)
    h1 = [Patch(facecolor=c, hatch=hh, edgecolor=SURFACE if hh else c, label=k.capitalize())
          for k, c, hh in outcome]  # fmt: skip
    h2 = [Patch(facecolor=LABEL_COLORS[lbl], label=lbl.capitalize()) for lbl in labels]
    a1.legend(handles=h1, loc="upper center", bbox_to_anchor=(0.5, -0.5 / (h * 0.5)), ncol=2,
              frameon=False, fontsize=6.3, handlelength=1.2)  # fmt: skip
    a2.legend(handles=h2, loc="upper center", bbox_to_anchor=(0.5, -0.5 / (h * 0.5)), ncol=3,
              frameon=False, fontsize=6.3, handlelength=1.2)  # fmt: skip
    return fig


# --- NANP and RMD name links ------------------------------------------------------------------


def lead_rmd_matching() -> Path:
    """Variant B's RMD link report when present (decisions 2026-12-05), else the staging run's."""
    b = RESULTS / "merged_b" / "rmd_matching.md"
    return b if b.exists() else RESULTS / "rmd_matching.md"


def staging_links_figure():
    from teleownermap.paper_tables import staging_link_facts

    f = staging_link_facts((RESULTS / "nanp_coverage.md").read_text(),
                           lead_rmd_matching().read_text())  # fmt: skip
    n, r = f["nanp"], f["rmd"]
    rows = [  # (label, [(share, color, text)], precision or None)
        ("NANP OCN companies,\nexact cleaned name",
         [(n["share"], BLUE, f"{n['share']:.1%}")], n["precision"]),
        ("RMD providers,\nrank-1 score ≥ 0.9",
         [(r["new"]["rank1"][1], BLUE, f"{r['new']['rank1'][1]:.1%} new"),
          (r["all"]["rank1"][1], SEQ[2], f"{r['all']['rank1'][1]:.1%} all")], r["precision"]),
        ("RMD providers,\nexact name, any score",
         [(r["new"]["exact"][1], BLUE, f"{r['new']['exact'][1]:.1%} new")], None),
    ]  # fmt: skip
    fig, axes = plt.subplots(1, 2, figsize=(6.0, 0.42 * len(rows) + 1.05), sharey=True)
    h = fig.get_figheight()
    fig.subplots_adjust(left=0.2, right=0.98, wspace=0.12, top=1 - 0.5 / h, bottom=0.42 / h)
    cov, prec = axes
    for i, (_, bars, p) in enumerate(rows):
        y = len(rows) - 1 - i
        k = len(bars)
        for j, (share, color, text) in enumerate(bars):
            yy = y + (0.13 - 0.26 * j if k > 1 else 0)
            cov.barh(yy, share, height=0.5 / k, color=color)
            cov.text(share + 0.015, yy, text, va="center", fontsize=6.3, color=INK)
        if p is None:
            prec.text(0.02, y, "not measured", va="center", fontsize=6.5, color=MUTED)
            continue
        prec.plot([p["lo"], p["hi"]], [y, y], color=BLUE, linewidth=2, solid_capstyle="round")
        prec.plot([p["p"]], [y], "o", color=BLUE, markersize=5, markeredgecolor=SURFACE,
                  markeredgewidth=1.2)  # fmt: skip
        edge = p["p"] > 0.9  # keep the label inside the axes
        prec.text(p["p"] + (0.01 if edge else 0), y + 0.22, f"{p['k']}/{p['n']} = {p['p']:.0%}",
                  ha="right" if edge else "center", va="bottom", fontsize=6.5,
                  color=INK)  # fmt: skip
    for ax, title in ((cov, "Share linked (unverified)"),
                      (prec, "Precision: linked pairs that are\nthe same company")):  # fmt: skip
        ax.set_xlim(0, 1.02)
        ax.set_xticks([0, 0.25, 0.5, 0.75, 1])
        ax.set_xticklabels(["0%", "25%", "50%", "75%", "100%"])
        ax.set_title(title, fontsize=6.8, color=INK, loc="left")
        recessive(ax)
    cov.set_yticks(range(len(rows)))
    cov.set_yticklabels([lbl for lbl, *_ in reversed(rows)])
    cov.set_ylim(-0.6, len(rows) - 0.2)
    fig.supxlabel("\"new\" = RMD providers whose FRN was not in the database before; "
                  "precision with 95% Wilson interval (30 hand labels each)", fontsize=6.3,
                  color=MUTED, y=0.02)  # fmt: skip
    return fig


# --- NANP/RMD merge variants ------------------------------------------------------------------

MERGE_RUNS = {"org_fcc": "FCC company ↔\nFCC company", "org_gleif": "FCC company ↔\nGLEIF"}
MERGE_VERSIONS = {"current": ("Current", UNKNOWN), "A": ("A: links loaded", SEQ[2]),
                  "B": ("B: retrained", BLUE)}  # fmt: skip


def merge_figure():
    from teleownermap.merged_compare import merge_facts

    f = merge_facts(RESULTS)
    if f is None:
        raise ValueError("merge figure needs results/merged_current, merged_a and merged_b")
    vs = f["versions"]
    runs = list(MERGE_RUNS)
    fig, (bars, prec) = plt.subplots(1, 2, figsize=(6.0, 2.2), sharey=True)
    fig.subplots_adjust(left=0.17, right=0.98, wspace=0.12, top=0.8, bottom=0.27)
    h = 0.26
    top = max(int(vs[v]["runs"][r]["links"].replace(",", "")) for v in vs for r in runs)
    for i, run in enumerate(runs):
        y0 = len(runs) - 1 - i
        for j, (v, (label, color)) in enumerate(MERGE_VERSIONS.items()):
            y = y0 + h * (1 - j)
            n = int(vs[v]["runs"][run]["links"].replace(",", ""))
            bars.barh(y, n, height=h * 0.9, color=color, label=label if i == 0 else None)
            bars.text(n + top * 0.015, y, f"{n:,}", va="center", fontsize=6, color=INK)
            r = vs[v]["runs"][run]
            prec.plot([r["lo"], r["hi"]], [y, y], color=color, linewidth=1.6,
                      solid_capstyle="round")  # fmt: skip
            prec.plot([r["p"]], [y], "o", color=color, markersize=4, markeredgecolor=SURFACE,
                      markeredgewidth=1)  # fmt: skip
    bars.set_xlim(0, top * 1.22)
    bars.set_title("Links at score ≥ 0.9", fontsize=6.8, color=INK, loc="left")
    prec.set_xlim(0.5, 1.02)
    prec.set_xticks([0.5, 0.75, 1])
    prec.set_xticklabels(["50%", "75%", "100%"])
    prec.set_title("Precision (95% Wilson interval;\nB re-places the November labels)",
                   fontsize=6.8, color=INK, loc="left")  # fmt: skip
    for ax in (bars, prec):
        recessive(ax)
    bars.set_yticks(range(len(runs)))
    bars.set_yticklabels([MERGE_RUNS[r] for r in reversed(runs)])
    bars.set_ylim(-0.55, len(runs) - 0.45)
    fig.legend(loc="lower center", ncol=3, frameon=False, fontsize=6.3, handlelength=1.2)
    return fig


FIGURES = {
    "dev_cases": dev_cases_figure,
    "negative_controls": negative_controls_figure,
    "rmd_coverage": rmd_coverage_figure,
    "planted": planted_figure,
    "match_precision": match_precision_figure,
    "staging_links": staging_links_figure,
    "merge": merge_figure,
}


def main() -> None:
    import argparse

    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, make in FIGURES.items():
        save(make(), name)


if __name__ == "__main__":
    main()
