"""Run: python -m tests.test_music_player"""
import asyncio
import threading
import types
from unittest.mock import AsyncMock, MagicMock, patch

import cogs.music as music
import radio.manager as manager
from radio.audio import Song


class FakeVoice:
    """Mimics py-cord: stop() returns at once, `after` fires later from another thread."""

    def __init__(self):
        self.after, self.paused, self.log = None, False, []
        self.channel = types.SimpleNamespace(id=1)

    def is_connected(self):
        return "left" not in self.log

    def is_playing(self):
        return self.after is not None and not self.paused

    def is_paused(self):
        return self.after is not None and self.paused

    def play(self, source, after):
        self.after, self.paused = after, False
        self.log.append(source.title)

    def stop(self, error=None):
        after, self.after = self.after, None
        if after:
            threading.Timer(0.02, after, (error,)).start()

    async def disconnect(self, **_):
        await asyncio.sleep(0)
        self.log.append("left")


def make_song(title):
    return Song({"title": title, "stream_url": title, "url": title}, MagicMock())


def make_ctx():
    async def slow_reply(**_):
        await asyncio.sleep(0.1)  # Discord round trip: the worker starts the track meanwhile

    ctx = MagicMock(respond=AsyncMock())
    ctx.interaction.edit_original_response = AsyncMock(side_effect=slow_reply)
    ctx.interaction.delete_original_response = AsyncMock(side_effect=slow_reply)
    return ctx


def make_franklin():
    player = music.FranklinRecordsPlayer(MagicMock(loop=asyncio.get_running_loop()))
    player.ensure_voice = AsyncMock(return_value=True)
    return player


def make_station():
    station = manager.RadioStationBot(
        dict(id="t", name="T", freq="1", host="h", genre="g", colour=0, logo_url="", channel_id=1, token="x")
    )
    station.loop = asyncio.get_running_loop()
    station.wait_until_ready = station.ensure_voice_connection = AsyncMock()
    station.is_closed = lambda: False
    return station


async def check_player(player, worker):
    voice = player.voice_client = FakeVoice()
    player.count_human_listeners = lambda *a: 1
    player._broadcast_now_playing = AsyncMock()
    task = asyncio.create_task(worker())
    player._worker_task = task
    ctx = make_ctx()

    await player.handle_play(ctx, "A")
    await asyncio.sleep(2.3)
    assert player.current_song and player.current_song.title == "A", "bot forgot the playing track"
    ctx.interaction.delete_original_response.assert_awaited_once()  # only the music bot's card stays
    ctx.interaction.edit_original_response.assert_not_awaited()
    player._broadcast_now_playing.assert_awaited_once()
    await player.handle_play(ctx, "B")
    await asyncio.sleep(2.3)
    assert voice.log == ["A"], f"queueing B interrupted A: {voice.log}"

    # Skip must advance even when paused and looping.
    player.loop_mode, voice.paused = True, True
    assert player.skip()
    await asyncio.sleep(0.2)
    assert voice.log == ["A", "B"], voice.log

    # A looping track that keeps failing is retried once, then dropped.
    for _ in range(3):
        voice.stop(RuntimeError("dead stream"))
        await asyncio.sleep(0.2)
    assert voice.log == ["A", "B", "B"], voice.log
    assert player.current_song is None

    # A playlist plays in order, and the next song is resolved before its turn.
    voice.log.clear()
    player.loop_mode = False
    await player.handle_play(ctx, "playlist")
    await asyncio.sleep(2.3)
    assert voice.log == ["X"] and [s.title for s in player.queue] == ["Y", "Z"], voice.log
    voice.stop()
    await asyncio.sleep(0.2)
    assert voice.log == ["X", "Y"], voice.log

    # Discord rejects an embed whose text is too long, so the Queue button must stay within limits.
    for _ in range(100):
        song = make_song("T" * 150)
        song.url, song.requester.display_name = "https://open.spotify.com/track/" + "x" * 22, "n" * 32
        player.queue.append(song)
    embed = player.get_queue_embed()
    assert len(embed.description) <= 4096 and "Up Next" in embed.description and not embed.fields
    task.cancel()


async def check_disconnect_from_own_task(attr):
    player = make_franklin()
    voice = player.voice_client = FakeVoice()
    task = asyncio.create_task(player.disconnect())
    setattr(player, attr, task)
    await asyncio.wait([task])
    assert voice.log == ["left"] and player.voice_client is None, f"{attr}: bot never left"


async def check_song_survives_failed_connect():
    player = make_franklin()
    player.count_human_listeners = lambda *a: 1
    player.current_channel = MagicMock()
    player.ensure_voice = AsyncMock(return_value=False)
    player.queue.append(make_song("A"))
    task = asyncio.create_task(player._player_worker())
    await asyncio.sleep(0.1)
    assert [s.title for s in player.queue] == ["A"], "song lost when voice was not connected"
    task.cancel()


async def check_old_cards_removed():
    def message(author, button=None, title=None):
        row = types.SimpleNamespace(children=[types.SimpleNamespace(custom_id=button)])
        return types.SimpleNamespace(
            author=types.SimpleNamespace(id=author), components=[row] if button else [],
            embeds=[types.SimpleNamespace(title=title)] if title else [], delete=AsyncMock(),
        )

    old = [message(1, "radio_skip"), message(1, "fr_skip"), message(1, title="⏹️  Playback Stopped · X")]
    keep = [message(2, "radio_skip"), message(1, title="Something else"), message(1, "ops_btn")]

    async def history(**_):
        for msg in old + keep:
            yield msg

    await manager.delete_old_cards(
        types.SimpleNamespace(author=types.SimpleNamespace(id=1), channel=types.SimpleNamespace(history=history))
    )
    assert all(m.delete.await_count == 1 for m in old), "old card left behind"
    assert not any(m.delete.await_count for m in keep), "deleted someone else's or an unrelated message"


async def main():
    async def extract(query, _requester):
        if query == "playlist":
            songs = [make_song(t) for t in "XYZ"]
            for song in songs:
                song.stream_url = ""  # playlist songs are resolved later
            return songs, "My Mix"
        return [make_song(query)], None

    def source(url, duration=0):
        return types.SimpleNamespace(title=url, frames_sent=5)

    async def refresh(song):
        song.stream_url = song.title
        return song

    fakes = dict(extract_songs=extract, create_audio_source=source, refresh_song_stream=refresh)
    with patch.multiple(music, **fakes), patch.multiple(manager, **fakes):
        franklin, station = make_franklin(), make_station()
        checks = {
            "franklin": check_player(franklin, franklin._player_worker),
            "station": check_player(station, station._player_worker),
            "idle leave": check_disconnect_from_own_task("_idle_disconnect_task"),
            "empty-vc leave": check_disconnect_from_own_task("_worker_task"),
            "old cards": check_old_cards_removed(),
            "failed connect": check_song_survives_failed_connect(),
        }
        results = await asyncio.gather(*checks.values(), return_exceptions=True)
    failed = False
    for name, result in zip(checks, results):
        print(f"{name}: {'ok' if result is None else repr(result)}")
        failed |= result is not None
    assert not failed


if __name__ == "__main__":
    asyncio.run(main())
