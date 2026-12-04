import csv
from datetime import datetime
import json
import re
import urllib.request
import xml.etree.ElementTree as ET

# --- CONFIGURATION ---
CHANNEL_ID = "UChy7QRfWL2mDN8seUqjD8tw"
CSV_URL = "https://docs.google.com/spreadsheets/d/e/2PACX-1vTUahX8lrOmnF4JlJYKzuNVSnZZJAC8UoLhjKcmXRcy0MpRHbieAzLIAqoh9oEL1bgLYBVQuNVFsX1V/pub?gid=270845334&single=true&output=csv"
README_PATH = "README.md"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "en-US,en;q=0.9",
}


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
        title = title_el.text.strip()
        video_id = vid_el.text.strip()
        return title, f"https://www.youtube.com/watch?v={video_id}"

    return None


def _extract_yt_initial_data(html: str) -> dict | None:
    match = re.search(
        r"var ytInitialData\s*=\s*(\{.*?\});\s*</script>", html, re.DOTALL
    )
    if not match:
        match = re.search(
            r"ytInitialData\s*=\s*(\{.*?\});\s*</script>", html, re.DOTALL
        )
    if not match:
        return None
    return json.loads(match.group(1))


def _find_first_video_renderer(obj) -> tuple[str, str] | None:
    """Recursively find the first videoRenderer with both videoId and title."""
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


def _get_latest_from_videos_page(channel_id: str) -> tuple[str, str] | None:
    url = f"https://www.youtube.com/channel/{channel_id}/videos"
    html = _fetch_text(url)
    data = _extract_yt_initial_data(html)
    if not data:
        return None
    return _find_first_video_renderer(data)


def get_latest_youtube_video() -> tuple[str, str]:
    # 1. Try official RSS feed first
    try:
        rss_result = _get_latest_from_rss(CHANNEL_ID)
        if rss_result:
            print(f"[INFO] Latest video from RSS: {rss_result[0]} ({rss_result[1]})")
            return rss_result
    except Exception as e:
        print(f"[WARN] RSS fetch failed: {e}")

    # 2. Fallback to parsing ytInitialData on /videos
    try:
        page_result = _get_latest_from_videos_page(CHANNEL_ID)
        if page_result:
            print(f"[INFO] Latest video from /videos page: {page_result[0]} ({page_result[1]})")
            return page_result
    except Exception as e:
        print(f"[WARN] /videos page parse failed: {e}")

    print("[WARN] Using fallback latest video values.")
    return "Latest Lab Report", "https://youtube.com/@truespeclab"


def _parse_sheet_date(day_val: str, month_val: str, year_val: str | None, today: datetime) -> datetime | None:
    day_clean = day_val.strip()
    month_clean = month_val.strip()

    if year_val and year_val.strip().isdigit():
        year = int(year_val.strip())
    else:
        # Infer year around `today` if no explicit year column is present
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
        # If the date is more than 2 months in the past, assume next year
        if (today - probe).days > 60:
            year += 1
        return probe.replace(year=year)

    for fmt in ("%d %B %Y", "%d %b %Y"):
        try:
            return datetime.strptime(f"{day_clean} {month_clean} {year}", fmt)
        except ValueError:
            continue
    return None


def get_upcoming_video() -> tuple[str, str]:
    today = datetime.now()
    up_title, up_date = "System Telemetry", "TBD"

    try:
        content = _fetch_text(CSV_URL, timeout=15)
        reader = list(csv.reader(content.splitlines()))

        month_idx = -1
        day_idx = -1
        year_idx = -1
        title_idx = -1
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

        if month_idx != -1 and day_idx != -1 and title_idx != -1:
            needed_indices = [idx for idx in (month_idx, day_idx, title_idx, year_idx) if idx >= 0]
            max_needed = max(needed_indices)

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
                if parsed_date and parsed_date >= today.replace(hour=0, minute=0, second=0, microsecond=0):
                    upcoming_candidates.append((parsed_date, title_val))

            if upcoming_candidates:
                upcoming_candidates.sort(key=lambda item: item[0])
                next_date, next_title = upcoming_candidates[0]
                return next_title, next_date.strftime("%b %d").upper()

    except Exception as e:
        print(f"[DEBUG] Upcoming video CSV error: {e}")

    return up_title, up_date


def update_readme() -> None:
    latest_title, latest_link = get_latest_youtube_video()
    up_title, up_date = get_upcoming_video()

    # Escape pipe characters inside titles so Markdown table columns don't break
    safe_latest_title = latest_title.replace("|", "\\|")
    safe_up_title = up_title.replace("|", "\\|")

    new_table_block = (
        f"\n"
        f"| Research Area | Hardware / Device under Test | Status |\n"
        f"| :--- | :--- | :--- |\n"
        f"| **LATEST REPORT** | [{safe_latest_title}]({latest_link}) | `PUBLISHED` |\n"
        f"| **IN TEST BENCH** | {safe_up_title} | `TARGET: {up_date}` |\n"
    )

    with open(README_PATH, "r", encoding="utf-8") as f:
        content = f.read()

    marker = "### 🔬 Current Research Focus"

    if marker in content:
        base_content = content.split(marker)[0] + marker
        tip = (
            "\n\n> [!TIP] \n"
            "> Interested in the raw telemetry? Check the [/data](https://github.com/TrueSpecLab/telemetry-vault/tree/main/data) "
            "folder in the corresponding repository for the full .csv logs from these tests.\n\n"
        )
        final_output = base_content + new_table_block + tip

        with open(README_PATH, "w", encoding="utf-8") as f:
            f.write(final_output.strip() + "\n")
        print("[SUCCESS] README.md updated.")
    else:
        print(f"CRITICAL ERROR: Marker '{marker}' not found. README was not modified.")


if __name__ == "__main__":
    update_readme()
