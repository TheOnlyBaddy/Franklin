"""Run: python -m tests.test_tts"""
import asyncio
import types
from unittest.mock import MagicMock, patch

import cogs.tts as tts
import radio.audio as audio


class FakeVoice:
    """Each line "plays" for 0.3s."""

    def __init__(self, members):
        self.channel = types.SimpleNamespace(id=1, name="vc", members=members)
        self.playing, self.played = False, 0

    def is_connected(self):
        return True

    def is_playing(self):
        return self.playing

    def is_paused(self):
        return False

    def play(self, source):
        assert not self.playing, "two lines spoken at once"
        assert source.ready, "must prebuffer before play(), or the first words are lost"
        self.playing, self.played = True, self.played + 1
        asyncio.get_running_loop().call_later(0.3, setattr, self, "playing", False)


async def main():
    started = []

    class FakeCommunicate:
        def __init__(self, text, voice):
            self.text = text

        async def stream(self):
            started.append(self.text)
            yield {"type": "audio", "data": b"one"}
            await asyncio.sleep(0.05)
            if "boom" in self.text:
                raise RuntimeError("edge-tts down")
            yield {"type": "audio", "data": b"two"}

    def message(author, text):
        return MagicMock(author=author, content=text, guild=MagicMock(id=9), channel=MagicMock(id=1))

    ann = MagicMock(id=1, bot=False, display_name="Ann")
    bob = MagicMock(id=2, bot=False, display_name="Bob")

    class FakeSource:
        frames_sent, seconds_sent, ready = 5, 0.1, False

        def __init__(self, *_a, **_k):
            pass

        def prebuffer(self):
            self.ready = True


    with patch.object(tts.edge_tts, "Communicate", FakeCommunicate), patch.object(audio, "StreamAudioSource", FakeSource):
        # Audio is readable before generation ends, and a failure still ends the stream.
        speech = tts.SpeechStream("boom", "v", asyncio.Semaphore(2))
        await asyncio.sleep(0.01)
        assert speech.read() == b"one" and not speech.task.done()
        await speech.task
        assert speech.read() == b"" and isinstance(speech.error, RuntimeError)
        started.clear()

        cog = tts.TTSCog(MagicMock())
        voice = FakeVoice([ann, bob])
        session = cog.sessions[9] = tts.TTSSession(voice, 1)
        worker = asyncio.create_task(cog._queue_worker(9))
        for author, text in ((ann, "hi"), (ann, "again"), (bob, "yo")):
            await cog.on_message(message(author, text))
        await asyncio.sleep(0.2)
        assert voice.played == 1 and len(started) == 3, "later lines must generate while the first plays"
        assert started == ["Ann says: hi", "again", "Bob says: yo"], started
        await asyncio.sleep(1)
        assert voice.played == 3 and session.queue.empty()
        worker.cancel()
    print("ok")


if __name__ == "__main__":
    asyncio.run(main())
