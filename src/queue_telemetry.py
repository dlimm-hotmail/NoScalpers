"""Pre-opening occupancy (people plus reserved spots), sampled every ten minutes."""
STATES = ("Scalper_Sentry", "Parasite_Shadow", "Parasite_Corporeal",
          "Hardcore", "Enthusiast", "Budget")


def queue_buildup(agents, physical_only=False):
    rows = []
    for slot in range(6, 55):
        hour = slot / 6.0
        row = {"hour": hour, "time": f"{slot // 6:02d}:{slot % 6 * 10:02d}",
               **dict.fromkeys(STATES, 0)}
        for agent in agents:
            if getattr(agent, "is_tumor", False):
                if (agent.physical_arrival if physical_only else agent.sentry_arrival) <= hour:
                    state = ("Parasite_Corporeal" if agent.physical_arrival <= hour
                             else "Parasite_Shadow")
                    row[state] += 1
            elif agent.arrival_time <= hour:
                state = ("Scalper_Sentry" if agent.agent_type == "scalper"
                         else agent.consumer_type.title())
                row[state] += 1
        row["total_positions"] = sum(row[state] for state in STATES)
        row["physical_people"] = row["total_positions"] - row["Parasite_Shadow"]
        rows.append(row)
    return rows


def export_queue_artifacts(series, directory=".", title="Pre-opening queue, baseline seed 0"):
    import csv
    import json
    from pathlib import Path
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stem = directory / "queue_buildup_1am_9am"
    with stem.with_suffix(".csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(series[0]))
        writer.writeheader()
        writer.writerows(series)
    stem.with_suffix(".json").write_text(json.dumps(series, indent=2), encoding="utf-8")
    fig, ax = plt.subplots(figsize=(11, 6), layout="constrained")
    x = [row["hour"] for row in series]
    bottom = np.zeros(len(series))
    colors = ["#b95732", "#d1d1d1", "#30343b", "#7856a6", "#3e91aa", "#dfbd59"]
    for state, color in zip(STATES, colors):
        top = bottom + np.array([row[state] for row in series])
        if state == "Parasite_Shadow":
            ax.bar(x, top - bottom, bottom=bottom, width=1 / 6, align="edge",
                   color=color, hatch="////", edgecolor="#777777", linewidth=0,
                   label=state.replace("_", " "))
        else:
            ax.fill_between(x, bottom, top, step="post", color=color,
                            label=state.replace("_", " "),
                            edgecolor="#777777", linewidth=0.4)
        bottom = top
    ax.axvspan(8.5, 9, color="#30343b", alpha=0.07)
    ax.axvline(8.5, color="#555555", linestyle="--", linewidth=1)
    ax.set(xlim=(1, 9), ylim=(0, max(bottom) * 1.05), title=title,
           xlabel="Time of day", ylabel="Cumulative occupied / reserved queue positions")
    ax.set_xticks(list(range(1, 10)), [f"{h}:00 AM" for h in range(1, 10)])
    ax.legend(loc="upper left", ncol=2, frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(directory / "queue_composition_1am_9am.png", dpi=180)
    plt.close(fig)
