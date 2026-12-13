"""Browser-level cache-only downloads for complete game and competition scopes."""
from __future__ import annotations

from dataclasses import replace
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from urllib.parse import urlparse
import zipfile

import pytest
from playwright.sync_api import Locator, Page, Route, expect

import holdet_lib as holdet
from holdet_lib.refresh_runs import exclusive_data_operation

from .conftest import UiServer


def _files(root: Path) -> dict[str, str]:
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for folder in (root / "config", root / "data") if folder.exists()
        for path in folder.rglob("*") if path.is_file()
    }


def _download(page: Page) -> dict:
    page.get_by_role("button", name="Download JSON", exact=True).click()
    with page.expect_download(timeout=20_000) as info:
        page.get_by_role("button", name="Download samlet JSON", exact=True).click()
    return json.loads(Path(info.value.path()).read_text(encoding="utf-8"))


def _block_external_requests(page: Page) -> list[str]:
    unexpected: list[str] = []

    def stop_remote(route: Route) -> None:
        request = route.request
        target = urlparse(request.url)
        if target.scheme in {"http", "https"} and target.hostname not in {"127.0.0.1", "localhost", "::1"}:
            static_icon = (
                target.hostname == "fonts.gstatic.com"
                and target.path.startswith("/s/i/short-term/release/materialsymbolsrounded/")
                and target.path.endswith(".svg")
                and not target.query
            )
            if not static_icon:
                unexpected.append(request.url)
            route.abort()
        else:
            route.continue_()

    page.context.route("**/*", stop_remote)
    return unexpected


@pytest.mark.ui
def test_open_pages_follow_shared_data_lease(page: Page, ui_server: UiServer) -> None:
    _block_external_requests(page)
    settings = page.context.new_page()
    page.goto(ui_server.base_url, wait_until="domcontentloaded")
    settings.goto(ui_server.base_url + "/settings", wait_until="domcontentloaded")
    update = page.get_by_role("button", name="Opdater alle", exact=True)
    tools = settings.get_by_role("button", name="Gem værktøjer", exact=True)
    expect(update).to_be_enabled(timeout=20_000)
    expect(tools).to_be_enabled(timeout=20_000)

    paths = holdet.resolve_paths(
        overrides=holdet.PathOverrides(data_root=ui_server.data_root), environ={}
    )
    with exclusive_data_operation(paths.data_dir):
        expect(update).to_be_disabled(timeout=10_000)
        expect(tools).to_have_count(0, timeout=10_000)
    expect(update).to_be_enabled(timeout=10_000)
    expect(tools).to_be_enabled(timeout=10_000)
    settings.close()


@pytest.mark.ui
def test_archive_card_opens_named_game_without_reloading(page: Page, ui_server: UiServer) -> None:
    page.goto(ui_server.base_url + "/archive", wait_until="domcontentloaded")
    card = page.get_by_role("button", name=re.compile(r"Arkivspil.*Åbn arkivspillet", re.I))
    expect(card).to_be_visible(timeout=20_000)
    document_start = page.evaluate("performance.timeOrigin")
    card.hover()
    assert card.evaluate(
        """button => {
            const style = getComputedStyle(button);
            return style.transform === 'none' &&
                style.transitionDuration.split(',').every(value => parseFloat(value) === 0);
        }"""
    ), "Hovering the archive card should respect the reduced-motion preference"
    card.focus()
    expect(card).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Arkivspil", exact=True)).to_be_visible(timeout=20_000)
    assert page.evaluate("performance.timeOrigin") == document_start


@pytest.mark.ui
def test_home_game_picker_supports_keyboard_in_current_tab(page: Page, ui_server: UiServer) -> None:
    page.set_viewport_size({"width": 1920, "height": 910})
    page.goto(ui_server.base_url + "/", wait_until="domcontentloaded")
    page.bring_to_front()
    picker = page.get_by_role("combobox", name="Åbn spil")
    expect(picker).to_be_visible(timeout=20_000)
    document_start = page.evaluate("performance.timeOrigin")
    picker.focus()
    expect(picker).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(page.get_by_role("option", name="Super Manager", exact=True)).to_be_visible()
    page.keyboard.type("Super Manager")
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Super Manager", exact=True)).to_be_visible(timeout=20_000)
    assert page.evaluate("performance.timeOrigin") == document_start


@pytest.mark.ui
@pytest.mark.parametrize("width", (375, 1366))
def test_clubhouse_game_rows_open_without_reload(page: Page, ui_server: UiServer, width: int) -> None:
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(ui_server.base_url + "/", wait_until="domcontentloaded")
    game = page.get_by_role("button", name="Åbn Golf Manager", exact=True)
    expect(game).to_be_visible(timeout=20_000)
    assert page.locator("[data-testid=stMain]").evaluate("node => node.scrollWidth <= node.clientWidth + 1")
    origin = page.evaluate("performance.timeOrigin")
    box = game.bounding_box()
    assert box and box["width"] > width * 0.8 and box["height"] >= 44
    if width == 375:
        game.click()
    else:
        game.focus()
        page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name="Golf Manager", exact=True)).to_be_visible(timeout=20_000)
    assert page.evaluate("performance.timeOrigin") == origin


def _open_detailed_table(page: Page, ui_server: UiServer) -> Locator:
    page.set_viewport_size({"width": 1920, "height": 910})
    page.goto(ui_server.base_url + "/", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Mine managerspil", exact=True)).to_be_visible(timeout=20_000)
    page.get_by_text("Detaljeret tabel", exact=True).click(timeout=20_000)
    grid = page.locator("[data-testid='stDataFrame']").first
    expect(grid).to_be_visible(timeout=20_000)
    canvas = grid.locator("canvas[data-testid='data-grid-canvas']")
    expect(canvas).to_be_visible()
    # The first layout of the expander can precede the canvas resize.
    page.get_by_test_id("stStatusWidget").wait_for(state="detached", timeout=20_000)
    page.wait_for_function("""() =>
        document.querySelector("canvas[data-testid='data-grid-canvas']")?.clientHeight > 450
    """)
    canvas.evaluate('node => node.scrollIntoView({block: "center", behavior: "instant"})')
    expect(canvas).to_be_in_viewport(ratio=0.998)
    return canvas


@pytest.mark.ui
def test_home_game_grid_opens_selected_game(page: Page, ui_server: UiServer) -> None:
    canvas = _open_detailed_table(page, ui_server)
    bounds = canvas.bounding_box()
    assert bounds is not None
    # Scroll positions are rounded to device pixels, canvas bounds can be fractional.
    assert 0 <= bounds["y"] and bounds["y"] + bounds["height"] <= 910 + 1
    page.mouse.click(bounds["x"] + 100, bounds["y"] + 60)
    expect(page.get_by_role("heading", name="Golf Manager", exact=True)).to_be_visible(timeout=20_000)


@pytest.mark.ui
def test_home_game_grid_keeps_correct_identity_after_sort(page: Page, ui_server: UiServer) -> None:
    canvas = _open_detailed_table(page, ui_server)
    # Each sort redraws the grid. Resolve positions again after the next paint.
    for offset in (18, 18, 60):
        bounds = canvas.bounding_box()
        assert bounds is not None
        page.mouse.click(bounds["x"] + 100, bounds["y"] + offset)
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
    expect(page.get_by_role("heading", name="Tourspillet 2026", exact=True)).to_be_visible(timeout=20_000)


@pytest.mark.ui
def test_home_comparison_table_reflows_without_document_overflow(page: Page, ui_server: UiServer) -> None:
    page.set_viewport_size({"width": 375, "height": 900})
    page.goto(ui_server.base_url + "/", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="Mine managerspil", exact=True)).to_be_visible(timeout=20_000)
    page.get_by_text("Detaljeret tabel", exact=True).click(timeout=20_000)
    grid = page.locator("[data-testid='stDataFrame']").first
    expect(grid).to_be_visible(timeout=20_000)
    assert page.evaluate(
        "document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
    )
    expect(grid.get_by_role("region", name=re.compile("Aktive managerspil"))).to_be_visible()


@pytest.mark.ui
def test_downloads_include_full_catalog_and_only_scope_teams_without_writes_or_data_fetches(
    page: Page, ui_server: UiServer,
) -> None:
    page.set_viewport_size({"width": 1920, "height": 910})
    remote = _block_external_requests(page)
    before = _files(ui_server.data_root)
    page.goto(ui_server.base_url + "/game?locale=da&game=tour-de-france-2026&section=players", wait_until="domcontentloaded")
    expect(page.get_by_text("60 af 60 spillere", exact=False)).to_be_visible(timeout=20_000)
    search = page.get_by_role("textbox", name="Søg spillere")
    search.fill("Spiller 01")
    search.press("Enter")
    expect(page.get_by_text("1 af 60 spillere", exact=False)).to_be_visible(timeout=20_000)
    game = _download(page)
    assert game["scope"]["type"] == "game"
    assert len(game["players"]["current"]["entries"]) == 60
    assert {team["id"] for team in game["teams"]} == set(range(701, 709))
    assert {group["id"] for group in game["competitions"]} == {"ui-testliga", "ui-testcup"}

    page.goto(ui_server.base_url + "/group?group=ui-testcup", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="UI Testcup", exact=True)).to_be_visible(timeout=20_000)
    competition = _download(page)
    assert competition["scope"]["type"] == "competition"
    assert competition["scope"]["competition_id"] == "ui-testcup"
    assert len(competition["players"]["current"]["entries"]) == 60
    assert {team["id"] for team in competition["teams"]} == set(range(701, 705))
    assert [group["id"] for group in competition["competitions"]] == ["ui-testcup"]
    assert _files(ui_server.data_root) == before
    assert not (ui_server.data_root / "remote-attempts.log").exists()
    assert remote == []


@pytest.mark.ui
def test_default_startup_and_navigation_do_not_attempt_telemetry(page: Page, ui_server: UiServer) -> None:
    remote = _block_external_requests(page)
    page.goto(ui_server.base_url + "/", wait_until="domcontentloaded")
    picker = page.get_by_role("combobox", name="Åbn spil")
    expect(picker).to_be_visible(timeout=20_000)
    picker.click()
    first = page.get_by_role("option").first
    title = first.inner_text().strip()
    first.click()
    expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible(timeout=20_000)
    assert remote == []
    assert not (ui_server.data_root / "remote-attempts.log").exists()


@pytest.mark.ui
def test_support_download_requires_preparation_for_current_privacy_profile(page: Page, ui_server: UiServer) -> None:
    page.set_viewport_size({"width": 1920, "height": 1080})
    remote = _block_external_requests(page)
    before = _files(ui_server.data_root)
    page.goto(ui_server.base_url + "/data?section=exports", wait_until="domcontentloaded")
    prepare_report = page.get_by_role("button", name="Forbered managerspilrapport", exact=True)
    expect(prepare_report).to_be_visible(timeout=20_000)
    prepare_report.click()
    prepare_support = page.get_by_role("button", name="Forbered supportpakke", exact=True)
    expect(prepare_support).to_be_visible()
    prepare_support.click()
    download = page.get_by_role("button", name="Download supportpakke", exact=True)

    def read_support():
        with page.expect_download(timeout=20_000) as event:
            download.click()
        assert event.value.suggested_filename == "holdet-support.zip"
        content = Path(event.value.path()).read_bytes()
        with zipfile.ZipFile(BytesIO(content)) as archive:
            return json.loads(archive.read("support-manifest.json")), json.loads(archive.read("data-package.json"))

    manifest, package = read_support()
    assert manifest["privacy_profile"] == package["privacy_profile"] == "share"
    page.get_by_text("Fejlsøgning", exact=True).click()
    expect(download).to_have_count(0)
    prepare_support.click()
    manifest, package = read_support()
    assert manifest["privacy_profile"] == package["privacy_profile"] == "debug"
    assert manifest["restorable"] is False and package["restorable"] is False
    assert _files(ui_server.data_root) == before
    assert not (ui_server.data_root / "remote-attempts.log").exists()
    assert remote == []


def _same_page_navigation(page: Page, url: str) -> None:
    page.evaluate(
        """url => {
            history.pushState(history.state, '', url);
            dispatchEvent(new PopStateEvent('popstate', {state: history.state}));
        }""",
        url,
    )


@pytest.mark.ui
def test_scouting_url_restores_view_and_complete_game_identity(page: Page, ui_server: UiServer) -> None:
    remote = _block_external_requests(page)
    paths = holdet.resolve_paths(overrides=holdet.PathOverrides(data_root=ui_server.data_root))
    original = paths.groups_file.read_bytes()
    slug = "tour-de-france-2026"
    scope = f"/scouting?locale=en&game={slug}"
    try:
        holdet.GroupStore(paths.groups_file, paths.group_revision_dir).create_manager_game(
            f"https://www.holdet.dk/en/fantasy/{slug}", "Tourspillet 2026",
        )
        page.goto(ui_server.base_url + scope + "&view=notes", wait_until="domcontentloaded")
        search = page.get_by_role("textbox", name=re.compile("Søg i noter"))
        games = page.get_by_role("combobox", name="Spil", exact=True)
        expect(search).to_be_visible(timeout=20_000)
        expect(games).to_have_value(f"Tourspillet 2026 · {slug} · en")
        document_start = page.evaluate("performance.timeOrigin")

        _same_page_navigation(page, f"/scouting?locale=da&game={slug}&view=watchlist")
        expect(search).to_have_count(0)
        expect(games).to_have_value(f"Tourspillet 2026 · {slug} · da")
        page.go_back()
        expect(search).to_be_visible()
        expect(games).to_have_value(f"Tourspillet 2026 · {slug} · en")
        page.go_forward()
        expect(search).to_have_count(0)
        expect(games).to_have_value(f"Tourspillet 2026 · {slug} · da")
        assert page.evaluate("performance.timeOrigin") == document_start

        notes = page.get_by_role("radio", name="Noter", exact=True)
        notes.click()
        expect(search).to_be_visible()
        expect(page).to_have_url(re.compile(r"view=notes(?:&|$)"))
        notes.press("Space")
        expect(search).to_be_visible()
        expect(page).to_have_url(re.compile(r"view=notes(?:&|$)"))
        assert remote == []
    finally:
        paths.groups_file.write_bytes(original)


@pytest.mark.ui
def test_analysis_url_restores_selected_panel(page: Page, ui_server: UiServer) -> None:
    remote = _block_external_requests(page)
    paths = holdet.resolve_paths(overrides=holdet.PathOverrides(data_root=ui_server.data_root))
    original = paths.hub_settings_file.read_bytes()
    try:
        settings = holdet.HubSettingsStore(paths.hub_settings_file)
        previous = settings.load()
        settings.save(replace(previous, enabled_features=(*previous.enabled_features, holdet.HubFeature.ANALYSIS)))
        scope = "/game?locale=da&game=tour-de-france-2026&section=analysis"
        page.goto(ui_server.base_url + scope + "&analysis=experimental", wait_until="domcontentloaded")
        experimental = page.get_by_role("heading", name="Eksperimentelle modeller", exact=True)
        ideal = page.get_by_role("heading", name="Idealhold for en afsluttet runde", exact=True)
        expect(experimental).to_be_visible(timeout=20_000)
        document_start = page.evaluate("performance.timeOrigin")
        _same_page_navigation(page, scope + "&analysis=ideal")
        expect(ideal).to_be_visible()
        page.go_back()
        expect(experimental).to_be_visible()
        page.go_forward()
        expect(ideal).to_be_visible()
        assert page.evaluate("performance.timeOrigin") == document_start
        assert remote == []
    finally:
        paths.hub_settings_file.write_bytes(original)


@pytest.mark.ui
def test_report_scope_stays_selected_when_activated_twice(page: Page, ui_server: UiServer) -> None:
    remote = _block_external_requests(page)
    page.goto(ui_server.base_url + "/data?section=exports", wait_until="domcontentloaded")
    prepare = page.get_by_role("button", name="Forbered managerspilrapport", exact=True)
    expect(prepare).to_be_visible(timeout=20_000)
    scope = page.get_by_role("radio", name="Managerspil", exact=True)
    scope.click()
    scope.press("Space")
    expect(scope).to_be_checked()
    expect(prepare).to_be_visible()
    assert remote == []


@pytest.mark.ui
def test_standings_mode_stays_selected_when_activated_twice(page: Page, ui_server: UiServer) -> None:
    remote = _block_external_requests(page)
    page.goto(ui_server.base_url + "/group?group=ui-testliga", wait_until="domcontentloaded")
    overall = page.get_by_role("radio", name="Samlet", exact=True)
    rounds = page.get_by_role("radio", name="Runde", exact=True)
    expect(overall).to_be_checked(timeout=20_000)
    rounds.click()
    expect(rounds).to_be_checked()
    rounds.press("Space")
    expect(rounds).to_be_checked()
    assert remote == []


@pytest.mark.ui
@pytest.mark.parametrize(("route", "last_round"), (
    ("/group?group=ui-testliga&section=history", 3),
    ("/group?group=ui-long-history&section=history", 20),
    ("/game?locale=da&game=tour-de-france-2026&section=history", 3),
))
def test_history_axis_uses_only_real_integer_rounds(page: Page, ui_server: UiServer, route: str, last_round: int) -> None:
    page.set_viewport_size({"width": 1920, "height": 910})
    page.goto(ui_server.base_url + route, wait_until="domcontentloaded")
    chart = page.locator("[data-testid='stVegaLiteChart']").first
    expect(chart).to_be_visible(timeout=20_000)
    ticks = chart.locator("g[aria-label^='X-axis'] g.role-axis-label text")
    expect(ticks.first).to_be_visible(timeout=20_000)
    labels = ticks.all_text_contents()
    assert labels and all(label.isascii() and label.isdecimal() for label in labels), labels
    values = [int(label) for label in labels]
    assert len(values) == len(set(values))
    assert all(1 <= value <= last_round for value in values)
    if route == "/group?group=ui-testliga&section=history":
        legend = chart.locator("g.role-legend")
        expect(legend).to_be_visible(timeout=20_000)
        legend_labels = legend.locator("text").all_text_contents()
        assert {"Nordlys 1", "Nordlys 2", "Nordlys 3"} <= set(legend_labels)
        first_point = chart.locator("[aria-label^='Runde:']").first.get_attribute("aria-label") or ""
        assert "Holdværdi (mio.): 359.99998" in first_point
        assert "Holdværdi: 359.999.980" in first_point


@pytest.mark.ui
def test_tournament_history_respects_selected_round_and_diagnostics_stay_collapsed(page: Page, ui_server: UiServer) -> None:
    page.set_viewport_size({"width": 1920, "height": 910})
    page.goto(ui_server.base_url + "/group?group=ui-testcup&section=history", wait_until="domcontentloaded")
    expect(page.get_by_role("heading", name="UI Testcup", exact=True)).to_be_visible(timeout=20_000)
    tabs = page.get_by_role("tablist").first
    expect(tabs).to_be_visible()
    bounds = tabs.bounding_box()
    assert bounds is not None and bounds["y"] + bounds["height"] <= 910
    diagnostics = page.get_by_text("Datastatus", exact=True)
    expect(diagnostics).to_be_visible()
    details = diagnostics.locator("xpath=ancestor::*[@data-testid='stExpander']").locator("details")
    assert not details.evaluate("node => node.open")

    chart = page.locator("[data-testid='stVegaLiteChart']").first
    expect(chart).to_be_visible(timeout=20_000)
    points = chart.locator("[aria-label^='Runde:']")
    expect(points.first).to_be_attached(timeout=20_000)
    assert any("Runde: 3;" in label for label in points.evaluate_all("nodes => nodes.map(n => n.getAttribute('aria-label'))"))
    cutoff = page.get_by_role("combobox", name="Vis turneringen til og med runde")
    cutoff.click()
    page.get_by_role("option", name="1", exact=True).click()
    expect(cutoff).to_have_value("1")
    page.wait_for_function("""() => {
        const labels = [...document.querySelectorAll('[data-testid="stVegaLiteChart"] [aria-label^="Runde:"]')]
            .map(node => node.getAttribute('aria-label'));
        return labels.length > 0 && labels.every(label => label.startsWith('Runde: 1;'));
    }""", timeout=20_000)
    labels = points.evaluate_all("nodes => nodes.map(n => n.getAttribute('aria-label'))")
    assert labels and all(label.startswith("Runde: 1;") for label in labels)
    assert any("Holdværdi: 359.999.980" in label for label in labels)
    assert not any("Holdværdi: 360.000.000" in label for label in labels)
