import math
from pathlib import Path

import matplotlib.pyplot as plt


def fit_s(ages_days, mean_strengths, t0, fc28):
    """直接使用實際齡期作為 te，以最小平方方法反推單一 S。"""
    if len(ages_days) != len(mean_strengths):
        raise ValueError("齡期數量必須與平均強度數量相同。")
    if t0 <= 0 or fc28 <= 0:
        raise ValueError("t0 與 fc28 必須大於 0。")
    if any(age <= 0.5 for age in ages_days):
        raise ValueError("每個齡期都必須大於 0.5 天。")
    if any(strength <= 0 for strength in mean_strengths):
        raise ValueError("平均強度必須全部大於 0。")

    # ln(fc_te / fc28) = S * [1 - sqrt(28 / ((te - 0.5) / t0))]
    x_values = [
        1 - math.sqrt(28 / ((age - 0.5) / t0))
        for age in ages_days
    ]
    y_values = [
        math.log(strength / fc28)
        for strength in mean_strengths
    ]

    denominator = sum(x * x for x in x_values)
    if denominator == 0:
        raise ValueError("齡期資料無法用來估算 S。")

    return sum(x * y for x, y in zip(x_values, y_values)) / denominator


def predict_strength(age, s_value, t0, fc28):
    """依齡期與反推的 S 計算模型預測強度。"""
    factor = 1 - math.sqrt(28 / ((age - 0.5) / t0))
    return math.exp(s_value * factor) * fc28


def main():
    # 平均強度依序對應 1、3、7、14、28 天
    ages_days = [1, 3, 7, 14, 28]
    mean_strengths = [6.27, 26.97, 41.57, 44.60, 47.53]
    age_28_measurements = [32.5, 28.6, 28.8, 31.1]

    t0 = 1
    fc28 = float(input("請輸入 28 天設計強度 fc28 (MPa)："))
    if fc28 <= 0:
        raise ValueError("28 天設計強度必須大於 0。")

    model_data = [
        (age, strength)
        for age, strength in zip(ages_days, mean_strengths)
        if strength > 0
    ]
    model_ages, model_strengths = zip(*model_data)
    average_fc28 = mean_strengths[-1]
    average_s_value = fit_s(model_ages, model_strengths, t0, average_fc28)
    design_s_value = fit_s(model_ages, model_strengths, t0, fc28)
    predicted_strengths = [
        predict_strength(age, design_s_value, t0, fc28)
        for age in ages_days
    ]
    smooth_ages = [
        ages_days[0] + (ages_days[-1] - ages_days[0]) * index / 499
        for index in range(500)
    ]
    average_curve_strengths = [
        predict_strength(age, average_s_value, t0, average_fc28)
        for age in smooth_ages
    ]
    design_curve_strengths = [
        predict_strength(age, design_s_value, t0, fc28)
        for age in smooth_ages
    ]

    print(f"\n28 天平均強度 = {average_fc28:.4f} MPa")
    print(f"\n28 天設計強度 fc28 = {fc28:.4f} MPa")
    print(f"平均強度曲線反推參數 S = {average_s_value:.6f}")
    print(f"設計強度曲線反推參數 S = {design_s_value:.6f}")
    print("\n各齡期實測平均值與模型預測值：")
    for age, measured, predicted in zip(
        ages_days, mean_strengths, predicted_strengths
    ):
        print(
            f"{age:>2} 天：平均值 {measured:>9.4f} MPa，"
            f"預測值 {predicted:>9.4f} MPa"
        )

    average_color = "#1f77b4"
    design_color = "#ff7f0e"
    plt.figure(figsize=(9, 6))
    plt.plot(
        smooth_ages,
        average_curve_strengths,
        color=average_color,
        linewidth=2,
        linestyle="--",
        label=(
            f"Water-cured average model ({average_fc28:g}), "
            f"S = {average_s_value:.6f}"
        ),
    )
    plt.scatter(
        ages_days,
        mean_strengths,
        marker="o",
        s=55,
        color=average_color,
        label="Water-cured average data points",
        zorder=3,
    )
    plt.scatter(
        [28] * len(age_28_measurements),
        age_28_measurements,
        marker="D",
        s=45,
        color="#9467bd",
        label="28-day measured strengths",
        zorder=4,
    )
    plt.plot(
        smooth_ages,
        design_curve_strengths,
        color=design_color,
        linewidth=2,
        label=(
            f"Design-strength model ({fc28:g}), "
            f"S = {design_s_value:.6f}"
        ),
    )
    plt.scatter(
        ages_days,
        predicted_strengths,
        marker="s",
        s=45,
        color=design_color,
        label="Design strength at test ages",
        zorder=3,
    )

    for age, strength in zip(ages_days, mean_strengths):
        offset = (0, 18) if age == 28 else (0, 8)
        plt.annotate(f"{strength:.1f}", (age, strength), xytext=offset,
                     textcoords="offset points", ha="center")
    label_offsets = [(-42, 12), (42, 12), (-42, -12), (42, 24)]
    for strength, label_offset in zip(age_28_measurements, label_offsets):
        plt.annotate(
            f"{strength:.1f}",
            (28, strength),
            xytext=label_offset,
            textcoords="offset points",
            ha="right",
        )
    for age, strength in zip(ages_days, predicted_strengths):
        offset = (0, -20) if age == 28 else (0, -14)
        plt.annotate(f"{strength:.1f}", (age, strength), xytext=offset,
                     textcoords="offset points", ha="center")

    plt.title("Water-Cured Average vs. Design Strength Model (DFM50)")
    plt.xlabel("Age (days)")
    plt.ylabel("Compressive Strength (MPa)")
    plt.xticks(ages_days)
    plt.xlim(right=30)
    plt.grid(True, linestyle="--", alpha=0.5)
    plt.legend()
    plt.tight_layout()

    output_path = Path(__file__).with_name("DFM50_平均值與預測值.png")
    plt.savefig(output_path, dpi=150)
    print(f"\n圖表已儲存至：{output_path}")
    plt.show()


if __name__ == "__main__":
    main()