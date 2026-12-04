import math
from pathlib import Path

import matplotlib.pyplot as plt

plt.rcParams["font.sans-serif"] = [
    "Microsoft JhengHei",
    "Microsoft YaHei",
    "SimHei",
    "DejaVu Sans",
]
plt.rcParams["axes.unicode_minus"] = False


def fit_s(ages_days, mean_strengths, t0, fc28):
    """依各齡期實驗平均強度反推模型參數 S。"""
    if len(ages_days) != len(mean_strengths):
        raise ValueError("齡期數量必須與平均強度數量相同。")
    if t0 <= 0 or fc28 <= 0:
        raise ValueError("t0 與 28 天強度必須大於 0。")

    model_data = [
        (age, strength)
        for age, strength in zip(ages_days, mean_strengths)
        if strength > 0
    ]
    if not model_data:
        raise ValueError("至少需要一筆大於 0 的平均強度才能擬合。")

    model_ages, model_strengths = zip(*model_data)
    if any(age <= 0.5 for age in model_ages):
        raise ValueError("每個用於擬合的齡期都必須大於 0.5 天。")

    x_values = [
        1 - math.sqrt(28 / ((age - 0.5) / t0))
        for age in model_ages
    ]
    y_values = [
        math.log(strength / fc28)
        for strength in model_strengths
    ]
    denominator = sum(x * x for x in x_values)
    if denominator == 0:
        raise ValueError("齡期資料無法用來估算 S。")

    return sum(x * y for x, y in zip(x_values, y_values)) / denominator


def predict_strength(age, s_value, t0, fc28):
    """依齡期、實驗資料擬合的 S 與設計強度計算預測強度。"""
    factor = 1 - math.sqrt(28 / ((age - 0.5) / t0))
    return math.exp(s_value * factor) * fc28


def main():
    ages_days = [1, 3, 7, 14, 28]
    mixtures = {
        "T": [13.07, 17.37, 20.23, 32.03, 35.30],
        "M50": [3.17, 23.57, 26.80, 47.13, 53.97],
        "FM50": [0.00, 16.47, 20.10, 21.37, 37.03],
        "DT": [25.40, 39.33, 47.97, 52.07, 53.60],
        "DM50": [15.57, 45.47, 54.50, 58.10, 59.67],
        "DFM50": [6.27, 26.97, 41.57, 44.60, 47.53],
    }
    design_strengths = {
        "T": 26.575,
        "M50": 23.875,
        "FM50": 26.85,
        "DT": 35.65,
        "DM50": 38.91,
        "DFM50": 31.07,
    }
    seven_day_strengths = {
        "T": 23.295,
        "M50": 26.105,
        "FM50": 27.885,
        "DT": 26.95,
        "DM50": 29.94,
        "DFM50": 19.845,
    }

    t0 = 1
    smooth_ages = [
        ages_days[0] + (ages_days[-1] - ages_days[0]) * index / 499
        for index in range(500)
    ]

    plt.figure(figsize=(11, 7))
    markers = ["o", "s", "^", "D", "v", "P"]
    design_label_offsets = {
        "T": (0, 10),
        "M50": (0, -14),
        "FM50": (0, 10),
        "DT": (0, 10),
        "DM50": (0, 10),
        "DFM50": (0, -14),
    }
    for (name, mean_strengths), marker in zip(mixtures.items(), markers):
        average_fc28 = mean_strengths[-1]
        s_value = fit_s(ages_days, mean_strengths, t0, average_fc28)
        design_fc28 = design_strengths[name]
        seven_day_strength = seven_day_strengths[name]
        curve_strengths = [
            predict_strength(age, s_value, t0, design_fc28)
            for age in smooth_ages
        ]
        line, = plt.plot(
            smooth_ages,
            curve_strengths,
            linewidth=2,
            label=(
                f"{name} 設計預測 "
                f"(fc28={design_fc28:g}, S={s_value:.4f})"
            ),
        )
        plt.scatter(
            [28],
            [design_fc28],
            marker=marker,
            s=60,
            color=line.get_color(),
            label="_nolegend_",
            zorder=3,
        )
        plt.scatter(
            [7],
            [seven_day_strength],
            marker="x",
            s=65,
            color=line.get_color(),
            label="_nolegend_",
            zorder=4,
        )
        plt.annotate(
            f"{design_fc28:g}",
            (28, design_fc28),
            xytext=design_label_offsets[name],
            textcoords="offset points",
            ha="center",
            fontsize=11,
        )
        print(
            f"{name}: 28 天實驗平均強度 = {average_fc28:.4f}, "
            f"S = {s_value:.6f}, "
            f"28 天設計強度 = {design_fc28:.4f}, "
            f"7 天數據點 = {seven_day_strength:.3f}"
        )

    plt.scatter(
        [],
        [],
        marker="x",
        s=65,
        color="black",
        label="7-day data points",
    )
    plt.title("Six Mixtures: Design Predictions and 7-Day Data")
    plt.xlabel("Age (days)")
    plt.ylabel("Compressive Strength (MPa)")
    plt.xticks(ages_days, fontsize=11)
    plt.yticks(fontsize=11)
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend(ncol=2, fontsize=8)
    plt.tight_layout()

    output_path = Path(__file__).with_name("六配比設計強度預測曲線.png")
    plt.savefig(output_path, dpi=150)
    print(f"\n圖表已儲存至：{output_path}")
    plt.show()


if __name__ == "__main__":
    main()