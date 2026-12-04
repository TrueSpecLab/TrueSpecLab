from dataclasses import dataclass


@dataclass
class UpcomingVideo:
    title: str
    date_label: str
    is_available: bool


def get_upcoming_video() -> UpcomingVideo:
    today = datetime.now()
    fallback = UpcomingVideo(
        title="System Telemetry",
        date_label="TBD",
        is_available=False,
    )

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
            start_of_today = today.replace(hour=0, minute=0, second=0, microsecond=0)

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
        # Distinct display when an upcoming video is scheduled/available
        return (
            f"| **UPCOMING RELEASE** | *{safe_title}* (`{upcoming.date_label}`) | `SCHEDULED` |\n"
        )

    # Distinct display when no upcoming video is scheduled
    return (
        f"| **IN TEST BENCH** | {safe_title} | `NO SCHEDULED DROP` |\n"
    )


def update_readme() -> None:
    latest_title, latest_link = get_latest_youtube_video()
    upcoming = get_upcoming_video()

    safe_latest_title = latest_title.replace("|", "\\|")
    upcoming_row = format_upcoming_row(upcoming)

    new_table_block = (
        f"\n"
        f"| Research Area | Hardware / Device under Test | Status |\n"
        f"| :--- | :--- | :--- |\n"
        f"| **LATEST REPORT** | [{safe_latest_title}]({latest_link}) | `PUBLISHED` |\n"
        f"{upcoming_row}"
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
