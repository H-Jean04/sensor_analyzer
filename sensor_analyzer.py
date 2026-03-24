"""
IoT Sensor Data Analyzer
========================
Auteur : Jean Dona HOUEDOUGBE
Description : Analyse des données de capteurs embarqués (température, humidité,
              pression, luminosité) depuis fichiers CSV/JSON ou port série simulé.
              Génère un rapport visuel complet avec détection d'anomalies.

Usage :
    python sensor_analyzer.py --input data/sensor_log.csv --output rapport/
    python sensor_analyzer.py --generate-demo    (génère des données de test)
"""

import argparse
import os
import json
import csv
import random
import math
from datetime import datetime, timedelta


# ── Génération de données de démonstration ────────────────────────────────────

def generate_demo_data(n_points: int = 500, output_path: str = "data/sensor_log.csv") -> str:
    """
    Génère un fichier CSV simulant une station météo embarquée sur 500 cycles.
    Introduit volontairement des anomalies pour démonstration.
    """
    os.makedirs(os.path.dirname(output_path), exist_ok=True)

    base_time = datetime(2026, 3, 1, 8, 0, 0)
    rows = []

    for i in range(n_points):
        t = base_time + timedelta(minutes=i * 5)

        # Variations réalistes avec bruit
        hour_factor = math.sin((t.hour - 6) * math.pi / 12)
        temp = round(18 + 8 * hour_factor + random.gauss(0, 0.5), 2)
        hum  = round(65 - 15 * hour_factor + random.gauss(0, 1.0), 2)
        pres = round(1013 + random.gauss(0, 2), 2)
        lux  = max(0, round(500 * max(0, hour_factor) + random.gauss(0, 20), 2))

        # Injection d'anomalies (~3%)
        if random.random() < 0.03:
            anomaly_type = random.choice(["spike_temp", "dropout", "sensor_fault"])
            if anomaly_type == "spike_temp":
                temp = round(temp + random.uniform(15, 25), 2)
            elif anomaly_type == "dropout":
                temp, hum, pres, lux = None, None, None, None
            elif anomaly_type == "sensor_fault":
                hum = round(random.uniform(-5, 110), 2)  # valeur hors plage

        rows.append({
            "timestamp": t.strftime("%Y-%m-%d %H:%M:%S"),
            "temperature_C": temp,
            "humidity_pct": hum,
            "pressure_hPa": pres,
            "luminosity_lux": lux
        })

    with open(output_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    print(f"[OK] Données générées : {output_path} ({n_points} points)")
    return output_path


# ── Chargement et nettoyage ───────────────────────────────────────────────────

def load_csv(path: str) -> list[dict]:
    """Charge un CSV et convertit les types."""
    records = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            record = {"timestamp": row["timestamp"]}
            for key in ["temperature_C", "humidity_pct", "pressure_hPa", "luminosity_lux"]:
                try:
                    record[key] = float(row[key]) if row[key] not in ("", "None") else None
                except (ValueError, KeyError):
                    record[key] = None
            records.append(record)
    return records


def clean_data(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """
    Sépare données valides / anomalies.
    Règles métier :
      - température : [-40, 85]°C  (plage capteur typique)
      - humidité    : [0, 100]%
      - pression    : [900, 1100] hPa
      - luminosité  : [0, 100 000] lux
    """
    LIMITS = {
        "temperature_C":   (-40, 85),
        "humidity_pct":    (0, 100),
        "pressure_hPa":    (900, 1100),
        "luminosity_lux":  (0, 100_000),
    }

    valid, anomalies = [], []

    for r in records:
        is_anomaly = False
        reasons = []

        # Valeurs manquantes
        if any(r[k] is None for k in LIMITS):
            missing = [k for k in LIMITS if r[k] is None]
            reasons.append(f"dropout: {missing}")
            is_anomaly = True
        else:
            # Valeurs hors plage
            for field, (lo, hi) in LIMITS.items():
                val = r[field]
                if val is not None and not (lo <= val <= hi):
                    reasons.append(f"{field}={val} hors [{lo},{hi}]")
                    is_anomaly = True

        if is_anomaly:
            r["_anomaly_reason"] = "; ".join(reasons)
            anomalies.append(r)
        else:
            valid.append(r)

    return valid, anomalies


# ── Statistiques ──────────────────────────────────────────────────────────────

def compute_stats(records: list[dict]) -> dict:
    """Calcule min, max, moyenne, écart-type pour chaque capteur."""
    fields = ["temperature_C", "humidity_pct", "pressure_hPa", "luminosity_lux"]
    stats = {}

    for field in fields:
        values = [r[field] for r in records if r.get(field) is not None]
        if not values:
            stats[field] = {"count": 0}
            continue
        n = len(values)
        mean = sum(values) / n
        variance = sum((v - mean) ** 2 for v in values) / n
        stats[field] = {
            "count":  n,
            "min":    round(min(values), 3),
            "max":    round(max(values), 3),
            "mean":   round(mean, 3),
            "std":    round(variance ** 0.5, 3),
            "range":  round(max(values) - min(values), 3),
        }
    return stats


# ── Rapport texte ─────────────────────────────────────────────────────────────

FIELD_LABELS = {
    "temperature_C":  ("Température",  "°C"),
    "humidity_pct":   ("Humidité",     "%"),
    "pressure_hPa":   ("Pression",     "hPa"),
    "luminosity_lux": ("Luminosité",   "lux"),
}

def generate_text_report(valid: list[dict], anomalies: list[dict],
                          stats: dict, output_dir: str) -> str:
    """Génère un rapport .txt structuré."""
    os.makedirs(output_dir, exist_ok=True)
    report_path = os.path.join(output_dir, "rapport_capteurs.txt")
    total = len(valid) + len(anomalies)
    anomaly_rate = len(anomalies) / total * 100 if total else 0

    lines = [
        "=" * 65,
        "   RAPPORT D'ANALYSE — DONNÉES CAPTEURS IoT",
        f"   Généré le : {datetime.now().strftime('%d/%m/%Y à %H:%M:%S')}",
        "=" * 65,
        "",
        "── RÉSUMÉ ──────────────────────────────────────────────────",
        f"  Points totaux      : {total}",
        f"  Points valides     : {len(valid)} ({100 - anomaly_rate:.1f}%)",
        f"  Anomalies détectées: {len(anomalies)} ({anomaly_rate:.1f}%)",
        "",
        "── STATISTIQUES PAR CAPTEUR ─────────────────────────────────",
    ]

    for field, s in stats.items():
        label, unit = FIELD_LABELS[field]
        if s.get("count", 0) == 0:
            lines.append(f"\n  {label} : aucune donnée valide")
            continue
        lines += [
            f"\n  {label} ({unit})",
            f"    Nb mesures : {s['count']}",
            f"    Min / Max  : {s['min']} / {s['max']}",
            f"    Moyenne    : {s['mean']}",
            f"    Écart-type : {s['std']}",
            f"    Amplitude  : {s['range']}",
        ]

    lines += [
        "",
        "── ANOMALIES DÉTECTÉES ──────────────────────────────────────",
    ]
    if not anomalies:
        lines.append("  Aucune anomalie détectée.")
    else:
        for a in anomalies[:20]:  # Limite affichage à 20
            lines.append(f"  [{a['timestamp']}]  {a['_anomaly_reason']}")
        if len(anomalies) > 20:
            lines.append(f"  ... et {len(anomalies) - 20} autres (voir anomalies.csv)")

    lines += ["", "=" * 65, "  Analyse produite par IoT Sensor Analyzer v1.0", "=" * 65]

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"[OK] Rapport texte    : {report_path}")
    return report_path


def export_anomalies_csv(anomalies: list[dict], output_dir: str) -> str:
    """Exporte les anomalies dans un CSV séparé."""
    path = os.path.join(output_dir, "anomalies.csv")
    if not anomalies:
        return ""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=anomalies[0].keys())
        writer.writeheader()
        writer.writerows(anomalies)
    print(f"[OK] Anomalies exportées : {path} ({len(anomalies)} lignes)")
    return path


def export_stats_json(stats: dict, output_dir: str) -> str:
    """Exporte les statistiques en JSON (utile pour intégration API)."""
    path = os.path.join(output_dir, "stats.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"generated_at": datetime.now().isoformat(), "stats": stats},
                  f, indent=2, ensure_ascii=False)
    print(f"[OK] Stats JSON       : {path}")
    return path


# ── Visualisation ASCII (sans dépendances) ────────────────────────────────────

def ascii_chart(records: list[dict], field: str, width: int = 60, height: int = 12) -> str:
    """Génère un mini graphe ASCII pour aperçu terminal."""
    values = [r[field] for r in records if r.get(field) is not None]
    if len(values) < 2:
        return f"  [Pas assez de données pour {field}]"

    # Sous-échantillonnage
    step = max(1, len(values) // width)
    sampled = values[::step][:width]

    v_min, v_max = min(sampled), max(sampled)
    if v_max == v_min:
        return f"  [Signal constant à {v_min}]"

    rows = []
    for row_i in range(height, 0, -1):
        threshold = v_min + (v_max - v_min) * row_i / height
        line = ""
        for v in sampled:
            line += "█" if v >= threshold else " "
        label, unit = FIELD_LABELS[field]
        if row_i == height:
            rows.append(f"  {v_max:8.1f} {unit} │{line}")
        elif row_i == 1:
            rows.append(f"  {v_min:8.1f} {unit} │{line}")
        else:
            rows.append(f"           │{line}")
    rows.append(f"           └{'─' * len(sampled)}")
    label, _ = FIELD_LABELS[field]
    rows.append(f"             {label} — {len(values)} mesures")
    return "\n".join(rows)


# ── Génération du graphe matplotlib (optionnel) ───────────────────────────────

def try_plot(records: list[dict], output_dir: str) -> bool:
    """Essaie de générer un graphe matplotlib. Retourne False si non dispo."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.dates as mdates

        timestamps = [datetime.strptime(r["timestamp"], "%Y-%m-%d %H:%M:%S") for r in records]
        fields = ["temperature_C", "humidity_pct", "pressure_hPa", "luminosity_lux"]
        colors = ["#e74c3c", "#3498db", "#2ecc71", "#f39c12"]

        fig, axes = plt.subplots(4, 1, figsize=(14, 10), sharex=True)
        fig.suptitle("Analyse Données Capteurs IoT — Station Météo Embarquée",
                     fontsize=14, fontweight="bold", y=0.98)

        for ax, field, color in zip(axes, fields, colors):
            values = [r.get(field) for r in records]
            valid_ts = [timestamps[i] for i, v in enumerate(values) if v is not None]
            valid_v  = [v for v in values if v is not None]
            label, unit = FIELD_LABELS[field]
            ax.plot(valid_ts, valid_v, color=color, linewidth=0.8, alpha=0.85)
            ax.fill_between(valid_ts, valid_v, alpha=0.15, color=color)
            ax.set_ylabel(f"{label}\n({unit})", fontsize=9)
            ax.grid(True, alpha=0.3, linestyle="--")
            ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m %Hh"))
            plt.setp(ax.get_xticklabels(), rotation=30, fontsize=7)

        plt.tight_layout()
        plot_path = os.path.join(output_dir, "graphe_capteurs.png")
        plt.savefig(plot_path, dpi=150, bbox_inches="tight")
        plt.close()
        print(f"[OK] Graphe matplotlib : {plot_path}")
        return True

    except ImportError:
        print("[INFO] matplotlib non disponible — graphe ASCII utilisé")
        return False


# ── Point d'entrée ────────────────────────────────────────────────────────────

def run(input_path: str, output_dir: str = "rapport") -> None:
    print("\n[IoT Sensor Analyzer] Démarrage de l'analyse...\n")

    records = load_csv(input_path)
    print(f"[OK] Fichier chargé   : {len(records)} enregistrements")

    valid, anomalies = clean_data(records)
    print(f"[OK] Nettoyage terminé : {len(valid)} valides, {len(anomalies)} anomalies")

    stats = compute_stats(valid)

    # Sorties
    generate_text_report(valid, anomalies, stats, output_dir)
    export_anomalies_csv(anomalies, output_dir)
    export_stats_json(stats, output_dir)

    # Visualisation
    plotted = try_plot(valid, output_dir)
    if not plotted:
        # Fallback ASCII
        print("\n── Aperçu graphique ASCII ──────────────────────────────────")
        for field in ["temperature_C", "humidity_pct"]:
            print(f"\n{ascii_chart(valid, field)}")

    print(f"\n[TERMINÉ] Tous les fichiers sont dans : {output_dir}/\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="IoT Sensor Data Analyzer")
    parser.add_argument("--input",        default="data/sensor_log.csv",
                        help="Fichier CSV d'entrée")
    parser.add_argument("--output",       default="rapport",
                        help="Dossier de sortie pour les rapports")
    parser.add_argument("--generate-demo", action="store_true",
                        help="Génère un fichier de données de démonstration")
    args = parser.parse_args()

    if args.generate_demo:
        csv_path = generate_demo_data(output_path=args.input)
        run(csv_path, args.output)
    else:
        if not os.path.exists(args.input):
            print(f"[ERREUR] Fichier introuvable : {args.input}")
            print("         Utilisez --generate-demo pour créer des données de test.")
        else:
            run(args.input, args.output)
