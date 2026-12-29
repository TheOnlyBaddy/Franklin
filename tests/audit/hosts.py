"""Run: python -m tests.audit.hosts   Two hosts that share one throwaway PostgreSQL. Nothing here can log in to Discord."""
import asyncio
import contextvars
import logging
import time
from datetime import datetime, timedelta
from types import SimpleNamespace

from tests.audit import estate as E  # first: it keeps the real database and the internet out of reach
from database import db, failover, models as M
from sqlalchemy import select, update

host, ahead = contextvars.ContextVar("host"), contextvars.ContextVar("ahead", default=0)
failover.get_instance_info = lambda: (host.get(), failover.HOST_PRIORITIES[host.get()])
real_datetime = datetime


class HostClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return real_datetime.now(tz) + timedelta(seconds=ahead.get())


failover.datetime = HostClock


class Bot:
    def __init__(self):
        self.closed, self.ws, self.voice_clients = False, SimpleNamespace(open=True), []

    def is_closed(self):
        return self.closed

    def is_ready(self):
        return not self.closed

    async def close(self):
        self.closed = True


def on(name, work, seconds_ahead=0):
    def start():
        host.set(name), ahead.set(seconds_ahead)
        return asyncio.create_task(work)
    return contextvars.copy_context().run(start)


async def lock_is(name, old):
    async with await db.get_session() as s:
        await s.execute(update(M.BotLeaderLock).values(leader_name=name, last_heartbeat=real_datetime.utcnow() - timedelta(seconds=old)))
        await s.commit()


async def leader():
    async with await db.get_session() as s:
        return await s.scalar(select(M.BotLeaderLock.leader_name))


async def main():
    logging.disable(logging.CRITICAL)
    await E.throwaway_postgres()
    await db.setup()
    print("1. empty database: homedroid", await on("homedroid", failover.wait_for_leadership()), "| leader:", await leader())

    tablet = Bot()
    beat = on("homedroid", failover.start_heartbeat_loop(tablet))
    standby = []
    waiting = on("local", failover.wait_for_leadership(lambda: standby.append(1)))
    await asyncio.sleep(18)
    print("2. local starts while homedroid runs: on standby", bool(standby), "| took over:", waiting.done())
    beat.cancel()  # the tablet dies without a word
    begin = time.monotonic()
    result = await asyncio.wait_for(waiting, 40)
    print(f"3. homedroid dies: local took over after {time.monotonic() - begin:.0f}s", result, "| leader:", await leader())

    pc = Bot()
    beat = on("local", failover.start_heartbeat_loop(pc))
    waiting = on("homedroid", failover.wait_for_leadership())
    await asyncio.sleep(11)
    print("4. homedroid is back: waits", not waiting.done())
    begin = time.monotonic()
    await on("local", failover.release_leadership())
    beat.cancel()
    await asyncio.wait_for(waiting, 40)
    print(f"5. local gives up its place: homedroid leads after {time.monotonic() - begin:.0f}s")

    both, unsafe = 0, 0
    for _ in range(30):
        await lock_is("homedroid", 60)
        a, b = on("homedroid", failover.wait_for_leadership()), on("local", failover.wait_for_leadership())
        await asyncio.wait([a, b], timeout=1)
        both += a.done() and b.done()
        a.cancel(), b.cancel()
    print(f"6. the lock is old and both hosts start at the same moment: both became the active bot in {both} of 30 tries")

    await lock_is("homedroid", 60)
    a, b = on("homedroid", failover.wait_for_leadership()), on("local", failover.wait_for_leadership())
    await asyncio.wait([a, b], timeout=1)
    bots = Bot(), Bot()
    begin = time.monotonic()
    beats = on("homedroid", failover.start_heartbeat_loop(bots[0])), on("local", failover.start_heartbeat_loop(bots[1]))
    while not any(x.closed for x in bots) and time.monotonic() - begin < 20:
        await asyncio.sleep(0.2)
    print(f"7. if both are active: one stops after {time.monotonic() - begin:.0f}s, closed: homedroid {bots[0].closed}, local {bots[1].closed}")
    [x.cancel() for x in beats]

    for skew in (10, 20):
        await lock_is("homedroid", 0)
        tablet = Bot()
        beat = on("homedroid", failover.start_heartbeat_loop(tablet))
        waiting = on("local", failover.wait_for_leadership(), skew)
        await asyncio.sleep(12)
        print(f"8. local's clock is {skew}s ahead, homedroid is healthy: local took over {waiting.done()}, homedroid was shut down {tablet.closed}")
        beat.cancel(), waiting.cancel()


asyncio.run(main())
