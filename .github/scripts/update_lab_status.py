import csv
from dataclasses import dataclass
from datetime import datetime
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

# --- CONFIGURATION ---
CHANNEL_ID = "UChy7QRfWL2mDN8seUqjD8tw"
CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vTUahX8lrOmnF4JlJYKzuNVSnZZJAC8UoLhjKcmXRcy0MpRHbieAzLIAqoh9oEL1bgLYBVQuNVFsX1V/pub?gid=270845334&single=true&output=csv"
README_PATH = "README.md"
MARKER = "### 🔬 Current Research Focus"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


@dataclass
class UpcomingVideo:
    title: str
    date_label: str
    is_available: bool


def _fetch_text(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _get_latest_from_rss(channel_id: str) -> tuple[str, str] | None:
    rss_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    xml_text = _fetch_text(rss_url)
    root = ET.fromstring(xml_text)

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
    }
    first_entry = root.find("atom:entry", ns)
    if first_entry is None:
        return None

    title_el = first_entry.find("atom:title", ns)
    vid_el = first_entry.find("yt:videoId", ns)
    if title_el is not None and title_el.text and vid_el is not None and vid_el.text:
        return title_el.text.strip(), f"https://www.youtube.com/watch?v={vid_el.text.strip()}"
    return None


def _extract_yt_initial_data(html: str) -> dict | None:
    for pattern in (
        r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>",
        r"ytInitialData\s*=\s*(\{.*?\});\s*</script>",
    ):
        match = re.search(pattern, html, re.DOTALL)
        if match:
            return json.loads(match.group(1))
    return None


def _find_first_video_renderer(obj) -> tuple[str, str] | None:
    if isinstance(obj, dict):
        if "videoRenderer" in obj and isinstance(obj["videoRenderer"], dict):
            vr = obj["videoRenderer"]
            vid = vr.get("videoId")
            runs = vr.get("title", {}).get("runs", [])
            title = "".join(r.get("text", "") for r in runs if isinstance(r, dict)).strip()
            if vid and title:
                return title, f"https://www.youtube.com/watch?v={vid}"
        for val in obj.values():
            found = _find_first_video_renderer(val)
            if found:
                return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_first_video_renderer(item)
            if found:
                return found
    return None


def get_latest_youtube_video() -> tuple[str, str]:
    try:
        rss_result = _get_latest_from_rss(CHANNEL_ID)
        if rss_result:
            print(f"[INFO] Latest video (RSS): {rss_result[0]} -> {rss_result[1]}")
            return rss_result
    except Exception as e:
        print(f"[WARN] RSS failed: {e}")

    try:
        html = _fetch_text(f"https://www.youtube.com/channel/{CHANNEL_ID}/videos")
        data = _extract_yt_initial_data(html)
        page_result = _find_first_video_renderer(data) if data else None
        if page_result:
            print(f"[INFO] Latest video (/videos): {page_result[0]} -> {page_result[1]}")
            return page_result
    except Exception as e:
        print(f"[WARN] /videos scrape failed: {e}")

    print("[WARN] Falling back to default latest video.")
    return "Latest Lab Report", "https://youtube.com/@truespeclab"


def _parse_sheet_date(day_val: str, month_val: str, year_val: str | None, today: datetime) -> datetime | None:
    day_clean = day_val.strip()
    month_clean = month_val.strip()

    if year_val and year_val.strip().isdigit():
        year = int(year_val.strip())
    else:
        year = today.year
        probe = None
        for fmt in ("%d %B %Y", "%d %b %Y"):
            try:
                probe = datetime.strptime(f"{day_clean} {month_clean} {year}", fmt)
                break
            except ValueError:
                continue
        if probe is None:
            return None
        if (today - probe).days > 60:
            year += 1
        return probe.replace(year=year)

    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(f"{day_clean} {month_clean} {year}", fmt)
        except ValueError:
            continue
    return None


def get_upcoming_video() -> UpcomingVideo:
    today = datetime.now()
    start_of_today = today.replace(hour=0, minute=0, second=0, microsecond=0)
    fallback = UpcomingVideo(title="System Telemetry", date_label="TBD", is_available=False)

    try:
        content = _fetch_text(CSV_URL, timeout=15)
        reader = list(csv.reader(content.splitlines()))

        month_idx = day_idx = year_idx = title_idx = -1
        data_rows = []

        for i, row in enumerate(reader):
            row_upper = [str(c).upper().strip() for c in row]
            if "MONTH" in row_upper and "DAY" in row_upper:
                month_idx = row_upper.index("MONTH")
                day_idx = row_upper.index("DAY")
                if "YEAR" in row_upper:
                    year_idx = row_upper.index("YEAR")
                if "TITLE COPY" in row_upper:
                    title_idx = row_upper.index("TITLE COPY")
                elif "CAMPAIGN" in row_upper:
                    title_idx = row_upper.index("CAMPAIGN")
                data_rows = reader[i + 1 :]
                break

        print(f"[DEBUG] Sheet columns -> MONTH={month_idx}, DAY={day_idx}, YEAR={year_idx}, TITLE={title_idx}")

        if month_idx != -1 and day_idx != -1 and title_idx != -1:
            max_needed = max(idx for idx in (month_idx, day_idx, title_idx, year_idx) if idx >= 0)
            upcoming_candidates: list[tuple[datetime, str]] = []

            for row in data_rows:
                if len(row) <= max_needed:
                    continue
                month_val = row[month_idx].strip()
                day_val = row[day_idx].strip()
                title_val = row[title_idx].strip()
                year_val = row[year_idx].strip() if year_idx >= 0 else None

                if not month_val or not day_val or not title_val or title_val == "0":
                    continue

                parsed_date = _parse_sheet_date(day_val, month_val, year_val, today)
                if parsed_date and parsed_date >= start_of_today:
                    upcoming_candidates.append((parsed_date, title_val))

            print(f"[DEBUG] Upcoming candidates count: {len(upcoming_candidates)}")
            if upcoming_candidates:
                upcoming_candidates.sort(key=lambda item: item[0])
                next_date, next_title = upcoming_candidates[0]
                return UpcomingVideo(
                    title=next_title,
                    date_label=next_date.strftime("%b %d").upper(),
                    is_available=True,
                )

    except Exception as e:
        print(f"[DEBUG] Upcoming video CSV error: {e}")

    return fallback


def format_upcoming_row(upcoming: UpcomingVideo) -> str:
    safe_title = upcoming.title.replace("|", "\\|")
    if upcoming.is_available:
        return f"| **UPCOMING RELEASE** | *{safe_title}* (`{upcoming.date_label}`) | `SCHEDULED` |\n"
    return f"| **IN TEST BENCH** | {safe_title} | `NO SCHEDULED DROP` |\n"


def update_readme() -> None:
    abs_path = os.path.abspath(README_PATH)
    print(f"[DEBUG] Target README path: {abs_path}")

    if not os.path.exists(README_PATH):
        print(f"[ERROR] File not found at: {abs_path}")
        return

    latest_title, latest_link = get_latest_youtube_video()
    upcoming = get_upcoming_video()

    safe_latest_title = latest_title.replace("|", "\\|")
    upcoming_row = format_upcoming_row(upcoming)

    new_table_block = (
        f"\n\n"
        f"| Research Area | Hardware / Device under Test | Status |\n"
        f"| :--- | :--- | :--- |\n"
        f"| **LATEST REPORT** | [{safe_latest_title}]({latest_link}) | `PUBLISHED` |\n"
        f"{upcoming_row}"
    )

    with open(README_PATH, "r", encoding="utf-8") as f:
        original_content = f.read()

    if MARKER not in original_content:
        print(f"[ERROR] Marker '{MARKER}' not found in {abs_path}.")
        return

    base_content = original_content.split(MARKER)[0] + MARKER
    tip = (
        "\n\n> [!TIP] \n"
        "> Interested in the raw telemetry? Check the [/data](https://github.com/TrueSpecLab/telemetry-vault/tree/main/data) "
        "folder in the corresponding repository for the full .csv logs from these tests.\n\n"
    )
    final_output = base_content + new_table_block + tip
    final_output = final_output.strip() + "\n"

    if final_output == original_content:
        print("[INFO] Computed README content is identical to existing file; no byte changes needed.")
        return

    with open(README_PATH, "w", encoding="utf-8") as f:
        f.write(final_output)
    print("[SUCCESS] README.md updated with new content.")


if __name__ == "__main__":
    update_readme()
