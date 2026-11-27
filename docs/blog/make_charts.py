# ruff: noqa: D103, E501  (one-off chart script: long chart titles, one chart per function)
"""Charts for the DEV write-up in docs/blog/ (run: python docs/blog/make_charts.py).

Reads only local files under data/ (git-ignored; written by the bench and real-data
commands in docs/blog/BLOG.md, "Try it yourself"):
  - data/exports/batch/<scenario>_s<seed>/  simulated races with Ground Truth (10 Hz)
  - data/sc_out/simply_clipping/            Simply Clipping estimates on those races
  - data/sc_real/jpn2026_nor/               Simply Clipping on the real 2026 Japanese GP (OpenF1)
  - data/tracks/suzuka.parquet              track model
Writes PNGs to docs/blog/img/.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402
from matplotlib.collections import LineCollection  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "docs" / "blog" / "img"
OUT.mkdir(parents=True, exist_ok=True)
BATCH = ROOT / "data" / "exports" / "batch"
SC = ROOT / "data" / "sc_out" / "simply_clipping"
REAL = ROOT / "data" / "sc_real" / "jpn2026_nor"

# ---- style: dark pit-wall surface, recessive grid, text in text inks -------------
BG, PANEL = "#111118", "#16161f"
INK, INK2, GRID = "#efefef", "#9c9c9c", "#2a2a36"
SC_C, BUILTIN_C, TRUTH_C = "#338ced", "#8a8a96", "#efefef"
CLIP_C = "#e76624"
plt.rcParams.update(
    {
        "figure.facecolor": BG,
        "axes.facecolor": PANEL,
        "axes.edgecolor": GRID,
        "axes.labelcolor": INK2,
        "axes.titlecolor": INK,
        "axes.grid": True,
        "grid.color": GRID,
        "grid.linewidth": 0.8,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "text.color": INK,
        "font.size": 11,
        "axes.titlesize": 13,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "legend.frameon": False,
        "legend.labelcolor": INK,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "savefig.facecolor": BG,
        "savefig.dpi": 160,
    }
)

grid = yaml.safe_load((ROOT / "config" / "grid" / "real_2026.yaml").read_text())
TEAM_C: dict[str, str] = {}
SECOND: set[str] = set()
for team in grid["teams"]:
    for i, d in enumerate(team["drivers"]):
        TEAM_C[d["driver_id"]] = team["color_hex"]
        if i == 1:
            SECOND.add(d["driver_id"])


def title(fig: plt.Figure, main: str, sub: str) -> None:
    fig.text(0.012, 0.975, main, fontsize=16, fontweight="bold", color=INK, va="top")
    fig.text(0.012, 0.925, sub, fontsize=10.5, color=INK2, va="top")


def source(fig: plt.Figure, text: str) -> None:
    fig.text(0.012, 0.012, text, fontsize=8.5, color=INK2, va="bottom")


def save(fig: plt.Figure, name: str) -> None:
    fig.savefig(OUT / name)
    plt.close(fig)
    print("wrote", OUT / name)


track = pd.read_parquet(ROOT / "data" / "tracks" / "suzuka.parquet")
LAP_M = float(track.s_m.max()) + 1.0


# ---- 1. anatomy of a clip: one simulated lap, Ground Truth ----------------------
def chart_clip_anatomy() -> None:
    g = pd.read_parquet(BATCH / "normal_s6" / "truth" / "ground_truth.parquet")
    car, lap = "LAW", 52
    d = g[(g.driver == car) & (g.lap == lap) & (~g.in_pit)].sort_values("lap_distance_m")
    x = d.lap_distance_m.to_numpy() / 1000
    clip = (d.state_true == "CLIP").to_numpy()
    fig, axes = plt.subplots(3, 1, figsize=(12, 7.4), sharex=True, gridspec_kw={"hspace": 0.12})
    fig.subplots_adjust(left=0.085, right=0.985, top=0.86, bottom=0.1)
    series = [
        (d.speed_kmh, "Speed (km/h)", INK),
        (d.p_k_deploy_kw - d.p_harvest_kw, "MGU-K power (kW)\n+ deploy / − harvest", SC_C),
        (d.battery_mj, "Battery (MJ)", TEAM_C[car]),
    ]
    for ax, (y, lab, c) in zip(axes, series, strict=True):
        ax.plot(x, y, color=c, lw=1.8)
        ax.set_ylabel(lab)
        # shade CLIP stretches
        idx = np.flatnonzero(np.diff(np.r_[0, clip.astype(int), 0]))
        for a, b in zip(idx[::2], idx[1::2], strict=True):
            ax.axvspan(x[a], x[min(b, len(x) - 1)], color=CLIP_C, alpha=0.22, lw=0)
    axes[1].axhline(0, color=INK2, lw=0.8)
    axes[2].set_xlabel("Lap distance (km)")
    axes[0].text(
        0.995,
        0.06,
        "orange = CLIP: full throttle, but the electric motor gives nothing",
        transform=axes[0].transAxes,
        ha="right",
        color=CLIP_C,
        fontsize=10,
    )
    title(
        fig,
        "Anatomy of a clip: the last lap of a race, with the hidden values switched on",
        f"Simulated 2026 race (seed 6), {car} lap {lap}, battery run down for the finish. Speed is public; MGU-K power and battery are hidden from rivals.",
    )
    source(fig, "Source: pitwall_sim Ground Truth export, 10 Hz (data/exports/batch/normal_s6)")
    save(fig, "01_clip_anatomy.png")


# ---- 2. where on the lap cars clip: track heat map --------------------------------
def chart_clip_map() -> None:
    g = pd.read_parquet(
        BATCH / "normal_s6" / "truth" / "ground_truth.parquet",
        columns=["lap_distance_m", "state_true", "in_pit", "lap"],
    )
    g = g[(~g.in_pit) & (g.lap >= 1)]
    s = np.clip(g.lap_distance_m.to_numpy().astype(int), 0, len(track) - 1)
    clip = (g.state_true == "CLIP").to_numpy()
    tot = np.bincount(s, minlength=len(track)).astype(float)
    hit = np.bincount(s, weights=clip, minlength=len(track))
    k = 25  # smooth over 25 m
    ker = np.ones(k) / k
    share = np.convolve(hit, ker, "same") / np.maximum(np.convolve(tot, ker, "same"), 1)
    xy = track[["x_m", "y_m"]].to_numpy()
    segs = np.stack([xy[:-1], xy[1:]], axis=1)
    fig, ax = plt.subplots(figsize=(10, 7.6))
    fig.subplots_adjust(left=0.02, right=0.9, top=0.86, bottom=0.05)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.plot(xy[:, 0], xy[:, 1], color="#2f2f3c", lw=11, solid_capstyle="round")
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list(
        "clip", ["#3a3a48", "#f0a070", "#e76624", "#b8410e"]
    )
    lc = LineCollection(
        segs, cmap=cmap, norm=plt.Normalize(0, max(0.35, share.max())), lw=6.5, capstyle="round"
    )
    lc.set_array(share[:-1] * 1.0)
    ax.add_collection(lc)
    cb = fig.colorbar(
        lc, ax=ax, fraction=0.03, pad=0.01, format=matplotlib.ticker.PercentFormatter(1.0, 0)
    )
    cb.set_label("share of all car-passes in CLIP", color=INK2)
    cb.outline.set_edgecolor(GRID)
    top = np.argsort(share)[::-1]
    done: list[int] = []
    for i in top:
        if len(done) == 3:
            break
        if all(abs(i - j) > 500 for j in done):
            done.append(int(i))
            ax.annotate(
                f"{share[i]:.0%} at {i} m",
                xy[i],
                xytext=(-110 if xy[i, 0] > xy[:, 0].mean() else 18, 14),
                textcoords="offset points",
                color=INK,
                fontsize=10.5,
                arrowprops={"arrowstyle": "-", "color": INK2},
            )
    ax.scatter(*xy[0], s=70, color=INK, zorder=5, marker="s")
    ax.annotate(
        "start / finish",
        xy[0],
        xytext=(-12, -20),
        textcoords="offset points",
        color=INK2,
        fontsize=10,
        ha="right",
    )
    title(
        fig,
        "Where Suzuka makes cars clip",
        "Share of passes over each metre at full throttle with the MGU-K giving nothing. 22 cars x 53 laps, simulated race, seed 6.",
    )
    source(fig, "Source: pitwall_sim Ground Truth (state_true == CLIP), smoothed over 25 m")
    save(fig, "02_track_clip_map.png")


# ---- 3. hidden battery: truth vs built-in vs Simply Clipping ---------------------
def chart_radar_vs_truth() -> None:
    g = pd.read_parquet(
        BATCH / "normal_s6" / "truth" / "ground_truth.parquet",
        columns=["driver", "time_s", "lap", "battery_mj"],
    )
    sc = pd.read_parquet(SC / "normal_s6" / "estimates.parquet")
    bi = pd.read_parquet(BATCH / "normal_s6" / "baseline" / "builtin_estimates.parquet")
    car = "LEC"
    t = g[(g.driver == car) & g.lap.between(20, 23)]
    t0, t1 = t.time_s.min(), t.time_s.max()
    s = sc[(sc.driver == car) & sc.time_s.between(t0, t1)]
    b = bi[(bi.driver == car) & bi.time_s.between(t0, t1)]
    fig, (ax, ax2) = plt.subplots(
        2, 1, figsize=(12, 6.8), sharex=True, gridspec_kw={"height_ratios": [3, 1], "hspace": 0.1}
    )
    fig.subplots_adjust(left=0.07, right=0.8, top=0.86, bottom=0.11)
    m = (t.time_s - t0) / 60
    ax.plot(m, t.battery_mj, color=TRUTH_C, lw=2.2, label="Truth (hidden)")
    ax.plot(
        (b.time_s - t0) / 60, b.energy_mj, color=BUILTIN_C, lw=1.6, ls="--", label="Built-in radar"
    )
    ax.plot((s.time_s - t0) / 60, s.energy_mj, color=SC_C, lw=2.0, label="Simply Clipping")
    clips = s[s.state == "CLIP"]
    ax.scatter(
        (clips.time_s - t0) / 60,
        clips.energy_mj,
        s=22,
        color=CLIP_C,
        zorder=5,
        label="CLIP seen in\npublic speed",
    )
    ax.set_ylabel("Battery (MJ)")
    ax.set_ylim(-0.2, 4.3)
    ax.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0), fontsize=10)
    laps = t.groupby("lap").time_s.min()
    for lapn, ts in laps.items():
        for a in (ax, ax2):
            a.axvline((ts - t0) / 60, color=GRID, lw=1.2)
        ax.text((ts - t0) / 60 + 0.02, 4.15, f"L{lapn}", color=INK2, fontsize=9)
    ax2.plot((s.time_s - t0) / 60, s.confidence, color=SC_C, lw=1.6)
    ax2.set_ylim(0, 1)
    ax2.set_ylabel("SC confidence")
    ax2.set_xlabel("Minutes")
    mae_sc = np.mean(np.abs(np.interp(s.time_s, t.time_s, t.battery_mj) - s.energy_mj))
    mae_bi = np.mean(np.abs(np.interp(b.time_s, t.time_s, t.battery_mj) - b.energy_mj))
    ax.text(
        1.01,
        0.25,
        f"Error over these laps\nSimply Clipping {mae_sc:.2f} MJ\nBuilt-in {mae_bi:.2f} MJ",
        transform=ax.transAxes,
        color=INK,
        fontsize=10,
        va="top",
    )
    title(
        fig,
        f"Guessing a battery you cannot see: {car}, laps 20-23",
        "White is the true battery (never shown during the race). Blue is Simply Clipping, reading only the public 4 Hz speed feed.",
    )
    source(
        fig,
        "Source: simulated race seed 6 (test set, never used for tuning). Battery holds about 4 MJ.",
    )
    save(fig, "03_radar_vs_truth.png")


# ---- 4. benchmark: 30 unseen races, built-in vs Simply Clipping -----------------
def chart_bench() -> None:
    rep = json.loads((SC / "BENCH_REPORT.json").read_text())["test"]
    scen = ["normal", "battles", "closing_speed", "repass", "cda_trap", "taper"]
    labels = [
        "Normal race",
        "Close battles",
        "Closing speed",
        "Re-pass",
        "Drag trap",
        "MGU-K taper",
    ]
    metrics = [
        ("energy MAE MJ", "Battery error (MAE, MJ)", "lower is better", False),
        ("within 0.5 MJ", "Estimates within 0.5 MJ", "higher is better", True),
        ("CLIP precision", "'He is clipping' calls that were right", "higher is better", True),
        ("confidence ECE", "Confidence error (ECE)", "lower is better (0 = honest)", True),
    ]
    fig, axes = plt.subplots(1, 4, figsize=(15, 5.6), sharey=True)
    fig.subplots_adjust(left=0.1, right=0.99, top=0.72, bottom=0.12, wspace=0.12)
    y = np.arange(len(scen))[::-1]
    for ax, (key, lab, hint, pct) in zip(axes, metrics, strict=True):
        bi = np.array([rep[s]["built-in"][key]["mean"] for s in scen])
        sc = np.array([rep[s]["simply_clipping"][key]["mean"] for s in scen])
        k = 100 if pct else 1
        for yi, a, b in zip(y, bi * k, sc * k, strict=True):
            ax.plot([a, b], [yi, yi], color=GRID, lw=3, zorder=1)
        ax.scatter(
            bi * k,
            y,
            s=80,
            color=BUILTIN_C,
            zorder=3,
            label="Built-in radar",
            edgecolor=PANEL,
            lw=2,
        )
        ax.scatter(
            sc * k, y, s=80, color=SC_C, zorder=3, label="Simply Clipping", edgecolor=PANEL, lw=2
        )
        for yi, b in zip(y, sc * k, strict=True):
            ax.text(
                b, yi + 0.22, f"{b:.0f}%" if pct else f"{b:.2f}", color=INK, fontsize=9, ha="center"
            )
        ax.set_title(lab, fontsize=11.5, pad=22)
        ax.text(0, 1.025, hint, transform=ax.transAxes, color=INK2, fontsize=9)
        ax.set_xlim(left=0)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(y, labels)
    axes[0].legend(loc="lower left", bbox_to_anchor=(0, 1.2), ncol=2, fontsize=10)
    title(fig, "30 races it had never seen", "")
    fig.text(
        0.012,
        0.925,
        "Test seeds 6-10 x 6 scenarios. Tuning used seeds 1-5 only; the test set was run once.",
        fontsize=10.5,
        color=INK2,
        va="top",
    )
    source(
        fig,
        "Source: python -m pitwall_sim.bench --sc-module simply_clipping --scenario all --seeds 6-10 (BENCH_REPORT.json)",
    )
    save(fig, "04_bench_dumbbells.png")


# ---- 5. reliability diagram: is the confidence honest? --------------------------
def chart_reliability() -> None:
    rows = {"Simply Clipping": [], "Built-in radar": []}
    for seed in range(6, 11):
        run = BATCH / f"normal_s{seed}"
        g = pd.read_parquet(
            run / "truth" / "ground_truth.parquet", columns=["driver", "time_s", "battery_mj"]
        )
        g = g.sort_values("time_s")
        for name, path in [
            ("Simply Clipping", SC / f"normal_s{seed}" / "estimates.parquet"),
            ("Built-in radar", run / "baseline" / "builtin_estimates.parquet"),
        ]:
            e = pd.read_parquet(
                path, columns=["driver", "time_s", "energy_mj", "confidence"]
            ).sort_values("time_s")
            m = pd.merge_asof(
                e, g, on="time_s", by="driver", direction="nearest", tolerance=0.2
            ).dropna()
            m["right"] = (m.energy_mj - m.battery_mj).abs() <= 0.5
            rows[name].append(m[["confidence", "right"]])
    fig, ax = plt.subplots(figsize=(8.4, 7.4))
    fig.subplots_adjust(left=0.11, right=0.97, top=0.84, bottom=0.11)
    ax.plot([0, 1], [0, 1], color=INK2, lw=1, ls=":", label="Perfectly honest")
    bins = np.linspace(0, 1, 11)
    for name, c in [("Built-in radar", BUILTIN_C), ("Simply Clipping", SC_C)]:
        d = pd.concat(rows[name])
        d["bin"] = np.clip(np.digitize(d.confidence, bins) - 1, 0, 9)
        agg = d.groupby("bin").agg(
            conf=("confidence", "mean"), hit=("right", "mean"), n=("right", "size")
        )
        agg = agg[agg.n >= 200]
        ece = float(np.sum(agg.n * (agg.conf - agg.hit).abs()) / agg.n.sum())
        ax.plot(
            agg.conf,
            agg.hit,
            color=c,
            lw=2,
            marker="o",
            ms=8,
            mec=PANEL,
            mew=2,
            label=f"{name} (ECE {ece:.0%})",
        )
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.xaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0))
    ax.set_xlabel("Confidence the radar stated")
    ax.set_ylabel("How often it was right (within 0.5 MJ)")
    ax.legend(loc="upper left", fontsize=10)
    title(
        fig,
        "When it says 70 %, is it right 70 % of the time?",
        "Reliability diagram, every estimate in 5 unseen normal races (seeds 6-10).",
    )
    source(
        fig,
        "Source: estimates joined to 10 Hz Ground Truth by driver and time; bins with < 200 points dropped",
    )
    save(fig, "05_reliability.png")


# ---- 6. real 2026 Japanese GP: race history chart --------------------------------
def chart_real_race_history() -> None:
    laps = pd.read_parquet(REAL / "feed" / "laps.parquet").dropna(subset=["LapStartTime"])
    laps["t"] = laps.LapStartTime.dt.total_seconds()
    last = laps.groupby("Driver").agg(n=("LapNumber", "max"), t=("t", "max"))
    order = last.sort_values(["n", "t"], ascending=[False, True]).index[:10].tolist()
    leader_t = laps.groupby("LapNumber").t.min()
    fig, ax = plt.subplots(figsize=(12.5, 7))
    fig.subplots_adjust(left=0.08, right=0.9, top=0.86, bottom=0.1)
    ends = []
    for d in order:
        x = laps[laps.Driver == d].sort_values("LapNumber")
        x = x[x.LapNumber >= 2]
        gap = x.t.to_numpy() - leader_t.loc[x.LapNumber].to_numpy()
        ax.plot(
            x.LapNumber, gap, color=TEAM_C.get(d, INK2), lw=2.0, ls="--" if d in SECOND else "-"
        )
        ends.append((float(gap[-1]), d))
    ends.sort()
    lastx = laps.LapNumber.max()
    ypos = [e[0] for e in ends]
    for i in range(1, len(ypos)):
        ypos[i] = max(ypos[i], ypos[i - 1] + 1.6)
    for (_, d), yy in zip(ends, ypos, strict=True):
        ax.text(lastx + 0.6, yy, d, color=INK, fontsize=10, va="center")
    ax.invert_yaxis()
    ax.axvspan(22, 28, color=GRID, alpha=0.5, lw=0)
    ax.text(
        25,
        0.03,
        "lap-22 crash:\nfield bunches up",
        transform=ax.get_xaxis_transform(),
        color=INK2,
        ha="center",
        fontsize=9.5,
    )
    for lap, lab in [(47, "NOR passes HAM"), (50, "...and again")]:
        ax.axvline(lap, color=SC_C, lw=1, ls=":")
        ax.text(
            lap - 0.3,
            0.03,
            lab,
            transform=ax.get_xaxis_transform(),
            color=SC_C,
            rotation=90,
            fontsize=9.5,
            ha="right",
            va="bottom",
        )
    ax.set_xlabel("Lap")
    ax.set_ylabel("Gap to the leader (s)")
    ax.set_xlim(2, lastx + 3)
    title(
        fig,
        "The real 2026 Japanese Grand Prix: gap to the leader, lap by lap",
        "Top 10 by laps and time, measured at each lap start. Solid = first driver of a team, dashed = second.",
    )
    source(
        fig,
        "Source: OpenF1 session 11253 (Suzuka, 29 March 2026), lap start times; team colours FastF1 2026",
    )
    save(fig, "06_real_race_history.png")


# ---- 7. real 2026 Japanese GP: Norris passes Hamilton, the RE-PASS RISK ----------
def chart_real_repass() -> None:
    cars = pd.read_parquet(REAL / "feed" / "cars.parquet")
    est = pd.read_parquet(REAL / "estimates.parquet")
    alerts = pd.read_parquet(REAL / "alerts.parquet")
    t_pass, t_alert, t_repass = (
        4732.7,
        4732.5,
        4747.6,
    )  # docs/results/SC_RESULTS.md, OpenF1 overtakes
    w0, w1 = t_pass - 45, t_repass + 25
    fig, (ax, ax2) = plt.subplots(
        2,
        1,
        figsize=(12.5, 7.4),
        sharex=True,
        gridspec_kw={"height_ratios": [1.5, 1], "hspace": 0.1},
    )
    fig.subplots_adjust(left=0.08, right=0.98, top=0.85, bottom=0.11)
    for d, c in [("NOR", TEAM_C["NOR"]), ("HAM", TEAM_C["HAM"])]:
        x = cars[(cars.driver == d) & cars.time.between(w0, w1)]
        ax.plot(x.time - t_pass, x.speed, color=c, lw=2, label=d)
        e = est[(est.driver == d) & est.time_s.between(w0, w1)]
        ax2.plot(e.time_s - t_pass, e.energy_mj, color=c, lw=2, label=f"{d} estimated battery")
        cl = e[e.state == "CLIP"]
        ax2.scatter(
            cl.time_s - t_pass, cl.energy_mj, facecolor=PANEL, edgecolor=INK, s=34, lw=1.5, zorder=5
        )
    for a in (ax, ax2):
        a.axvline(0, color=INK2, lw=1.2)
        a.axvline(t_repass - t_pass, color=INK2, lw=1.2)
    ax.text(0.4, ax.get_ylim()[1] * 0.97, "NOR passes HAM", color=INK, fontsize=10, va="top")
    ax.text(
        t_repass - t_pass + 0.4,
        ax.get_ylim()[1] * 0.97,
        "HAM re-passes",
        color=INK,
        fontsize=10,
        va="top",
    )
    a = alerts[
        (alerts.type == "REPASS_RISK") & (alerts.time_s.between(w0, w1)) & (alerts.car_b == "HAM")
    ]
    for _, r in a.iterrows():
        ax2.annotate(
            f'RE-PASS RISK\n"{r.radio}"',
            (r.time_s - t_pass, 0.39),
            xytext=(-200, 42),
            textcoords="offset points",
            color=SC_C,
            fontsize=10,
            arrowprops={"arrowstyle": "->", "color": SC_C},
        )
    ax2.annotate(
        "",
        xy=(t_repass - t_pass, 3.6),
        xytext=(t_alert - t_pass, 3.6),
        arrowprops={"arrowstyle": "<->", "color": INK},
    )
    ax2.text(
        (t_repass + t_alert) / 2 - t_pass,
        3.7,
        "15 s warning",
        color=INK,
        ha="center",
        fontsize=10.5,
        fontweight="bold",
    )
    ax.set_ylabel("Speed (km/h), public feed")
    ax.legend(loc="lower left", fontsize=10, ncol=2)
    ax2.set_ylabel("Battery (MJ), estimated")
    ax2.set_ylim(-0.1, 4.2)
    ax2.set_xlabel("Seconds from the pass (lap 47)")
    ax2.legend(loc="center left", fontsize=9.5)
    title(
        fig,
        "Real race, real call: Norris passes Hamilton, and the pit wall says he will lose it",
        "2026 Japanese GP, lap 47. Simply Clipping on the public OpenF1 feed only. White rings: moments it saw a clip.",
    )
    source(
        fig,
        "Source: OpenF1 session 11253 car_data (~3.7 Hz); python -m simply_clipping.real_data --session 11253 --our NOR",
    )
    save(fig, "07_real_repass_lap47.png")


def chart_cover() -> None:
    """DEV cover, 1000 x 420: the real lap-47 speed traces behind the title."""
    cars = pd.read_parquet(REAL / "feed" / "cars.parquet")
    t_pass, t_repass = 4732.7, 4747.6
    fig = plt.figure(figsize=(10, 4.2), dpi=100)
    ax = fig.add_axes((0, 0, 1, 0.62))
    ax.set_facecolor(BG)
    ax.axis("off")
    for d, dy in (("HAM", -14), ("NOR", 14)):
        x = cars[(cars.driver == d) & cars.time.between(t_pass - 32, t_repass + 12)]
        ax.plot(x.time - t_pass, x.speed, color=TEAM_C[d], lw=3, alpha=0.95)
        ax.text(
            x.time.iloc[-1] - t_pass + 0.6,
            x.speed.iloc[-1] + dy,
            d,
            color=TEAM_C[d],
            fontsize=13,
            fontweight="bold",
            va="center",
        )
    ax.axvspan(0, t_repass - t_pass, color=SC_C, alpha=0.12, lw=0)
    ax.text(
        (t_repass - t_pass) / 2,
        345,
        "15 s warning",
        color=SC_C,
        ha="center",
        fontsize=12,
        fontweight="bold",
    )
    ax.set_xlim(-33, t_repass - t_pass + 16)
    ax.set_ylim(60, 365)
    fig.text(
        0.04, 0.88, "Half an F1 car is now a battery", fontsize=27, fontweight="bold", color=INK
    )
    fig.text(
        0.04, 0.72, "nobody else can see. We read it from the speed trace.", fontsize=18, color=INK2
    )
    fig.text(0.96, 0.05, "2026 Japanese GP, lap 47 · OpenF1", fontsize=9, color=INK2, ha="right")
    fig.savefig(OUT / "00_cover.png", dpi=100)
    plt.close(fig)
    print("wrote", OUT / "00_cover.png")


if __name__ == "__main__":
    for fn in [
        chart_cover,
        chart_clip_anatomy,
        chart_clip_map,
        chart_radar_vs_truth,
        chart_bench,
        chart_reliability,
        chart_real_race_history,
        chart_real_repass,
    ]:
        try:
            fn()
        except Exception as exc:  # keep going; report which chart failed
            print("FAILED", fn.__name__, repr(exc))
