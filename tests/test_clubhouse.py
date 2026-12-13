"""Schedule boundaries and safe rendering in the game dashboard."""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import patch

from holdet_lib import normalize_manager_game
from holdet_lib.models import ScheduleRound
from website import clubhouse


def test_homepage_distinguishes_followed_teams_and_game_total():
    now = datetime.now().astimezone()
    game = normalize_manager_game("demo", "Demo")
    scope = SimpleNamespace(groups=(), team_references=(1, 2))
    summary = SimpleNamespace(round_number=1, oldest_capture=None, needs_update=True,
                              status="Opdatering nødvendig", player_count=447)
    for value, expected in ((None, "–"), (0, "0"), (12345, "12.345")):
        metadata = SimpleNamespace(variant="cycling", rounds=(), total_team_count=value)
        item = clubhouse.schedule_for(game, (game,), metadata, now)
        with patch.object(clubhouse, "st") as ui:
            ui.button.return_value = False
            clubhouse.render_games([(item, scope, summary)], now)
        header, row = (call.args[0] for call in ui.html.call_args_list)
        assert "Hold du følger" in header and "Hold i alt" in header
        assert "2<span> hold du følger" in row
        assert f"{expected}<span> hold i alt" in row and "447" not in row


def test_deadline_excludes_closed_round_and_finds_nearest_across_midnight():
    now = datetime(2026, 12, 12, 23, 55).astimezone()
    game = normalize_manager_game("super-manager", "Super Manager")
    metadata = SimpleNamespace(rounds=tuple(
        ScheduleRound(i, now - timedelta(hours=4), now + timedelta(minutes=delta),
                      now + timedelta(days=1))
        for i, delta in ((3, 60), (1, 0), (2, 5))
    ))
    next_game = clubhouse.schedule_for(game, (game,), metadata, now)
    assert next_game.upcoming.round_number == 2
    assert next_game.day(now) == "I morgen"
    earlier = now - timedelta(minutes=1)
    assert clubhouse.schedule_for(game, (game,), metadata, earlier).day(earlier) == "I dag"
    later = now + timedelta(hours=1)
    assert clubhouse.schedule_for(game, (game,), metadata, later).day(later) == "Ingen ny frist"
    assert clubhouse.schedule_for(game, (game,), None, now).day(now) == "Ukendt frist"


def test_feature_escapes_display_name_and_distinguishes_saved_schedule_from_saved_round():
    now = datetime(2026, 7, 17, 9).astimezone()
    game = normalize_manager_game("tour-game", "Tour <b> & test")
    metadata = SimpleNamespace(
        variant="cycling", fetched_at=now - timedelta(days=1),
        rounds=(ScheduleRound(13, now, now + timedelta(hours=1), now + timedelta(hours=6)),),
    )
    item = clubhouse.schedule_for(game, (game,), metadata, now)
    with patch.object(clubhouse, "st") as ui:
        ui.button.return_value = False
        clubhouse.render_deadlines([item], now)
    feature = ui.html.call_args.args[0]
    assert "Tour &lt;b&gt; &amp; test" in feature
    assert "Tidsplan gemt 16.07.2026" in feature
    assert "Runde 13 lukker" in feature
    assert "i dag kl. 10.00" in feature
