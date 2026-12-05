from math import exp
from importlib import import_module
from pathlib import Path

import matplotlib.pyplot as plt
import DFM50
import DM50
import DT
import FM50
import M50
import T


AGES_DAYS = [1, 3, 7, 14, 28]
T0 = 1.0


def calculate_equivalent_age(age_data) -> float:
    return sum(
        age_data.INTERVAL_DAYS
        * exp(13.65 - 4000 / (273 + temperature_c / age_data.T0))
        for temperature_c in age_data.DAILY_MEAN_TEMPERATURES_C
    )


def main() -> None:
    existing_age_days = calculate_equivalent_age(
        import_module("1212")
    )
    additional_age_days = calculate_equivalent_age(
        import_module("1212_1104_to_1202")
    )

    models = [
        ("T", T, [13.07, 17.37, 20.23, 32.03, 35.30], "#1f77b4", existing_age_days, 35, [25.8]),
        ("M50", M50, [3.17, 23.57, 26.80, 47.13, 53.97], "#ff7f0e", existing_age_days, 35, [47.8, 52.5, 54.3]),
        ("FM50", FM50, [0.00, 16.47, 20.10, 21.37, 37.03], "#2ca02c", existing_age_days, 35, [34.9, 35.0]),
        ("DT", DT, [25.40, 39.33, 47.97, 52.07, 53.60], "#d62728", additional_age_days, 28, [48.7, 50.9, 49.0, 48.9]),
        ("DM50", DM50, [15.57, 45.47, 54.50, 58.10, 59.67], "#9467bd", additional_age_days, 28, [59.5, 60.9, 59.0, 60.8]),
        ("DFM50", DFM50, [6.27, 26.97, 41.57, 44.60, 47.53], "#8c564b", additional_age_days, 28, [32.5, 28.6, 28.8, 31.1]),
    ]
    predictions = []
    plt.figure(figsize=(9, 6))
    measured_legend_added = False
    for (
        name,
        model,
        strengths,
        color,
        equivalent_age_days,
        measured_age,
        measured_strengths,
    ) in models:
        # Match each source script's fit behavior by excluding zero strengths.
        fit_data = [
            (age, strength)
            for age, strength in zip(AGES_DAYS, strengths)
            if strength > 0
        ]
        fit_ages, fit_strengths = zip(*fit_data)
        fc28 = strengths[-1]
        s_value = model.fit_s(fit_ages, fit_strengths, T0, fc28)
        curve_ages = [
            1 + (equivalent_age_days - 1) * index / 499
            for index in range(500)
        ]
        curve_strengths = [
            model.predict_strength(age, s_value, T0, fc28)
            for age in curve_ages
        ]
        predicted_strength = model.predict_strength(
            equivalent_age_days, s_value, T0, fc28
        )
        predictions.append((name, equivalent_age_days, predicted_strength, color))
        plt.plot(
            curve_ages,
            curve_strengths,
            color=color,
            linewidth=2,
            label=f"{name} prediction curve",
        )
        plt.scatter(
            [measured_age] * len(measured_strengths),
            measured_strengths,
            facecolors="none",
            edgecolors=color,
            marker="o",
            s=55,
            linewidths=1.5,
            label=(
                "Measured 28/35-day strengths"
                if not measured_legend_added
                else None
            ),
            zorder=3,
        )
        measured_legend_added = True

        print(
            f"{name}: fc28 = {fc28:.4f} MPa, S = {s_value:.9f}, "
            f"te = {equivalent_age_days:.6f} 天, "
            f"fc_te = {predicted_strength:.6f} MPa"
        )

    for name, equivalent_age_days, predicted_strength, color in predictions:
        plt.scatter(
            [equivalent_age_days],
            [predicted_strength],
            color=color,
            marker="*",
            s=180,
            zorder=4,
        )
        plt.annotate(
            f"{name}: te={equivalent_age_days:.2f} d, "
            f"{predicted_strength:.2f} MPa",
            (equivalent_age_days, predicted_strength),
            xytext=(12, 0),
            textcoords="offset points",
            va="center",
        )

    max_equivalent_age_days = max(existing_age_days, additional_age_days)
    plt.xlim(0, max_equivalent_age_days + 10)
    plt.title("Equivalent-Age Strength Predictions")
    plt.xlabel("Equivalent age (days)")
    plt.ylabel("Compressive strength (MPa)")
    plt.xticks([0, 3, 7, 14, 28, 35])
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend()
    plt.tight_layout()

    output_path = Path(__file__).with_name("T組驗證_等效齡期點.png")
    plt.savefig(output_path, dpi=150)
    print(f"圖表已儲存至：{output_path}")


if __name__ == "__main__":
    main()