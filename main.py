        )
    try:
        worksheet.set_basic_filter()
    except Exception as exc:
        print(f"Could not apply filter to {worksheet.title}: {exc}")


def update_google_sheet(tenders):
    client = get_google_client()
    spreadsheet = client.open_by_key(SPREADSHEET_ID)

    # Write the consolidated sheet first. Legacy tabs are removed only after
    # the new sheet has been populated successfully.
    all_ws = ensure_worksheet(spreadsheet, "All Tenders")
    replace_sheet_contents(all_ws, tenders)

    for legacy_title in ("Active Tenders", "Extended Tenders"):
        try:
            legacy_ws = spreadsheet.worksheet(legacy_title)
            spreadsheet.del_worksheet(legacy_ws)
            print(f"Removed legacy worksheet: {legacy_title}")
        except gspread.WorksheetNotFound:
            pass
        except Exception as exc:
            print(f"Could not remove legacy worksheet {legacy_title}: {exc}")

    return spreadsheet.url


def send_telegram(message):
    if not BOT_TOKEN or not CHAT_ID:
        print("Telegram secrets not configured; skipping Telegram message.")
        return

    response = requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        json={
            "chat_id": CHAT_ID,
            "text": message,
            "disable_web_page_preview": True,
        },
        timeout=30,
    )
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {str(result)[:500]}")


def main():
    now = datetime.now(BAGHDAD)
    now_text = now.strftime("%Y-%m-%d %H:%M:%S")
    print("Starting Iraq tender API monitor.")
    print("Baghdad time:", now.isoformat())
    print("API:", API_URL)

    records = fetch_all_tenders()
    if not records:
        raise RuntimeError("ITP API returned zero tender records; refusing to clear Sheets.")

    translations = load_json(TRANSLATION_FILE)
    previous = load_json(STATE_FILE)

    tenders, excluded = classify_records(records, translations, now_text)
    active_count = sum(1 for item in tenders if item["extension_count"] == 0)
    extended_count = len(tenders) - active_count

    # Persist translations before the Google Sheets operation.
    save_json(TRANSLATION_FILE, translations)

    sheet_url = update_google_sheet(tenders)

    current_state = {}
    new_count = 0
    changed_count = 0
    for tender in tenders:
        key = tender["id"]
        compact = {
            "version_id": tender["version_id"],
            "deadline": tender["deadline"],
            "status": tender["status_raw"],
            "extension_count": tender["extension_count"],
            "number": tender["number"],
            "title": tender["title"],
        }
        old = previous.get(key)
        if old is None:
            new_count += 1
        elif old != compact:
            changed_count += 1
        current_state[key] = compact

    save_json(STATE_FILE, current_state)

    message = "\n".join([
        "🇮🇶 به‌روزرسانی مناقصات دولتی عراق انجام شد.",
        f"زمان بغداد: {now:%Y-%m-%d %H:%M}",
        f"مناقصات فعال: {active_count}",
        f"مناقصات تمدیدشده: {extended_count}",
        f"نیازمند بررسی دسته‌بندی: {sum(1 for item in tenders if item['category'] == 'نیازمند بررسی')}",
        f"موارد جدید: {new_count}",
        f"موارد دارای تغییر: {changed_count}",
        "",
        "موارد حذف‌شده از جدول:",
        f"لغوشده: {excluded['Canceled']}",
        f"بسته‌شده: {excluded['Closed']}",
        f"واگذارشده: {excluded['Awarded']}",
        f"منتشرشده با مهلت گذشته: {excluded['ExpiredPublished']}",
        "",
        "Google Sheets:",
        sheet_url,
    ])
    send_telegram(message)

    print(
        f"Completed. Active={active_count}, Extended={extended_count}, "
        f"Excluded={sum(excluded.values())}"
    )


if __name__ == "__main__":
    main()
