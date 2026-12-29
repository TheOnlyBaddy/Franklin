"""Run: python -m tests.audit.site <port>   The real website with a fake Discord and a temporary database, for browser tests. Prints a staff session cookie."""
import asyncio
import logging
import sys

from tests import test_web_data as T  # sets DATABASE_URL to a temporary SQLite file first
from tests.test_web_auth import MIRA, auth, make_session

import config
from database import db


async def main():
    from aiohttp.test_utils import TestServer
    from tests.test_web_auth import SETTINGS, main_py_app
    from unittest.mock import patch
    import os
    port = int(sys.argv[1])
    logging.disable(logging.CRITICAL)
    config.GUILD_ID, config.ALL_STAFF, config.Roles.GENTLEMEN = T.GUILD, {T.BOSS_ROLE}, T.MEMBER_ROLE
    await db.setup()
    with patch.dict(os.environ, {**SETTINGS, "DASHBOARD_BASE_URL": f"http://localhost:{port}"}):
        async with T.Estate() as estate:
            await T.add(*T.everything())
            server = TestServer(await main_py_app(estate.bot), host="127.0.0.1", port=port)
            await server.start_server()
            print(auth.SESSION_COOKIE, make_session(MIRA), flush=True)
            await asyncio.sleep(540)


asyncio.run(main())
