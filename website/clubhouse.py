"""Klubhuset – local schedules and keyboard-accessible game shortcuts."""

from __future__ import annotations

from base64 import b64encode
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from html import escape
from pathlib import Path

import streamlit as st

from holdet_lib.groups import ManagerGame
from holdet_lib.scopes import ResolvedScope
from holdet_lib._formatting import count_label
from holdet_lib.game_metadata import GameMetadata
from holdet_lib.models import ScheduleRound
from holdet_lib.players import format_integer
from website.game_summary import ScopeOverview
from website.navigation import PageId, go_to, page_link
from website.presentation import local_time, markdown_literal

_ASSETS = Path(__file__).with_name("assets")
_WEEKDAYS = ("Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag")
_MONTHS = ("", "januar", "februar", "marts", "april", "maj", "juni",
           "juli", "august", "september", "oktober", "november", "december")
_ICONS = {
    "calendar": "M3 5h18v16H3zM7 3v4m10-4v4M3 10h18M8 15h2",
    "clock": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2",
    "soccer": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 7l5 4-2 5H9l-2-5 5-4v-5M7 11 2 9m7 7-3 4m9-4 3 4m-1-9 5-2",
    "cycling": "M6 11a5 5 0 1 0 .1 0M18 11a5 5 0 1 0 .1 0M6 16l4-9 4 9H6m4 0h6l2 9M12 4h3",
    "golf": "M8 20V3l11 4-11 4M5 17c-6 2-1 5 5 5s11-4 2-5M18 14h.1",
    "handball": "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 2c5 7 5 13 0 20M2 12h20M16 3C10 10 18 12 20 6M16 21C10 14 18 12 20 18",
    "formula1": "M4 22V3m0 1c6-5 10 5 16 0v11c-8 4-8-5-16-1M9 3v10m5-7v9M4 9c6-4 10 5 16 0",
    "nfl": "M3 21C1 8 9 2 21 3 23 14 15 23 3 21ZM8 16l8-8m-7 3 4 4m-1-7 4 4",
    "trophy": "M6 3h12v5c0 11-12 11-12 0ZM6 5H2q0 7 5 7M18 5h4q0 7-5 7m-5 4v5m-5 0h10",
    "next": "m9 6 6 6-6 6",
}


@lru_cache(maxsize=1)
def stylesheet() -> str:
    css = (_ASSETS / "klubhuset.css").read_text(encoding="utf-8")
    for sport in ("cycling", "stadium"):
        data = b64encode((_ASSETS / f"{sport}.svg").read_bytes()).decode("ascii")
        css = css.replace(f"{sport}.svg", f"data:image/svg+xml;base64,{data}")
    # Streamlit sanitizes inline SVG. Use a local CSS mask so icons inherit text color.
    for name, path in _ICONS.items():
        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            'stroke="black" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
            f'<path d="{path}"/></svg>'
        )
        encoded = b64encode(svg.encode()).decode("ascii")
        css += f'.kh-icon-{name} {{ mask-image: url("data:image/svg+xml;base64,{encoded}"); }}'
    return f"<style>{css}</style>"


def _icon(name: str) -> str:
    return f'<span aria-hidden="true" class="kh-icon kh-icon-{name}"></span>'


def sport_badge(game, metadata: GameMetadata | None) -> str:
    sport = metadata.variant.casefold() if metadata else ""
    if sport not in _ICONS:
        sport = next((name for marker, name in (
            ("tour", "cycling"), ("giro", "cycling"), ("vuelta", "cycling"),
            ("golf", "golf"), ("motor", "formula1"), ("super-manager", "soccer"),
        ) if marker in game.slug), "trophy")
    return f'<span class="kh-badge kh-{sport}">{_icon(sport)}</span>'


def game_label(manager, games) -> str:
    if sum(game.name == manager.name for game in games) > 1:
        return f"{manager.name} ({manager.game.locale}/{manager.game.slug})"
    return manager.name


def render_navigation(games, selected, page_id: PageId) -> None:
    with st.container(horizontal=True, key="club-bar", vertical_alignment="center",
                      horizontal_alignment="distribute", gap="small"):
        st.html(
            '<div class="kh-wordmark"><span aria-hidden="true"></span>Fantasy Hub</div>',
            width="content",
        )
        active = "home" if page_id is PageId.HOME else st.query_params.get("section")
        if active not in ("home", "players", "groups", "history"):
            active = "other"
        with st.container(horizontal=True, width="content", key=f"club-links-{active}", gap="xsmall",
                          vertical_alignment="center"):
            page_link(PageId.HOME, "Mine managerspil")
            for section, label in (("groups", "Ligaer"), ("players", "Spillere"), ("history", "Historik")):
                if selected is not None and page_id in {PageId.GAME, PageId.GROUP, PageId.TEAM, PageId.PLAYER}:
                    page_link(PageId.GAME, label, game=selected.game.slug, locale=selected.game.locale, section=section)
                elif games:
                    chosen = st.menu_button(label, games, format_func=lambda item: game_label(item, games),
                                            key=f"club-{section}", type="tertiary")
                    if chosen is not None:
                        go_to(PageId.GAME, locale=chosen.game.locale, game=chosen.game.slug, section=section)
        with st.container(horizontal=True, width="content", key="club-tools", vertical_alignment="center"):
            if games:
                if st.session_state.pop("club-picker-used", False):
                    st.session_state["open-game-picker"] = None
                chosen = st.selectbox(
                    "Åbn spil", games, index=None, format_func=lambda item: game_label(item, games),
                    placeholder="Åbn spil", label_visibility="collapsed",
                    key="open-game-picker", width=158,
                )
                if chosen is not None:
                    st.session_state["club-picker-used"] = True
                    go_to(PageId.GAME, locale=chosen.game.locale, game=chosen.game.slug, section="round-center")
            with st.popover("Mere", icon=":material/apps:"):
                page_link(PageId.MANAGE_GAMES, "Tilføj managerspil", icon=":material/add:")
                page_link(PageId.ARCHIVE, "Arkiverede managerspil", icon=":material/archive:")
                page_link(PageId.TEAMS, "Holdstatistik", icon=":material/groups:")
                page_link(PageId.PLAYERS, "Spillerstatistik", icon=":material/query_stats:")
                page_link(PageId.SETTINGS, "Indstillinger", icon=":material/settings:")


@dataclass(frozen=True)
class Schedule:
    manager: ManagerGame
    label: str
    metadata: GameMetadata | None
    upcoming: ScheduleRound | None

    @property
    def total_team_count(self) -> int | None:
        # A running Streamlit session can still hold pre-upgrade metadata.
        return getattr(self.metadata, "total_team_count", None)

    @property
    def close(self) -> datetime | None:
        return local_time(self.upcoming.close) if self.upcoming else None

    def day(self, now: datetime) -> str:
        close = self.close
        if close is None:
            return "Ingen ny frist" if self.metadata and self.metadata.rounds else "Ukendt frist"
        days = (close.date() - now.date()).days
        if days < 2:
            return "I dag" if days == 0 else "I morgen"
        return f"{_WEEKDAYS[close.weekday()][:3]}. {close.day}. {_MONTHS[close.month][:3]}."


def schedule_for(manager, games, metadata, now: datetime) -> Schedule:
    rounds = metadata.rounds if metadata else ()
    upcoming = min((item for item in rounds if item.close > now),
                   key=lambda item: item.close, default=None)
    return Schedule(manager, game_label(manager, games), metadata, upcoming)


def _open(manager) -> None:
    go_to(PageId.GAME, locale=manager.game.locale, game=manager.game.slug, section="round-center")


def _shortcut(item: Schedule, content: str, prefix: str) -> None:
    """The native button covers the entire row, including the visible arrow."""
    game = item.manager.game
    key = f"{prefix}-{game.locale}-{game.slug}"
    label = markdown_literal(item.label)
    action = f"Åbn {label}" if prefix == "game" else f"Åbn {label} fra kommende frister"
    with st.container(key=f"club-item-{key}", gap=None):
        st.html(content)
        if st.button(action, type="tertiary", width="stretch", key=f"open-{key}"):
            _open(item.manager)


def render_deadlines(items: list[Schedule], now: datetime) -> None:
    future = sorted((item for item in items if item.upcoming), key=lambda item: item.close)
    st.html(
        f'<div class="kh-date"><strong>{_icon("calendar")}{_WEEKDAYS[now.weekday()]} '
        f'{now.day}. {_MONTHS[now.month]}</strong><span>Kl. {now:%H.%M} · Lokal tid</span></div>'
    )
    left, right = st.columns([1.9, 1], gap="medium") if len(future) > 1 else (st, None)
    with left.container(key="club-hero", gap="small"):
        if future:
            first = future[0]
            day = first.day(now)
            day = day.lower() if day.startswith("I ") else day
            st.html(
                '<div class="kh-kicker">Næste handelsfrist</div>'
                f'<div class="kh-feature-title">{escape(first.label)}</div>'
                f'<div class="kh-deadline">Runde {first.upcoming.round_number} lukker '
                f'<strong>{day} kl. {first.close:%H.%M}</strong></div>'
                f'<div class="kh-source">Tidsplan gemt {local_time(first.metadata.fetched_at):%d.%m.%Y}</div>'
                + ('<span class="kh-road"></span>' if first.metadata.variant.casefold() == "cycling" else "")
            )
            if st.button("Åbn spil", key="club-open-next", type="primary", icon=":material/arrow_forward:",
                         icon_position="right"):
                _open(first.manager)
        else:
            st.html('<div class="kh-kicker">Gemt tidsplan</div>'
                    '<div class="kh-feature-title">Ingen kommende frister</div>'
                    '<div class="kh-deadline">Opdater dine spil for at tjekke tidsplanen.</div>')
    if right is None:
        return
    with right.container(key="club-upcoming", gap=None):
        st.html(f'<div class="kh-subtitle">Kommende frister{_icon("clock")}</div>')
        for item in future[1:4]:
            _shortcut(item, (
                f'<div class="kh-event">{sport_badge(item.manager.game, item.metadata)}'
                f'<div><strong>{escape(item.label)}</strong><small>{item.day(now)}</small></div>'
                f'<b>{item.close:%H.%M}</b>{_icon("next")}</div>'
            ), "event")


def render_games(rows: list[tuple[Schedule, ResolvedScope, ScopeOverview]], now: datetime) -> None:
    with st.container(key="club-games", gap=None):
        st.html('<div class="kh-grid kh-head"><span>Managerspil</span><span>Frist</span>'
                '<span>Hold du følger</span><span>Hold i alt</span><span>Lokale data</span></div>')
        for item, scope, summary in rows:
            _game_row(item, scope, summary, now)


def _game_row(item: Schedule, scope: ResolvedScope, summary: ScopeOverview, now: datetime) -> None:
    saved = f"Runde {summary.round_number}" if summary.round_number is not None else "Ingen runde"
    count = count_label(len(scope.groups), "konkurrence", "konkurrencer")
    deadline = f'<strong>{item.day(now)}</strong> {item.close:%H.%M}' if item.close else item.day(now)
    age = summary.oldest_capture
    total = format_integer(item.total_team_count) if item.total_team_count is not None else "–"
    status = "kh-attention" if summary.needs_update or summary.missing_teams or not age else "kh-current"
    stamp = f'<small>Ældst {age.astimezone():%d.%m. kl. %H.%M}</small>' if age else ""
    _shortcut(item, (
        f'<div class="kh-grid kh-row"><div class="kh-name">{sport_badge(item.manager.game, item.metadata)}'
        f'<div><strong>{escape(item.label)}</strong><small>{saved} · {count}</small></div></div>'
        f'<div class="kh-when">{deadline}</div>'
        f'<div class="kh-count">{len(scope.team_references)}<span> hold du følger</span></div>'
        f'<div class="kh-count">{total}<span> hold i alt</span></div>'
        f'<div class="kh-status {status}">{escape(summary.status)}{stamp}</div>{_icon("next")}</div>'
    ), "game")
