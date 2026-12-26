"""Run: python -m tests.test_playlists"""
import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import radio.audio as audio


def page(script_id: str, data: dict) -> str:
    return (
        '<meta property="og:title" content="Tom &amp; Co on Apple\xa0Music">'
        f'<script type="application/json" id="{script_id}">{json.dumps(data)}</script>'
    )


def spotify_page(entity: dict) -> str:
    return page("__NEXT_DATA__", {"props": {"pageProps": {"state": {"data": {"entity": entity}}}}})


SPOTIFY = spotify_page({
    "type": "playlist", "name": "Mix",
    "trackList": [
        {"title": "One", "subtitle": "Ann,\xa0Bob", "duration": 61000, "uri": "spotify:track:aaa"},
        {"title": "Two", "subtitle": "Cat", "duration": 5000, "uri": "spotify:track:bbb"},
    ],
})
SPOTIFY_TRACK = spotify_page(
    {"type": "track", "name": "Solo", "artists": [{"name": "Ann"}], "duration": 1000, "uri": "spotify:track:c"}
)
APPLE = page("serialized-server-data", {"data": [{"data": {"sections": [{"items": [
    {"title": t, "artistName": "Dee", "duration": 1000,
     "contentDescriptor": {"kind": "song", "identifiers": {"storeAdamID": i}, "url": f"https://music.apple.com/{i}"}}
    for t, i in (("Red", "11"), ("Blue", "22"))
]}, {"items": [{"title": "More by Dee", "artistName": "Dee", "contentDescriptor": {"kind": "album"}}]}]}}]})
FLAT = {"title": "List", "entries": [
    {"title": "[Private video]", "url": "https://youtu.be/p"},
    {"title": "Song", "url": "https://youtu.be/s", "duration": 9},
    {"title": None, "url": "https://soundcloud.com/x/city-ports"},
]}


async def main():
    me = MagicMock()
    single = AsyncMock(side_effect=lambda q, r: audio.Song({"title": q, "stream_url": "s", "url": q}, r))
    fetch = AsyncMock()
    ytdl = MagicMock()
    ytdl.extract_info.return_value = FLAT
    with patch.multiple(audio, extract_song=single, _fetch_page=fetch, ytdl_playlist=ytdl):
        fetch.return_value = SPOTIFY
        songs, name = await audio.extract_songs("https://open.spotify.com/intl-de/playlist/abc?si=1", me)
        assert fetch.await_args.args == ("https://open.spotify.com/embed/playlist/abc",)
        assert name == "Mix" and [(s.query, s.duration, s.stream_url) for s in songs] == [("One Ann", 61, ""), ("Two Cat", 5, "")]
        single.assert_not_awaited()  # nothing is resolved up front

        fetch.return_value = SPOTIFY_TRACK
        songs, name = await audio.extract_songs("https://open.spotify.com/track/c", me)
        assert name is None and songs[0].title == "Solo Ann" and songs[0].stream_url

        fetch.return_value = APPLE
        songs, name = await audio.extract_songs("https://music.apple.com/in/playlist/x/pl.1", me)
        assert name == "Tom & Co" and [s.query for s in songs] == ["Red Dee", "Blue Dee"]
        songs, name = await audio.extract_songs("https://music.apple.com/in/album/x/1?i=22", me)
        assert name is None and songs[0].title == "Blue Dee"

        for link in ("https://music.youtube.com/playlist?list=PL1", "https://soundcloud.com/x/sets/y"):
            songs, name = await audio.extract_songs(link, me)
            assert name == "List" and [s.title for s in songs] == ["Song", "City Ports"]

        # A video link is one song even when YouTube tacks a list on; so is a plain search.
        for query in ("https://www.youtube.com/watch?v=a&list=RDa", "my playlist/ song"):
            songs, name = await audio.extract_songs(query, me)
            assert name is None and songs[0].title == query

        fetch.return_value = "<html>private</html>"
        assert await audio.extract_songs("https://open.spotify.com/playlist/private", me) == ([], None)
    print("ok")


if __name__ == "__main__":
    asyncio.run(main())
