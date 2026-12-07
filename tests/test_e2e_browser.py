"""Click through every feature of the RUNNING app in a real browser (Playwright). Skipped when no stack or no browser is available.

    docker compose up -d                       # or the local services
    python -m pytest tests/test_e2e_browser.py -v
    STACK_URL=http://127.0.0.1:8080  STACK_API_KEY=...   (the key defaults to API_KEYS in .env)
    E2E_HEADED=1 shows the browser.

One browser session runs the tests in order, like a person would. The chat test waits for the language model, which can take a minute.
"""
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BASE = os.environ.get("STACK_URL", "http://127.0.0.1:8080").rstrip("/")


def _key():
    if os.environ.get("STACK_API_KEY"):
        return os.environ["STACK_API_KEY"]
    env = ROOT / ".env"
    if env.exists():
        m = re.search(r"(?m)^API_KEYS=([^,\r\n]+)", env.read_text(encoding="utf-8"))
        if m:
            return m.group(1).strip()
    return ""


def _reachable():
    try:
        urllib.request.urlopen(BASE + "/health", timeout=3)
        return True
    except (urllib.error.URLError, OSError):
        return False


sync_api = pytest.importorskip("playwright.sync_api", reason="playwright is not installed")
pytestmark = [pytest.mark.skipif(not _reachable(), reason=f"no stack answering at {BASE}"), pytest.mark.e2e]

CV_AWA = ("Awa Diallo\nawa@example.com\n+237 677 12 34 56\n\nEXPERIENCE PROFESSIONNELLE\nDeveloppeur Python - Societe Alpha\nMars 2019 - Present\n"
          "Python, Flask, PostgreSQL, Docker, Git.\n\nFORMATION\nLicence en informatique\n\nCOMPETENCES\nPython, Flask, Docker, Git\n\nLANGUES\nFrancais, Anglais")
CV_JEAN = ("Jean Kamga\njean@mail.cm\n\nEXPERIENCE\nTechnicien - Agence Orion\n2022 - 2023\nExcel, support.\n\nFORMATION\nBaccalaureat\n\n"
           "COMPETENCES\nExcel, Communication\n\nLANGUES\nFrancais")


@pytest.fixture(scope="module")
def browser_page():
    with sync_api.sync_playwright() as p:
        browser = None
        for kw in ({"channel": "msedge"}, {"channel": "chrome"}, {}):
            try:
                browser = p.chromium.launch(headless=not os.environ.get("E2E_HEADED"), args=["--ignore-gpu-blocklist", "--enable-unsafe-swiftshader"], **kw)
                break
            except Exception:
                continue
        if browser is None:
            pytest.skip("no usable Chromium/Edge/Chrome browser")
        ctx = browser.new_context(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        key = _key()
        if key:
            ctx.add_init_script(f"localStorage.setItem('cn_api_key', {key!r})")
        page = ctx.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        def capture_console_error(message):
            if message.type != "error" or "Failed to load resource" in message.text:
                return
            # MapLibre aborts superseded style requests during rapid 3D/satellite/map switches.
            if "AbortError: signal is aborted without reason" not in message.text:
                page.errors.append("console: " + message.text)
        page.on("console", capture_console_error)
        page.goto(BASE + "/")
        page.wait_for_selector("#open-settings", timeout=30000)
        page.wait_for_function("location.hash === '#chat' || location.hash === '#trip'", timeout=120000)
        page.wait_for_function("document.querySelector('#status-chip span:last-child').textContent !== 'Checking…'", timeout=30000)
        yield page
        browser.close()


def same_row(boxes, tol=3):
    """True when all boxes share the same horizontal line (compare centres: buttons differ by a pixel or two in height)."""
    centres = [b["y"] + b["height"] / 2 for b in boxes]
    return max(centres) - min(centres) <= tol


def panel(page, name):
    page.click(f"[data-panel={name}]")
    page.wait_for_selector(f"#panel-{name}", state="visible")


def pick(page, root, text):
    """Type in a search box and choose the first suggestion."""
    box = page.locator(f"{root} input")
    box.click()
    box.fill(text)
    page.wait_for_selector(f"{root} .combo-list li", timeout=10000)
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)


# ------------------------------------------------------------------ shell
def test_page_loads_with_every_section_and_a_healthy_status(browser_page):
    page = browser_page
    names = page.locator(".tab").all_inner_texts()
    assert [n.strip() for n in names] == ["Assistant", "Career", "Recruiter", "Trips", "Health", "Queue", "Models"]
    page.wait_for_function("document.querySelector('#status-chip span:last-child').textContent !== 'Checking…'", timeout=15000)
    assert "Unreachable" not in page.inner_text("#status-chip")
    assert page.locator(".mark img").get_attribute("src").endswith("logo-128.png")


def test_dialogs_put_all_buttons_in_one_row_with_close_on_the_right(browser_page):
    page = browser_page
    page.click("#open-settings")
    page.wait_for_selector("#dlg[open]")
    boxes = [b.bounding_box() for b in page.locator("#dlg-foot button").all()]
    assert len(boxes) == 3 and same_row(boxes), boxes          # Save, Remove key, Close
    assert boxes[-1]["x"] > boxes[0]["x"] + 200 and page.locator("#dlg-foot button").last.inner_text() == "Close"
    page.click("#dlg-close")
    page.click("#open-help")
    assert "Help & support" in page.inner_text("#dlg-body")
    page.keyboard.press("Escape")


# ------------------------------------------------------------------ assistant
def test_assistant_answers_a_route_question_with_verified_numbers(browser_page):
    page = browser_page
    panel(page, "chat")
    page.fill("#chat-input", "Fastest way from Douala to Yaounde at 8am")
    page.keyboard.press("Enter")
    page.wait_for_function("(() => { const m = document.querySelectorAll('#chat-log .msg.bot'); return m.length > 1 && !m[m.length-1].innerText.includes('Thinking'); })()", timeout=240000)
    last = page.locator("#chat-log .msg.bot").last.inner_text()
    assert "Douala" in last or "Yaound" in last, last
    assert page.locator("#chat-log .msg.bot").last.locator("svg.map").count() == 1          # the journey is drawn from the tool result
    if "Answered by" in last:                                                              # a language model answered: its numbers are checked
        assert page.locator("#chat-log .verified").count() == 1


def test_assistant_forget_asks_first(browser_page):
    page = browser_page
    page.click("#chat-forget")
    assert "Forget this conversation?" in page.inner_text("#dlg-body")
    page.click("#dlg-foot >> text=Keep conversation")
    assert page.locator("#chat-log .msg.user").count() >= 1
    page.click("#chat-forget")
    page.click("#dlg-foot >> text=Forget conversation")
    page.wait_for_function("document.querySelectorAll('#chat-log .msg.user').length === 0")


# ------------------------------------------------------------------ career
def test_career_reads_a_cv_and_all_tabs_work(browser_page):
    page = browser_page
    panel(page, "career")
    page.fill("#career-paste", CV_AWA)
    page.click("#career-go")
    page.wait_for_selector("#career-result .chip", timeout=30000)
    text = page.inner_text("#career-result")
    assert "Python" in text and "Docker" in text and "Here is what your CV tells us" in text
    for tab, expect in (("skills", "Skills you already have"), ("path", "weeks"), ("plan", "weeks"), ("match", "opportunities")):
        page.click(f"#career-tabs [data-tab={tab}]")
        page.wait_for_function(f"document.querySelector('#career-result').innerText.includes({expect!r})", timeout=30000)


# ------------------------------------------------------------------ recruiter
def test_recruiter_ranks_corrects_exports_and_logs(browser_page):
    page = browser_page
    panel(page, "recruiter")
    for chip in ("Python", "Docker"):
        page.locator("#rec-must .chip", has_text=chip).first.click()
    for cv in (CV_AWA, CV_JEAN):
        page.fill("#rec-paste", cv)
        page.click("#rec-add")
    assert "2 CVs added" in page.inner_text("#rec-list")
    page.click("#rec-form button.primary")
    page.wait_for_selector(".rank-table tbody tr.row-main", timeout=30000)
    rows = page.locator(".rank-table tbody tr.row-main")
    assert rows.count() == 2
    assert "Awa" in rows.nth(0).inner_text() and re.search(r"\d+%", rows.nth(0).inner_text())
    assert float(re.search(r"(\d+)%", rows.nth(0).inner_text()).group(1)) > float(re.search(r"(\d+)%", rows.nth(1).inner_text()).group(1))
    # open the reasons, correct and validate
    rows.nth(1).locator("button", has_text="Details").click()
    page.locator(".rank-detail button:visible", has_text="Validate").first.click()
    page.wait_for_selector("text=Corrections validated")
    # exports
    for label, ext in (("↓ PDF", ".pdf"), ("↓ CSV", ".csv")):
        with page.expect_download(timeout=30000) as dl:
            page.locator("button", has_text=label).click()
        assert dl.value.suggested_filename.endswith(ext)
    page.locator("button", has_text="Access log").click()
    page.wait_for_selector("#dlg[open] table")
    assert "ranked" in page.inner_text("#dlg-body").lower()
    page.keyboard.press("Escape")


# ------------------------------------------------------------------ trips
def test_trips_journey_across_the_country_with_map_and_night_warning(browser_page):
    page = browser_page
    panel(page, "trip")
    page.wait_for_selector("#trip-map canvas", timeout=30000)
    assert page.locator(".gm-marker").count() >= 12
    pick(page, "#trip-from", "Yaoundé")
    pick(page, "#trip-to", "Maroua")
    page.click("#trip-form button.primary")
    page.wait_for_selector("#trip-result .headline", timeout=30000)
    text = page.inner_text("#trip-result")
    assert "Maroua" in text and "Night driving" in text and re.search(r"\d{3,4}(\.\d)? km", text)
    page.wait_for_function("document.querySelector('#map-note').textContent.includes('Route follows')")
    for style in ("3d", "satellite", "map"):
        page.click(f"[data-style='{style}']")
        page.wait_for_timeout(600)


def test_trips_best_time_stops_and_nearest_hospital(browser_page):
    page = browser_page
    pick(page, "#trip-from", "Yaoundé")
    pick(page, "#trip-to", "Douala")
    page.click("#trip-departure-btn")
    page.wait_for_selector("#trip-result svg.chart", timeout=30000)
    assert "best time to leave" in page.inner_text("#trip-result")
    page.click("#trip-addstop")
    for town in ("Kribi", "Bafoussam"):
        pick(page, "#trip-stop-pick", town)
    assert page.locator("#trip-stops .chip").count() == 2
    page.check("#trip-round")
    page.click("#trip-plan-btn")
    page.wait_for_selector("#trip-result ol.steps", timeout=60000)
    assert re.search(r"less than your order|already the best", page.inner_text("#trip-result"))
    pick(page, "#trip-from", "Garoua")
    page.click("#trip-hospital")
    page.wait_for_selector("text=NEAREST HEALTH FACILITY", timeout=30000)


def test_trips_unknown_input_is_explained_not_a_crash(browser_page):
    page = browser_page
    page.fill("#trip-to input", "zzzzqqqq")
    page.wait_for_timeout(500)
    page.click("#trip-form button.primary")
    page.wait_for_selector("#trip-result [role=alert]")
    assert "suggestions" in page.inner_text("#trip-result")


def test_explore_places_and_the_place_dialog(browser_page):
    page = browser_page
    pick(page, "#explore-city", "Douala")
    page.locator("#explore-cats button", has_text="Hotels").click()
    page.wait_for_function("document.querySelectorAll('#explore-list .place-card').length > 0", timeout=15000)
    page.locator("#explore-list .place-card").first.click()
    page.wait_for_selector("#dlg[open] h3")
    buttons = page.locator("#dlg-foot > *")
    assert buttons.all_inner_texts()[0] == "Go here" and buttons.all_inner_texts()[-1] == "Close"
    assert same_row([b.bounding_box() for b in buttons.all()])
    page.click("#dlg-foot >> text=Go here")
    assert "Douala" in page.input_value("#trip-to input")


def test_map_filters_places_and_tracks_location_only_with_permission(browser_page):
    page = browser_page
    panel(page, "trip")
    pick(page, "#explore-city", "Douala")
    page.check("#map-places")
    page.wait_for_function("document.querySelectorAll('#trip-map .gm-place').length > 0", timeout=30000)
    assert "Showing" in page.inner_text("#map-place-status")
    first_place = page.locator("#trip-map .gm-place").first
    assert first_place.get_attribute("role") == "button"
    first_place.click()
    page.wait_for_selector("#dlg[open] h3", timeout=15000)
    assert page.locator("#dlg-body h3").inner_text()
    page.keyboard.press("Escape")

    page.context.grant_permissions(["geolocation"], origin=BASE)
    page.context.set_geolocation({"latitude": 4.05, "longitude": 9.7, "accuracy": 35})
    page.click("#map-locate")
    page.wait_for_selector("#trip-map .gm-user", timeout=20000)
    page.wait_for_function("document.querySelector('#map-location-status')?.innerText.includes('accuracy about 35 m')", timeout=20000)
    assert "accuracy about 35 m" in page.inner_text("#map-location-status")
    center = page.evaluate("window.__gm.getCenter().toArray()")
    assert abs(center[0] - 9.7) < 0.1 and abs(center[1] - 4.05) < 0.1, center
    page.click("#map-locate")
    page.wait_for_function("document.querySelectorAll('#trip-map .gm-user').length === 0")
    assert "not saved or sent" in page.inner_text("#map-location-status")
    page.context.clear_permissions()


def test_itineraries_create_edit_add_place_recommend_share_and_revoke(browser_page):
    page = browser_page
    page.evaluate("localStorage.setItem('cn_profile', 'e2e' + Date.now().toString(36) + Math.random().toString(36).slice(2))")
    panel(page, "trip")
    page.click("#trips-tabs [data-tt=itins]")
    page.click("#itin-new")
    page.fill("#itin-editor input[aria-label=Title]", "E2E Cameroon itinerary")
    page.fill("#itin-editor textarea[aria-label=Description]", "A browser test itinerary")
    pick(page, "#itin-editor .combo", "Yaoundé")
    pick(page, "#itin-editor .combo", "Douala")
    page.locator("#itin-editor .ed-day input").nth(1).fill("2")
    page.locator("#itin-editor input[aria-label='Note for Douala']").fill("Book the coach")
    page.locator("#itin-editor button", has_text="Create itinerary").click()
    itinerary = page.locator(".itin[data-id]")
    page.wait_for_function("document.querySelector('.itin[data-id] .tl-day') !== null", timeout=30000)
    assert "Day 2" in itinerary.inner_text() and "Book the coach" in itinerary.inner_text()
    assert "Douala" in itinerary.inner_text()

    itinerary.locator("button", has_text="Edit").click()
    page.fill("#itin-editor input[aria-label=Title]", "Edited Cameroon itinerary")
    page.locator("#itin-editor input[aria-label='Note for Douala']").fill("Reserve the coach")
    page.locator("#itin-editor button", has_text="Save changes").click()
    page.wait_for_function("document.querySelector('.itin[data-id]')?.innerText.includes('Reserve the coach')", timeout=30000)
    itinerary = page.locator(".itin[data-id]")

    itinerary.locator("button", has_text="Best order of stops").click()
    page.wait_for_function("document.querySelector('.itin[data-id]')?.innerText.includes('Best order')", timeout=30000)
    itinerary.locator("button", has_text="Copy as text").click()
    page.wait_for_selector("#dlg[open]")
    assert "clipboard" in page.inner_text("#dlg-body").lower()
    page.keyboard.press("Escape")

    page.click("#trips-tabs [data-tt=foryou]")
    page.wait_for_function("document.querySelectorAll('#fy-list .fy-card').length > 0", timeout=15000)
    page.locator("#fy-list .fy-card").first.click()
    page.wait_for_selector("#dlg[open]")
    page.locator("#dlg button", has_text="Add to itinerary").click()
    page.wait_for_selector("#dlg[open] #dlg-body button")
    page.locator("#dlg-body button", has_text="Edited Cameroon itinerary").click()
    page.wait_for_function("document.querySelector('.itin[data-id]')?.innerText.includes('3 stops')", timeout=30000)

    page.click("#trips-tabs [data-tt=itins]")
    itinerary = page.locator(".itin[data-id]")
    itinerary.locator("button", has_text="Share").click()
    page.locator("#dlg-foot button", has_text="Create link").click()
    link = page.locator("#dlg-body input[aria-label='Share link']").input_value()
    assert link.startswith(BASE + "/#shared=")
    shared_page = page.context.new_page()
    shared_page.goto(link)
    shared_page.wait_for_function("document.querySelector('#itin-list')?.innerText.includes('read-only view')", timeout=30000)
    shared = shared_page.locator("#itin-list")
    assert "Edited Cameroon itinerary" in shared.inner_text()
    assert shared.locator("button", has_text="Edit").count() == 0
    assert shared.locator("button", has_text="Delete").count() == 0
    shared_page.close()

    page.reload()
    page.wait_for_function("document.querySelector('#panel-trip')?.hidden === false", timeout=120000)
    page.wait_for_function("document.querySelector('#status-chip span:last-child').textContent !== 'Checking…'", timeout=30000)
    panel(page, "trip")
    page.click("#trips-tabs [data-tt=itins]")
    page.wait_for_function("document.querySelector('.itin[data-id]')?.innerText.includes('Edited Cameroon itinerary')", timeout=30000)
    itinerary = page.locator(".itin[data-id]")
    itinerary.locator("button", has_text="View").click()
    itinerary.locator("button", has_text="Sharing").wait_for(state="visible", timeout=30000)
    itinerary.locator("button", has_text="Sharing").click()
    page.locator("#dlg-foot button", has_text="Stop sharing").click()
    page.wait_for_function("document.querySelector('#dlg-body')?.innerText.includes('Create a read-only link')", timeout=30000)
    assert "Create a read-only link" in page.inner_text("#dlg-body")
    page.keyboard.press("Escape")
    itinerary.locator("button", has_text="Delete").click()
    page.locator("#dlg-foot button", has_text="Delete itinerary").click()
    page.wait_for_function("document.querySelectorAll('.itin[data-id]').length === 0", timeout=30000)


# ------------------------------------------------------------------ health
def test_health_guidance_and_the_emergency_banner(browser_page):
    page = browser_page
    panel(page, "health")
    assert page.locator("#health-symptoms .chip").count() >= 12                    # nothing is hidden behind a scroll box
    for s in ("Fever", "Cough"):
        page.locator("#health-symptoms .chip", has_text=s).click()
    page.click("#health-form button.primary")
    page.wait_for_selector("#health-result .level", timeout=30000)
    assert "Educational" in page.inner_text("#panel-health") or "not medical advice" in page.inner_text("#panel-health").lower()
    page.locator("#health-red .chip").first.click()
    page.wait_for_selector("#health-live .emergency")
    assert "Seek emergency care now" in page.inner_text("#health-live")
    page.locator("#health-red .chip").first.click()
    assert page.locator("#health-live .emergency").count() == 0


# ------------------------------------------------------------------ queue
def test_queue_best_counter_schedule_and_tuning(browser_page):
    page = browser_page
    panel(page, "queue")
    page.click("#queue-form button.primary")
    page.wait_for_selector("#queue-result .summary-dark", timeout=30000)
    assert re.search(r"COUNTER 0\d", page.inner_text("#queue-result"))
    page.click("#queue-schedule-btn")
    page.wait_for_function("document.querySelector('#queue-result').innerText.includes('improvement')", timeout=60000)
    page.click("#queue-tune-btn")
    page.wait_for_function("document.querySelector('#queue-result').innerText.includes('unseen')", timeout=120000)


# ------------------------------------------------------------------ models
def test_models_cards_and_filters(browser_page):
    page = browser_page
    panel(page, "models")
    page.wait_for_selector("#models-list .mcard", timeout=30000)
    assert page.locator("#models-list .mcard").count() == 6
    page.locator("#models-filters button", has_text="Career & recruiting").click()
    assert page.locator("#models-list .mcard").count() == 2
    page.fill("#models-search", "traffic")
    page.locator("#models-filters button", has_text="All models").click()
    assert page.locator("#models-list .mcard").count() == 1


# ------------------------------------------------------------------ the whole session
def test_no_script_errors_happened_during_the_whole_session(browser_page):
    assert browser_page.errors == [], browser_page.errors
