"""CSVの必須項目・数値・重複を検証する。"""

from pathlib import Path
import pandas as pd

SPECS = {
    "course_master.csv": {
        "required": [
            "course_id", "course_name", "landing_page", "term_id",
            "term_name", "recruitment_start", "recruitment_end",
            "course_start", "target_applications", "ad_budget_jpy",
        ],
        "keys": ["term_id"],
        "numbers": ["target_applications", "ad_budget_jpy"],
        "dates": [
            "recruitment_start", "recruitment_end", "course_start",
        ],
    },
    "applications_daily.csv": {
        "required": ["date", "course_id", "term_id", "applications"],
        "keys": ["date", "course_id", "term_id"],
        "numbers": ["applications"],
        "dates": ["date"],
    },
    "ads_daily.csv": {
        "required": [
            "date", "platform", "campaign_name", "course_id",
            "term_id", "impressions", "clicks", "cost_jpy",
            "platform_conversions",
        ],
        "keys": ["date", "platform", "campaign_name"],
        "numbers": [
            "impressions", "clicks", "cost_jpy", "platform_conversions",
        ],
        "dates": ["date"],
    },
    "ga4_daily.csv": {
        "required": [
            "date", "landingPage", "sessionDefaultChannelGroup",
            "sessions", "totalUsers", "newUsers", "engagedSessions",
            "keyEvents_form_start", "keyEvents_application_submit",
        ],
        "keys": ["date", "landingPage", "sessionDefaultChannelGroup"],
        "numbers": [
            "sessions", "totalUsers", "newUsers", "engagedSessions",
            "keyEvents_form_start", "keyEvents_application_submit",
        ],
        "dates": ["date"],
    },
}


def validate_csv(source, filename):
    """CSVを検証し、変換済みのDataFrameを返す。"""
    spec = SPECS[filename]
    frame = pd.read_csv(source, dtype=str, encoding="utf-8-sig")

    missing = set(spec["required"]) - set(frame.columns)
    if missing:
        raise ValueError(f"{filename}: 必須列がありません: {sorted(missing)}")
    if frame.empty:
        raise ValueError(f"{filename}: データが空です。")

    for column in spec["required"]:
        values = frame[column]
        if values.isna().any() or values.str.strip().eq("").any():
            raise ValueError(f"{filename}: {column}に空欄があります。")

    for column in spec["numbers"]:
        values = pd.to_numeric(frame[column], errors="raise")
        invalid = (
            ~values.between(0, 10**15)
            | values.mod(1).ne(0)
        )
        if invalid.any():
            raise ValueError(
                f"{filename}: {column}には0以上の整数が必要です。"
            )
        frame[column] = values.astype("int64")

    for column in spec["dates"]:
        pattern = "%Y%m%d" if filename == "ga4_daily.csv" else "%Y-%m-%d"
        frame[column] = pd.to_datetime(
            frame[column], format=pattern, errors="raise"
        )
        if frame[column].isna().any():
            raise ValueError(f"{filename}: {column}に日付の欠損があります。")

    if frame.duplicated(spec["keys"]).any():
        raise ValueError(
            f"{filename}: 同じキーの行が重複しています: {spec['keys']}"
        )

    if filename == "course_master.csv":
        if frame["target_applications"].le(0).any():
            raise ValueError("目標申込数には正の整数が必要です。")
        if frame["recruitment_end"].lt(frame["recruitment_start"]).any():
            raise ValueError("募集終了日が開始日より前になっています。")

    return frame


if __name__ == "__main__":
    for filename in SPECS:
        try:
            frame = validate_csv(Path("data") / filename, filename)
            print(f"OK: {filename} / {len(frame):,}行")
        except (OSError, ValueError, KeyError) as error:
            print(f"NG: {error}")
            raise SystemExit(1)
