"""PJT02：講座募集の進捗ダッシュボード。"""

from pathlib import Path

import pandas as pd
import streamlit as st

DATA_DIR = Path(__file__).resolve().parent / "data"
AS_OF = pd.Timestamp("2026-10-31")

st.set_page_config(page_title="講座募集ダッシュボード", layout="wide")
st.title("講座募集ダッシュボード")
st.caption("架空の配布データを使用しています。集計基準日：2026年10月31日")

try:
    master = pd.read_csv(DATA_DIR / "course_master.csv")
    applications = pd.read_csv(DATA_DIR / "applications_daily.csv")

    for column in ["recruitment_start", "recruitment_end"]:
        master[column] = pd.to_datetime(master[column], errors="raise")

    applications["date"] = pd.to_datetime(
        applications["date"], errors="raise"
    )

    if master["term_id"].duplicated().any():
        raise ValueError("講座目標マスタに募集回IDの重複があります。")

    applications["applications"] = pd.to_numeric(
        applications["applications"], errors="raise"
    )
    if (
        applications["applications"].isna().any()
        or (applications["applications"] < 0).any()
        or (applications["applications"] % 1 != 0).any()
    ):
        raise ValueError("申込数には0以上の整数を指定してください。")

    master["target_applications"] = pd.to_numeric(
        master["target_applications"], errors="raise"
    )
    if (
        master["target_applications"].isna().any()
        or (master["target_applications"] <= 0).any()
    ):
        raise ValueError("目標申込数には正の数を指定してください。")

    if (master["recruitment_end"] < master["recruitment_start"]).any():
        raise ValueError("募集終了日が開始日より前になっています。")

    checked = applications.merge(
        master[
            ["course_id", "term_id", "recruitment_start", "recruitment_end"]
        ],
        on=["course_id", "term_id"],
        how="left",
        validate="many_to_one",
        indicator=True,
    )
    if (checked["_merge"] != "both").any():
        raise ValueError("マスタに存在しない講座・募集回の申込があります。")

    if (
        (checked["date"] < checked["recruitment_start"])
        | (checked["date"] > checked["recruitment_end"])
    ).any():
        raise ValueError("募集期間外の申込データがあります。")

    actuals = (
        applications.loc[applications["date"] <= AS_OF]
        .groupby(["course_id", "term_id"], as_index=False)["applications"]
        .sum()
    )
    summary = master.merge(
        actuals,
        on=["course_id", "term_id"],
        how="left",
        validate="one_to_one",
    )
    summary["applications"] = summary["applications"].fillna(0).astype(int)
    summary["達成率（%）"] = (
        summary["applications"] / summary["target_applications"] * 100
    )
    summary["目標との差（件）"] = (
        summary["applications"] - summary["target_applications"]
    )

    total_days = (
        summary["recruitment_end"] - summary["recruitment_start"]
    ).dt.days + 1
    elapsed_days = (AS_OF - summary["recruitment_start"]).dt.days + 1
    elapsed_days = elapsed_days.clip(lower=0)
    elapsed_days = elapsed_days.where(elapsed_days <= total_days, total_days)

    summary["基準日時点の目安（件）"] = (
        summary["target_applications"] * elapsed_days / total_days
    ).round(1)
    summary["目安との差（件）"] = (
        summary["applications"] - summary["基準日時点の目安（件）"]
    ).round(1)

    def progress_status(row):
        if AS_OF < row["recruitment_start"]:
            return "募集前"
        if AS_OF > row["recruitment_end"]:
            return (
                "募集終了・達成"
                if row["applications"] >= row["target_applications"]
                else "募集終了・未達"
            )
        if row["applications"] >= row["target_applications"]:
            return "募集中・達成"
        if row["目安との差（件）"] < 0:
            return "募集中・遅れ"
        return "募集中・目安以上"

    summary["進捗状況"] = summary.apply(progress_status, axis=1)

except (OSError, ValueError, KeyError, pd.errors.ParserError) as error:
    st.error(f"データを読み込めませんでした：{error}")
    st.stop()

courses = st.multiselect(
    "表示する講座",
    options=sorted(summary["course_name"].unique()),
    default=sorted(summary["course_name"].unique()),
)
view = summary.loc[summary["course_name"].isin(courses)].copy()

if view.empty:
    st.info("表示する講座を選んでください。")
    st.stop()

left, middle, right = st.columns(3)
left.metric("申込実績の合計", f"{view['applications'].sum():,} 件")
middle.metric("目標申込数の合計", f"{view['target_applications'].sum():,} 件")
right.metric(
    "募集中で進捗が遅れている募集回",
    f"{(view['進捗状況'] == '募集中・遅れ').sum()} 件",
)

st.subheader("募集回ごとの進捗")

display = view.rename(
    columns={
        "course_name": "講座",
        "term_id": "募集回ID",
        "target_applications": "目標申込数（件）",
        "applications": "申込実績（件）",
    }
)
columns = [
    "講座",
    "募集回ID",
    "進捗状況",
    "目標申込数（件）",
    "申込実績（件）",
    "達成率（%）",
    "目標との差（件）",
    "基準日時点の目安（件）",
    "目安との差（件）",
]

st.dataframe(
    display[columns].style.format(
        {
            "達成率（%）": "{:.1f}",
            "基準日時点の目安（件）": "{:,.1f}",
            "目安との差（件）": "{:,.1f}",
        }
    ).map(
        lambda value: (
            "background-color: #fff0f0; color: #b42318"
            if value == "募集中・遅れ"
            else ""
        ),
        subset=["進捗状況"],
    ),
    hide_index=True,
)

with st.expander("数値と進捗判定の定義"):
    st.markdown(
        """
- **申込実績**：申込システムの実数を、基準日まで募集回別に合計。
- **達成率**：申込実績 ÷ 目標申込数 × 100。
- **目標との差**：申込実績 − 目標申込数。マイナスは未達。
- **基準日時点の目安**：目標申込数 × 募集期間の経過日数 ÷ 募集期間の日数。
  開始日・終了日を含め、経過日数は0日から募集期間の日数までとします。
- **募集中・遅れ**：募集中で、申込実績が上記の目安を下回る募集回。
- 均等な申込ペースを仮定した暫定的な目安です。
  季節性や締切直前の増加を考慮した予測ではありません。
- 合計値には、選択した講座の過去の募集回も含みます。
"""
    )