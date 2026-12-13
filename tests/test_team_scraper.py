from __future__ import annotations

from datetime import datetime, timezone
import json
import unittest

import holdet_lib as scraper
from cli.main import main as cli_main
from tests.temp_directory import temporary_directory as writable_test_directory


FICTIONAL_ACCOUNT_KEY = "nordlys-konto"
FICTIONAL_ACCOUNT_LABEL = "Nordlysmanager"
FICTIONAL_SECOND_ACCOUNT_KEY = "maane-konto"
FICTIONAL_SECOND_ACCOUNT_LABEL = "Månemanager"
FICTIONAL_USER_ID = 900_000_000_001
FICTIONAL_SECOND_USER_ID = 900_000_000_002
FICTIONAL_TEAM_ID = 800_000_000_001
FICTIONAL_TEAM_NAME = "Nordlysholdet"


def flight_html(*records: object) -> str:
    text = "\n".join(
        f"{index:x}:{json.dumps(record, ensure_ascii=False, separators=(',', ':'))}"
        for index, record in enumerate(records, 1)
    )
    push = json.dumps([1, text + "\n"], ensure_ascii=False)
    return f"<html><script>self.__next_f.push({push})</script></html>"


def variant_html(variant: str) -> str:
    return flight_html({"variant": variant})


def roster_player(
    player_id: int,
    name: str,
    price: int,
    *,
    points: int = 0,
    captain: bool = False,
    disabled: bool = False,
) -> dict[str, object]:
    first, _, last = name.partition(" ")
    return {
        "id": player_id,
        "person": {"firstName": first, "lastName": last},
        "team": {"name": "Team Ægir"},
        "position": {"name": "Rytter"},
        "price": price,
        "points": points,
        "growth": 25,
        "earnings": 125,
        "sinceRound": 2,
        "isCaptain": captain,
        "isActive": not disabled,
        "isDisabled": disabled,
        "hasInjury": disabled,
        "hasSuspension": disabled,
    }


def team_page_html(*, golf: bool = False, round_number: int | None = 3) -> str:
    players = [
        roster_player(10, "Søren Ægir", 100, points=12, captain=True),
        roster_player(11, "Béla Velo", 200, points=8, disabled=True),
    ]
    header = [
        "$",
        "div",
        None,
        {
            "children": [
                [
                    "$",
                    "div",
                    None,
                    {
                        "className": "md:text-lg flex font-bold",
                        "children": [FICTIONAL_TEAM_NAME, None],
                    },
                ],
                {
                    "coreUserId": str(FICTIONAL_USER_ID),
                    "displayName": FICTIONAL_ACCOUNT_LABEL,
                    "children": FICTIONAL_ACCOUNT_LABEL,
                },
            ]
        },
    ]
    substitutions = [
        "$",
        "div",
        None,
        {
            "children": [
                ["$", "div", None, {"children": "Udskiftninger"}],
                [
                    "$",
                    "span",
                    None,
                    {
                        "children": [
                            1,
                            ["$", "span", None, {"children": ["/", 8]}],
                        ]
                    },
                ],
            ]
        },
    ]
    top = [
        "$",
        "div",
        None,
        {
            "children": [
                ["$", "div", None, {"children": "Top"}],
                ["$", "div", None, {"children": "21%"}],
            ]
        },
    ]
    roster_props = {"players": players, "golf": golf}
    if round_number is not None:
        roster_props["roundHeading"] = f"Runde {round_number}"
    roster = [
        "$",
        "Roster",
        None,
        roster_props,
    ]
    return flight_html(header, substitutions, top, roster)


def history_payload(*, points: bool = False) -> dict[str, object]:
    items = []
    for round_number, total, change, bank in (
        (2, 320, 20, 20),
        (3, 350, 30, 50),
    ):
        assets = {
            "value": total,
            "change": change,
            "balance": bank,
            "balanceChange": 5,
            "playerChange": 15,
            "interest": 2,
            "transfer": 1,
            "captainBonus": 10,
            "specialBonus": 3,
        }
        point_data = {
            "value": 20 if round_number == 3 else 12,
            "change": 8,
            "playerChange": 5,
            "captainBonus": 2,
            "specialBonus": 1,
        }
        items.append(
            {
                "round": round_number,
                "assets": assets,
                "points": point_data,
                "totalSubstitutionsUsed": round_number,
            }
        )
    return {"items": items, "pageInfo": {"hasNextPage": False}}


def cartridge_payload(*, salary_cap: int = 500) -> dict[str, object]:
    return {
        "gameId": 7,
        "defaultFantasyLeagueId": 99,
        "_embedded": {
            "games": {"7": {"id": 7, "rulesetId": 8}},
            "rulesets": {"8": {"id": 8, "salaryCap": salary_cap}},
        },
    }


class AccountAndDiscoveryTests(unittest.TestCase):
    @staticmethod
    def fictional_account() -> scraper.AccountConfig:
        return scraper.AccountConfig(
            FICTIONAL_ACCOUNT_KEY,
            FICTIONAL_ACCOUNT_LABEL,
            f"https://www.holdet.dk/da/users/{FICTIONAL_USER_ID}/teams",
            FICTIONAL_USER_ID,
        )

    def test_loads_accounts_and_selects_key_label_or_id(self) -> None:
        payload = {
            "accounts": [
                {
                    "key": FICTIONAL_ACCOUNT_KEY,
                    "label": FICTIONAL_ACCOUNT_LABEL,
                    "profile_url": (
                        f"https://www.holdet.dk/da/users/{FICTIONAL_USER_ID}/teams"
                    ),
                },
                {
                    "key": FICTIONAL_SECOND_ACCOUNT_KEY,
                    "label": FICTIONAL_SECOND_ACCOUNT_LABEL,
                    "profile_url": (
                        "https://www.holdet.dk/da/users/"
                        f"{FICTIONAL_SECOND_USER_ID}/teams"
                    ),
                },
            ]
        }
        with writable_test_directory() as temporary:
            accounts_path = temporary / "accounts.json"
            accounts_path.write_text(
                json.dumps(payload, ensure_ascii=False), encoding="utf-8"
            )
            accounts = scraper.load_accounts(accounts_path)

        self.assertEqual(len(accounts), 2)
        self.assertEqual(accounts[0].user_id, FICTIONAL_USER_ID)
        self.assertEqual(
            scraper.select_accounts(accounts, [FICTIONAL_ACCOUNT_LABEL]),
            (accounts[0],),
        )
        self.assertEqual(
            scraper.select_accounts(accounts, [str(FICTIONAL_SECOND_USER_ID)]),
            (accounts[1],),
        )
        with self.assertRaisesRegex(scraper.PayloadError, "Ukendte kontovalg"):
            scraper.select_accounts(accounts, ["missing"])

    def test_discovers_flight_and_me_links_without_duplicates(self) -> None:
        account = self.fictional_account()
        href = (
            "/da/fantasy/tour-de-france-2026/me/fantasyteams/"
            f"{FICTIONAL_TEAM_ID}"
        )
        link = [
            "$",
            "a",
            None,
            {
                "href": href,
                "children": [
                    ["$", "div", None, {"children": [FICTIONAL_TEAM_NAME, None]}],
                    "11.626",
                ],
            },
        ]
        html = flight_html(link, link)
        game = scraper.normalize_game_url(
            "https://www.holdet.dk/da/fantasy/tour-de-france-2026"
        )
        teams = scraper.discover_profile_teams(html, account, game=game)
        self.assertEqual(len(teams), 1)
        self.assertEqual(teams[0].team_id, FICTIONAL_TEAM_ID)
        self.assertEqual(teams[0].team_name, FICTIONAL_TEAM_NAME)
        self.assertEqual(teams[0].account_key, FICTIONAL_ACCOUNT_KEY)

    def test_parses_direct_team_urls(self) -> None:
        direct = scraper.parse_direct_team_url(
            "https://www.holdet.dk/da/fantasy/tour-de-france-2026/"
            f"me/fantasyteams/{FICTIONAL_TEAM_ID}"
        )
        self.assertIsNotNone(direct)
        assert direct is not None
        self.assertEqual(direct.team_id, FICTIONAL_TEAM_ID)
        self.assertEqual(direct.game.slug, "tour-de-france-2026")


class TeamPayloadTests(unittest.TestCase):
    def test_extracts_full_salary_roster_and_metrics(self) -> None:
        page = scraper.extract_team_page(team_page_html(), salary_cap=True)
        self.assertEqual(page.team_name, FICTIONAL_TEAM_NAME)
        self.assertEqual(page.owner_name, FICTIONAL_ACCOUNT_LABEL)
        self.assertEqual(page.owner_user_id, FICTIONAL_USER_ID)
        self.assertEqual(page.current_round, 3)
        self.assertEqual(page.substitutions_remaining, 1)
        self.assertEqual(page.substitutions_limit, 8)
        self.assertEqual(page.top_percent, 21)
        self.assertEqual([player.value for player in page.roster], [100, 200])
        self.assertEqual(page.roster[0].role, "captain")
        self.assertEqual(
            page.roster[1].statuses,
            ("inactive", "disabled", "injured", "suspended"),
        )

    def test_uses_points_for_golf_and_supports_all_variant_policies(self) -> None:
        for variant in ("soccer", "cycling", "formula1"):
            with self.subTest(variant=variant):
                page = scraper.extract_team_page(team_page_html(), salary_cap=True)
                self.assertEqual(page.roster[0].value, 100)
        golf = scraper.extract_team_page(team_page_html(golf=True), salary_cap=False)
        self.assertEqual([player.value for player in golf.roster], [12, 8])

    def test_parses_asset_and_point_history_with_rank_movements(self) -> None:
        assets = scraper.parse_history(
            history_payload(),
            salary_cap=True,
            round_ranks={2: 20, 3: 15},
            overall_ranks={2: 100, 3: 80},
        )
        self.assertEqual(assets[0].round_number, 3)
        self.assertEqual(assets[0].player_value, 300)
        self.assertEqual(assets[0].round_rank_change, 5)
        self.assertEqual(assets[0].overall_rank_change, 20)
        points = scraper.parse_history(history_payload(points=True), salary_cap=False)
        self.assertEqual(points[0].total, 20)
        self.assertIsNone(points[0].bank)
        self.assertIsNone(points[0].player_value)


class TeamServiceAndOutputTests(unittest.TestCase):
    def make_service(
        self, *, team_rounds: tuple[int | None, ...] = (3,), salary_cap: int = 500,
        roster_html: str | None = None,
    ) -> tuple[scraper.TeamDataService, scraper.TeamReference]:
        game = scraper.normalize_game_url(
            "https://www.holdet.dk/da/fantasy/tour-de-france-2026"
        )
        reference = scraper.TeamReference(
            game=game,
            team_id=FICTIONAL_TEAM_ID,
            team_name=FICTIONAL_TEAM_NAME,
            source_url=(
                "https://www.holdet.dk/da/fantasy/tour-de-france-2026/"
                f"fantasyteams/{FICTIONAL_TEAM_ID}"
            ),
            account_key=FICTIONAL_ACCOUNT_KEY,
            account_label=FICTIONAL_ACCOUNT_LABEL,
            account_user_id=FICTIONAL_USER_ID,
        )
        rounds = iter(team_rounds)

        def fetch_text(url: str) -> str:
            if url == game.season_root_url:
                return variant_html("cycling")
            if url == game.team_url("cycling", FICTIONAL_TEAM_ID):
                if roster_html is not None:
                    return roster_html
                return team_page_html(round_number=next(rounds))
            raise AssertionError(url)

        base = "https://www.holdet.dk/api/fantasy"
        json_data = {
            f"{base}/cartridges/{game.slug}": cartridge_payload(salary_cap=salary_cap),
            f"{base}/fantasyteams/{FICTIONAL_TEAM_ID}/history": history_payload(),
            f"{base}/fantasyteams/{FICTIONAL_TEAM_ID}/fantasyleagues/99/leaderboards/overall": {
                "items": [{"round": 2, "rank": 100}, {"round": 3, "rank": 80}]
            },
            f"{base}/fantasyteams/{FICTIONAL_TEAM_ID}/fantasyleagues/99/leaderboards/round": {
                "items": [{"round": 2, "rank": 20}, {"round": 3, "rank": 15}]
            },
        }
        return (
            scraper.TeamDataService(
                text_fetcher=fetch_text,
                json_fetcher=lambda url: json_data[url],
            ),
            reference,
        )

    def test_service_merges_current_roster_history_and_ranks(self) -> None:
        service, reference = self.make_service()
        team = service.scrape(reference)
        self.assertEqual(team.team_name, FICTIONAL_TEAM_NAME)
        self.assertEqual(team.overview.player_value, 300)
        self.assertEqual(team.overview.bank, 50)
        self.assertEqual(team.overview.rank, 80)
        self.assertEqual(team.overview.rank_change, 20)
        self.assertEqual(len(team.roster), 2)
        self.assertEqual(len(team.history), 2)

    def test_persistent_round_mismatch_is_rejected_for_points_and_equal_money_value(self) -> None:
        for salary_cap in (0, 500):
            with self.subTest(salary_cap=salary_cap):
                service, reference = self.make_service(team_rounds=(4, 4), salary_cap=salary_cap)
                with self.assertRaisesRegex(scraper.PayloadError, "viste runde 4.*historikrunde var 3"):
                    service.scrape(reference)

    def test_corrected_retry_and_legacy_headingless_page_keep_exact_roster_attribution(self) -> None:
        for team_rounds in ((4, 3), (None,)):
            with self.subTest(team_rounds=team_rounds):
                service, reference = self.make_service(team_rounds=team_rounds)
                team = service.scrape(reference)
                self.assertEqual(team.overview.current_round, 3)
                self.assertEqual(len(team.roster), 2)
                self.assertIsNone(scraper.build_team_export(team, scope="round", round_number=2).roster)

    def test_roster_round_comes_from_the_candidate_selected_for_players(self) -> None:
        players = [roster_player(10, "A", 100), roster_player(11, "B", 200)]
        page = scraper.extract_team_page(flight_html(
            {"roundHeading": "Runde 2", "players": players[:1]},
            {"roundHeading": "Runde 3", "players": players},
        ), salary_cap=True)
        self.assertEqual(page.current_round, 3)
        self.assertEqual(len(page.roster), 2)

    def test_current_history_selects_the_matching_roster_over_equally_rich_prior_roster(self) -> None:
        current = [roster_player(10, "A", 100), roster_player(11, "B", 200)]
        previous = [roster_player(12, "C", 100), roster_player(13, "D", 200)]
        for heading in ("Runde 3", "2026 league · Round 3", "3. runde"):
            with self.subTest(heading=heading):
                service, reference = self.make_service(roster_html=flight_html(
                    {"roundHeading": "Runde 2", "players": previous},
                    {"roundHeading": heading, "players": current},
                ))
                result = service.scrape(reference)
                self.assertEqual(result.overview.current_round, 3)
                self.assertEqual([entry.player_id for entry in result.roster], [10, 11])

    def test_unrelated_heading_does_not_attribute_a_headingless_roster(self) -> None:
        players = [roster_player(10, "A", 100), roster_player(11, "B", 200)]
        service, reference = self.make_service(roster_html=flight_html(
            {"roundHeading": "Round 2"},
            {"players": players},
        ))
        assert service.scrape(reference).overview.current_round == 3

    def test_team_subcommand_accepts_direct_url(self) -> None:
        service, reference = self.make_service()
        with writable_test_directory() as temporary:
            exit_code = cli_main(
                [
                    "teams",
                    reference.source_url,
                    "--team",
                    str(FICTIONAL_TEAM_ID),
                    "--output-dir",
                    str(temporary / "exports"),
                    "--data-dir",
                    str(temporary / "appdata"),
                ],
                service_factory=lambda: service,
            )
            self.assertEqual(exit_code, 0)
            self.assertEqual(len(list((temporary / "exports").rglob("*.txt"))), 1)
            self.assertEqual(len(list((temporary / "exports").rglob("*.json"))), 1)
            self.assertEqual(
                len(list((temporary / "appdata" / "data" / "snapshots").rglob("*.json"))),
                1,
            )
            exported_json = next((temporary / "exports").rglob("*.json"))
            snapshot_json = next(
                (temporary / "appdata" / "data" / "snapshots").rglob("*.json")
            )
            exported = json.loads(exported_json.read_text(encoding="utf-8"))
            snapshot = json.loads(snapshot_json.read_text(encoding="utf-8"))
            self.assertEqual(exported["document_type"], "team_export")
            self.assertEqual(exported["team"]["id"], snapshot["team"]["id"])

    def test_team_cli_supports_markdown_and_round_scope(self) -> None:
        service, reference = self.make_service()
        with writable_test_directory() as temporary:
            exit_code = cli_main(
                [
                    "teams", reference.source_url, "--team", str(FICTIONAL_TEAM_ID),
                    "--round", "2", "--format", "md", "--format", "json",
                    "--output-dir", str(temporary / "exports"),
                    "--data-dir", str(temporary / "appdata"),
                ],
                service_factory=lambda: service,
            )
            self.assertEqual(exit_code, 0)
            markdown = next((temporary / "exports").rglob("*.md"))
            exported = json.loads(next((temporary / "exports").rglob("*.json")).read_text(encoding="utf-8"))
            self.assertIn("# Holdstatistik", markdown.read_text(encoding="utf-8"))
            self.assertEqual(exported["scope"], "round")
            self.assertEqual(exported["selected_round"], 2)
            self.assertFalse(exported["roster_available"])
            self.assertEqual(len(list((temporary / "appdata" / "data" / "snapshots").rglob("*.json"))), 1)
    def test_sanitizes_windows_names(self) -> None:
        self.assertEqual(scraper.sanitize_path_component("CON", fallback="team"), "team")
        self.assertEqual(
            scraper.sanitize_path_component('Nordlys: Hold / Test?', fallback="team"),
            "nordlys-hold-test",
        )


def schedule_payload(count: int = 3) -> dict[str, object]:
    return {
        "rounds": [
            {
                "round": round_number,
                "start": f"2026-08-{round_number:02d}T08:00:00Z",
                "close": f"2026-08-{round_number:02d}T10:00:00Z",
                "end": f"2026-08-{round_number:02d}T12:00:00Z",
            }
            for round_number in range(1, count + 1)
        ]
    }


class GameInfoTests(unittest.TestCase):
    def test_schedule_metadata_uses_structured_round_count(self) -> None:
        game = scraper.normalize_game_url(
            "https://www.holdet.dk/da/fantasy/super-manager-fall-2026"
        )
        cartridge = cartridge_payload()
        cartridge["_embedded"]["games"]["7"]["scheduleId"] = 623
        base = "https://www.holdet.dk/api/fantasy"
        calls: list[str] = []

        def fetch_json(url: str):
            calls.append(url)
            if url == f"{base}/cartridges/super-manager-fall-2026":
                return cartridge
            if url == f"{base}/schedules/623":
                return schedule_payload(17)
            if url == f"{base}/fantasyleagues/99":
                return {"id": 99, "gameId": 7, "enrollmentCount": 5713}
            raise AssertionError(url)

        def fetch_text(url: str) -> str:
            if url == game.original:
                return "<h1>Super Manager <span>Efter" + chr(0xe5) + "r 2026</span></h1>"
            if url == "https://www.holdet.dk/da/season/super-manager-fall-2026":
                return variant_html("soccer")
            raise AssertionError(url)

        client = scraper.HoldetClient(
            text_fetcher=fetch_text,
            json_fetcher=fetch_json,
        )
        info = client.fetch_game_info(game)
        self.assertEqual(info.schedule_id, 623)
        self.assertEqual(info.final_round, 17)
        self.assertEqual(len(info.rounds), 17)
        self.assertEqual(info.display_name, "Super Manager Efter" + chr(0xe5) + "r 2026")
        self.assertEqual(info.total_team_count, 5713)
        self.assertEqual(calls, [f"{base}/cartridges/super-manager-fall-2026",
                                 f"{base}/schedules/623", f"{base}/fantasyleagues/99"])
        self.assertIs(client.fetch_game_info(game), info)
        self.assertEqual(len(calls), 3)

    def test_league_count_is_optional_and_must_match_both_ids(self) -> None:
        game = scraper.normalize_game_url("https://www.holdet.dk/da/fantasy/demo")
        cartridge = cartridge_payload()
        cartridge["_embedded"]["games"]["7"]["scheduleId"] = 623
        league = {"id": 99, "gameId": 7, "enrollmentCount": 0}
        for result, expected in (
            (league, 0), (dict(league, id=98), None), (dict(league, gameId=8), None),
            (dict(league, enrollmentCount=True), None),
            (dict(league, enrollmentCount=-1), None),
            (dict(league, enrollmentCount="5713"), None),
            ({"id": 99, "gameId": 7, "maximumTeams": 6000}, None),
            (scraper.FetchError("offline"), None), (scraper.PayloadError("invalid"), None),
        ):
            with self.subTest(result=result):
                def fetch_json(url):
                    if url.endswith("/cartridges/demo"):
                        return cartridge
                    if url.endswith("/schedules/623"):
                        return schedule_payload(8)
                    self.assertTrue(url.endswith("/fantasyleagues/99"))
                    if isinstance(result, Exception):
                        raise result
                    return result

                info = scraper.HoldetClient(
                    text_fetcher=lambda url: variant_html("soccer") if url == game.season_root_url
                    else "<h1>Demo</h1>",
                    json_fetcher=fetch_json,
                ).fetch_game_info(game)
                self.assertEqual(info.total_team_count, expected)
                self.assertEqual(info.final_round, 8)

    def test_nfl_ruleset_policy_preserves_route_format_and_money_unit(self) -> None:
        game = scraper.normalize_game_url(
            "https://www.holdet.dk/da/fantasy/football-fantasy-2026"
        )
        payload = cartridge_payload(salary_cap=60_000_000)
        payload["_embedded"]["rulesets"]["8"]["properties"] = {
            "Format": "nfl"
        }

        context = scraper.parse_game_context(game, "nfl", payload)

        self.assertEqual(
            (context.variant, context.format, context.unit, context.salary_cap),
            ("nfl", "nfl", "money", 60_000_000),
        )

    def test_ruleset_policy_detects_units_aliases_and_conflicts(self) -> None:
        game = scraper.normalize_game_url(
            "https://www.holdet.dk/da/fantasy/tour-manager"
        )
        point_payload = cartridge_payload(salary_cap=0)
        point_payload["_embedded"]["rulesets"]["8"]["properties"] = {
            "Format": "cycling"
        }
        point_context = scraper.parse_game_context(
            game, "cycling_world_tour", point_payload
        )
        self.assertEqual(
            (
                point_context.variant,
                point_context.format,
                point_context.unit,
            ),
            ("cycling_world_tour", "cycling", "points"),
        )

        money_payload = cartridge_payload(salary_cap=50_000_000)
        money_payload["_embedded"]["rulesets"]["8"]["properties"] = {
            "Format": "cycling"
        }
        money_context = scraper.parse_game_context(
            game, "cycling", money_payload
        )
        self.assertEqual((money_context.format, money_context.unit), ("cycling", "money"))

        conflicting = cartridge_payload(salary_cap=0)
        conflicting["_embedded"]["rulesets"]["8"]["properties"] = {
            "Format": "golf"
        }
        with self.assertRaisesRegex(scraper.PayloadError, "i konflikt"):
            scraper.parse_game_context(game, "cycling", conflicting)

        missing_salary = cartridge_payload()
        del missing_salary["_embedded"]["rulesets"]["8"]["salaryCap"]
        with self.assertRaisesRegex(scraper.PayloadError, "salaryCap"):
            scraper.parse_game_context(game, "cycling", missing_salary)
    def test_schedule_parser_and_completion_boundary(self) -> None:
        rounds = scraper.parse_schedule_rounds(schedule_payload())
        self.assertEqual([item.round_number for item in rounds], [1, 2, 3])
        before = datetime(2026, 8, 2, 11, 59, tzinfo=timezone.utc)
        boundary = datetime(2026, 8, 2, 12, 0, tzinfo=timezone.utc)
        self.assertEqual(
            scraper.round_status_for(rounds, 2, at=before)[0],
            "in_progress",
        )
        status, end_at = scraper.round_status_for(rounds, 2, at=boundary)
        self.assertEqual(status, "complete")
        self.assertEqual(end_at, boundary)
        self.assertEqual(
            scraper.round_status_for(rounds, 99, at=boundary),
            ("unknown", None),
        )

    def test_schedule_parser_rejects_empty_or_invalid_payloads(self) -> None:
        self.assertEqual(
            scraper.parse_schedule_final_round(schedule_payload()), 3
        )
        for payload in ({}, {"rounds": []}, {"rounds": [None]}, {"rounds": [{}]}):
            with self.subTest(payload=payload):
                with self.assertRaises(scraper.PayloadError):
                    scraper.parse_schedule_final_round(payload)

    def test_schedule_preserves_round_zero_and_rejects_conflicting_duplicates(self) -> None:
        earliest = {**schedule_payload()["rounds"][0], "round": 0}
        self.assertEqual(scraper.parse_schedule_final_round({"rounds": [earliest, earliest]}), 0)
        conflicting = {**earliest, "end": "2026-08-01T13:00:00Z"}
        with self.assertRaisesRegex(scraper.PayloadError, "modstridende.*runde 0"):
            scraper.parse_schedule_rounds({"rounds": [earliest, conflicting]})


if __name__ == "__main__":
    unittest.main()
