import math
from pathlib import Path

import matplotlib.pyplot as plt


def fit_s(ages_days, mean_strengths, t0, fc28):
    """依各齡期平均強度反推模型參數 S。"""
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
    """依齡期、參數 S 與 28 天平均強度計算模型預測值。"""
    factor = 1 - math.sqrt(28 / ((age - 0.5) / t0))
    return math.exp(s_value * factor) * fc28


def main():
    ages_days = [1, 3, 7, 14, 28]
    mixtures = {
        "T": [13.07, 17.37, 20.23, 32.03, 35.30],
        "DFM50": [3.17, 23.57, 26.80, 47.13, 53.97],
        "FM50": [0.00, 16.47, 20.10, 21.37, 37.03],
        "DT": [25.40, 39.33, 47.97, 52.07, 53.60],
        "DM50": [15.57, 45.47, 54.50, 58.10, 59.67],
        "M50": [3.17, 23.57, 26.80, 47.13, 53.97],
    }

    t0 = 1
    smooth_ages = [
        ages_days[0] + (ages_days[-1] - ages_days[0]) * index / 499
        for index in range(500)
    ]

    plt.figure(figsize=(11, 7))
    markers = ["o", "s", "^", "D", "v", "P"]
    label_offsets = [(0, 8), (0, 18), (0, -8), (0, 28), (0, -18), (0, 38)]
    for (name, mean_strengths), marker, label_offset in zip(
        mixtures.items(), markers, label_offsets
    ):
        average_fc28 = mean_strengths[-1]
        s_value = fit_s(ages_days, mean_strengths, t0, average_fc28)
        curve_strengths = [
            predict_strength(age, s_value, t0, average_fc28)
            for age in smooth_ages
        ]
        line, = plt.plot(
            smooth_ages,
            curve_strengths,
            linewidth=2,
            label=f"{name} (28-day avg={average_fc28:g}, S={s_value:.4f})",
        )
        plt.scatter(
            ages_days,
            mean_strengths,
            marker=marker,
            s=45,
            color=line.get_color(),
            label=f"{name} age averages",
            zorder=3,
        )
        for age, strength in zip(ages_days, mean_strengths):
            plt.annotate(
                f"{strength:.1f}",
                (age, strength),
                xytext=label_offset,
                textcoords="offset points",
                ha="center",
                fontsize=11,
            )
        print(
            f"{name}: 28 天平均強度 = {average_fc28:.4f}, "
            f"S = {s_value:.6f}"
        )

    plt.title("Six Mixtures: Age-Average Data and Model Curves")
    plt.xlabel("Age (days)")
    plt.ylabel("Compressive Strength (MPa)")
    plt.xticks(ages_days, fontsize=11)
    plt.yticks(fontsize=11)
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend(ncol=2, fontsize=8)
    plt.tight_layout()

    output_path = Path(__file__).with_name("六配比齡期平均值模型比較.png")
    plt.savefig(output_path, dpi=150)
    print(f"\n圖表已儲存至：{output_path}")
    plt.show()


if __name__ == "__main__":
    main()