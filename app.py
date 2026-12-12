"""PJT02：講座募集の進捗ダッシュボード。"""

from pathlib import Path

import pandas as pd
import streamlit as st

from data_checks import validate_csv

DATA_DIR = Path(__file__).resolve().parent / "data"
AS_OF = pd.Timestamp("2026-10-31")

st.set_page_config(page_title="講座募集ダッシュボード", layout="wide")
st.title("講座募集ダッシュボード")
st.caption("架空の配布データを使用しています。集計基準日：2026年10月31日")

try:
    master = validate_csv(DATA_DIR / "course_master.csv", "course_master.csv")
    applications = validate_csv(DATA_DIR / "applications_daily.csv", "applications_daily.csv")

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
    )
    summary["目安との差（件）"] = (
        summary["applications"] - summary["基準日時点の目安（件）"]
    )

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

st.divider()
st.header("チャネル別の分析")

try:
    ga4 = validate_csv(DATA_DIR / "ga4_daily.csv", "ga4_daily.csv")
    ads = validate_csv(DATA_DIR / "ads_daily.csv", "ads_daily.csv")

    ga4["date"] = pd.to_datetime(
        ga4["date"], format="%Y%m%d", errors="raise"
    )
    ads["date"] = pd.to_datetime(ads["date"], errors="raise")

    ga4["channel"] = ga4["sessionDefaultChannelGroup"]
    ads["channel"] = ads["platform"].map(
        {
            "Google広告": "Paid Search",
            "Meta広告": "Paid Social",
            "X広告": "Paid Social",
        }
    )
    if ads["channel"].isna().any():
        raise ValueError("対応するチャネルが未設定の広告媒体があります。")

    analytics_master = master.loc[
        master["course_name"].isin(courses)
    ].copy()
    analytics_master["label"] = (
        analytics_master["course_name"]
        + " / "
        + analytics_master["term_id"]
    )

    selected_label = st.selectbox(
        "分析する講座・募集回",
        analytics_master["label"].tolist(),
    )
    selected = analytics_master.loc[
        analytics_master["label"] == selected_label
    ].iloc[0]

    period_start = selected["recruitment_start"]
    period_end = min(selected["recruitment_end"], AS_OF)

    if period_start > period_end:
        st.info("この募集回は、基準日時点では募集開始前です。")
    else:
        dates = st.date_input(
            "分析期間",
            value=(period_start.date(), period_end.date()),
            min_value=period_start.date(),
            max_value=period_end.date(),
        )

        if len(dates) != 2:
            st.info("開始日と終了日の両方を選んでください。")
        else:
            start, end = [pd.Timestamp(value) for value in dates]

            traffic = ga4.loc[
                (ga4["landingPage"] == selected["landing_page"])
                & ga4["date"].between(start, end)
            ].copy()

            spending = ads.loc[
                (ads["course_id"] == selected["course_id"])
                & (ads["term_id"] == selected["term_id"])
                & ads["date"].between(start, end)
            ].copy()

            available_channels = sorted(
                set(traffic["channel"]) | set(spending["channel"])
            )
            channels = st.multiselect(
                "分析するチャネル",
                options=available_channels,
                default=available_channels,
            )

            traffic = traffic.loc[traffic["channel"].isin(channels)]
            spending = spending.loc[spending["channel"].isin(channels)]

            traffic_daily = traffic.groupby(
                ["date", "channel"], as_index=False
            ).agg(
                sessions=("sessions", "sum"),
                applications=("keyEvents_application_submit", "sum"),
            )
            spending_daily = spending.groupby(
                ["date", "channel"], as_index=False
            ).agg(cost_jpy=("cost_jpy", "sum"))

            daily = traffic_daily.merge(
                spending_daily,
                on=["date", "channel"],
                how="outer",
                validate="one_to_one",
            )

            if daily.empty:
                st.info("選択した条件にデータがありません。")
            else:
                # 片方だけに存在する日は、欠けた数値を0と断定しない。
                # CPAは両方のデータがある有料チャネルだけで計算する。
                paid = daily["channel"].isin(
                    ["Paid Search", "Paid Social"]
                )
                daily["CVR（%）"] = (
                    daily["applications"]
                    / daily["sessions"].where(daily["sessions"] > 0)
                    * 100
                )
                daily["参考CPA（円）"] = (
                    daily["cost_jpy"]
                    / daily["applications"].where(
                        daily["applications"] > 0
                    )
                ).where(paid)

                if daily[
                    ["sessions", "applications"]
                ].isna().any(axis=1).any():
                    st.warning(
                        "広告実績はありますが、対応するGA4データが"
                        "ない日があります。該当日のCVR・CPAは算出しません。"
                    )

                import plotly.express as px

                metric = st.selectbox(
                    "グラフに表示する指標",
                    ["セッション数", "CVR（%）", "参考CPA（円）"],
                )
                y_column = (
                    "sessions" if metric == "セッション数" else metric
                )

                # 日付の行自体がない箇所も欠測として残す。
                chart_index = pd.MultiIndex.from_product(
                    [pd.date_range(start, end), channels],
                    names=["date", "channel"],
                )
                chart_daily = (
                    daily.set_index(["date", "channel"])
                    .reindex(chart_index)
                    .reset_index()
                )
                chart = px.line(
                    chart_daily.sort_values(["channel", "date"]),
                    x="date",
                    y=y_column,
                    color="channel",
                    markers=True,
                    labels={
                        "date": "日付",
                        "channel": "チャネル",
                        y_column: metric,
                    },
                )
                chart.update_traces(connectgaps=False)
                st.plotly_chart(chart)

                st.caption(
                    "欠損値・分母0の指標は空欄です。"
                    "自然流入など広告対象外のCPAは算出しません。"
                )

                table = daily.rename(
                    columns={
                        "date": "日付",
                        "channel": "チャネル",
                        "sessions": "セッション数",
                        "applications": "GA4申込数",
                        "cost_jpy": "広告費（円）",
                    }
                ).sort_values(["日付", "チャネル"])
                table["日付"] = table["日付"].dt.strftime("%Y-%m-%d")

                st.dataframe(
                    table[
                        [
                            "日付",
                            "チャネル",
                            "セッション数",
                            "GA4申込数",
                            "広告費（円）",
                            "CVR（%）",
                            "参考CPA（円）",
                        ]
                    ],
                    hide_index=True,
                )

                with st.expander("チャネル分析の指標の定義"):
                    st.markdown(
                        """
- **セッション数**：GA4のsessions。LPへのアクセスの指標です。
- **CVR**：GA4の申込完了イベント数 ÷ セッション数 × 100。
- **参考CPA**：同じ日・募集回・有料チャネルの広告費 ÷ GA4の申込完了イベント数。
- 本申込のチャネル別実数は取得できないため、GA4イベントを代理指標として使用しています。
  本申込1件あたりの獲得単価ではなく、計測漏れや計測方法の違いの影響を受けます。
- Google広告をPaid Search、Meta広告とX広告をPaid Socialに対応させます。
- 広告媒体のplatform_conversionsは、このCPAの分母には使いません。
- 申込システムの実数にはチャネル情報がないため、
  チャネル分析にはGA4の申込数を使います。
- 表のCPAは日別の値です。期間全体のCPAを求める場合、
  日別CPAの平均ではなく、期間の広告費合計 ÷ 申込数合計で計算します。
"""
                    )

except (OSError, ValueError, KeyError, pd.errors.ParserError) as error:
    st.error(f"チャネル分析のデータを読み込めませんでした：{error}")

st.divider()
st.header("データの更新")
st.caption(
    "CSV4種類をまとめて選択してください。現在のデータを全件置き換えます。"
    "過去分を残す場合は、過去分を含むCSVを用意してください。"
)

from io import BytesIO
from datetime import datetime, timezone
import shutil

from data_checks import SPECS, validate_csv

uploaded = st.file_uploader(
    "更新するCSV4種類",
    type=["csv"],
    accept_multiple_files=True,
)

if st.button("検証して更新", disabled=not uploaded):
    try:
        names = [file.name for file in uploaded]
        if len(names) != len(set(names)):
            raise ValueError("同じファイル名が複数選択されています。")
        if set(names) != set(SPECS):
            raise ValueError(
                "course_master.csv、applications_daily.csv、"
                "ads_daily.csv、ga4_daily.csvの4種類を選択してください。"
            )

        payloads = {file.name: file.getvalue() for file in uploaded}
        frames = {
            name: validate_csv(BytesIO(content), name)
            for name, content in payloads.items()
        }

        new_master = frames["course_master.csv"]
        for name in ["applications_daily.csv", "ads_daily.csv"]:
            checked_rows = frames[name].merge(
                new_master[
                    [
                        "course_id", "term_id",
                        "recruitment_start", "recruitment_end",
                    ]
                ],
                on=["course_id", "term_id"],
                how="left",
                validate="many_to_one",
                indicator=True,
            )
            if checked_rows["_merge"].ne("both").any():
                raise ValueError(f"{name}: マスタにない講座・募集回があります。")
            if (
                checked_rows["date"].lt(checked_rows["recruitment_start"])
                | checked_rows["date"].gt(checked_rows["recruitment_end"])
            ).any():
                raise ValueError(f"{name}: 募集期間外のデータがあります。")

        if not frames["ga4_daily.csv"]["landingPage"].isin(
            new_master["landing_page"]
        ).all():
            raise ValueError("GA4にマスタ未登録のLPがあります。")

        if not frames["ads_daily.csv"]["platform"].isin(
            ["Google広告", "Meta広告", "X広告"]
        ).all():
            raise ValueError("未対応の広告媒体があります。")

        # 検証がすべて完了してから、元データをバックアップする。
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = DATA_DIR / "backups" / stamp
        backup.mkdir(parents=True, exist_ok=False)

        for name in SPECS:
            shutil.copy2(DATA_DIR / name, backup / name)

        try:
            for name, content in payloads.items():
                (DATA_DIR / name).write_bytes(content)
        except OSError:
            for name in SPECS:
                shutil.copy2(backup / name, DATA_DIR / name)
            raise

        st.success(
            "4種類のCSVを更新しました。上の表示を更新するには、"
            "下の「最新データで再表示」を押してください。"
        )
        st.caption(f"更新前のデータ保存先：data/backups/{stamp}")

    except (OSError, ValueError, KeyError, UnicodeError) as error:
        st.error(f"更新できませんでした：{error}")

if st.button("最新データで再表示"):
    st.rerun()
