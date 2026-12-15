"""Pause active gameplay players without restarting their sounds."""

from collections.abc import Iterable
from typing import Callable

from sonartk.sound import sound_manager
from sonartk.sound.openal_lite.openal import Player


class PausedAudio:
    def __init__(
        self,
        resolve_player: Callable[[Player], Player] | None = None,
    ) -> None:
        self._players: list[Player] = []
        self._resolve_player = (
            resolve_player or sound_manager.resolve_recovered_player
        )

    def pause(self, players: Iterable[Player]) -> None:
        seen = {id(player) for player in self._players}
        for player in players:
            if id(player) not in seen and player.playing():
                seen.add(id(player))
                player.pause()
                self._players.append(player)

    def resume(self) -> None:
        for player in self._players:
            self._resolve_player(player).play()
        self._players.clear()

    def stop(self) -> None:
        for player in self._players:
            self._resolve_player(player).stop()
        self._players.clear()
