"""Talking to non-player characters on a map.

``register_npc`` connects a character to its dialogue. Nothing is muted by
default: the game names the sounds to mute for the length of a talk, and can
do anything else through ``on_start`` and ``on_end``.
"""

from typing import Callable, Iterable, Optional, Sequence, Union
import logging

from sonartk.orchestration.dialogue import Dialogue, DialogueController
from sonartk.orchestration.map_play_session import MapPlaySession
from sonartk.orchestration.paged_text_state import (
    DEFAULT_CONTINUE_KEYS,
    KeyBinding,
    PagedTextState,
)
from sonartk.sound.openal_lite.openal import Player
from sonartk.sound.paused_audio import PausedAudio
from sonartk.ui.element import Menu
from sonartk.util import Coordinates

logger = logging.getLogger(__name__)

# An object sound key, or a player.
MuteTarget = Union[str, Player]
MuteTargets = Union[Iterable[MuteTarget], Callable[[], Iterable[MuteTarget]]]


def _players_to_mute(
    session: MapPlaySession, targets: Iterable[MuteTarget]
) -> list[Player]:
    players = []
    for target in targets:
        if not isinstance(target, str):
            players.append(target)
        elif target in session.objects.players:
            players.append(session.objects.players[target])
        else:
            logger.warning(
                "No object sound %r to mute on %s; ignoring it.",
                target,
                session.screen_key,
            )
    return players


def register_npc(
    session: MapPlaySession,
    *,
    name: str,
    coordinates: Coordinates,
    dialogue: Dialogue,
    speaker: str,
    introduction: Optional[str] = None,
    footprint: tuple[Coordinates, ...] = (),
    continue_keys: Sequence[KeyBinding] = DEFAULT_CONTINUE_KEYS,
    on_page_change: Optional[Callable[[PagedTextState, int], None]] = None,
    configure_menu: Optional[Callable[[Menu], None]] = None,
    mute: MuteTargets = (),
    on_start: Optional[Callable[[], None]] = None,
    on_end: Optional[Callable[[], None]] = None,
) -> DialogueController:
    """Let the player talk to a character by interacting with its tiles.

    Args:
        session: The map session the character is on. It removes the
            dialogue states when it is released.
        name: The character's object name, unique on the map.
        coordinates: Where the character stands.
        dialogue: The conversation to play.
        speaker: Spoken before the first page of every node.
        introduction: Spoken instead of ``speaker`` before the first node
            only.
        footprint: Every tile of a character larger than one tile.
        continue_keys: Keys that page through text.
        on_page_change: Called when a page advances.
        configure_menu: Called once with the reply menu.
        mute: Sounds to mute during the talk, as object sound keys, players,
            or both. Pass a callable returning them to choose when the talk
            starts, for sounds created later. Playing sounds are paused and
            resume when the talk ends. A key with no object sound is logged
            as a warning and ignored.
        on_start: Called when the player starts the talk, before the first
            page.
        on_end: Called when the talk ends.
    """
    if not callable(mute):
        targets = (mute,) if isinstance(mute, str) else tuple(mute)
        mute = lambda: targets  # noqa: E731
    muted = PausedAudio()

    def end() -> None:
        muted.resume()
        if on_end is not None:
            on_end()

    controller = DialogueController(
        window=session.window,
        state_key=f"{session.screen_key}:talk:{name}",
        return_state_key=session.screen_key,
        dialogue=dialogue,
        speaker=speaker,
        introduction=introduction,
        continue_keys=continue_keys,
        on_page_change=on_page_change,
        configure_menu=configure_menu,
        on_end=end,
    )
    session.own_state_key(controller.text_key)
    session.own_state_key(controller.reply_key)

    def talk() -> bool:
        muted.pause(_players_to_mute(session, mute()))
        try:
            if on_start is not None:
                on_start()
            controller.start()
        except Exception:
            muted.resume()
            raise
        return True

    session.interaction.register_action(
        name, coordinates, talk, footprint=footprint
    )
    return controller
