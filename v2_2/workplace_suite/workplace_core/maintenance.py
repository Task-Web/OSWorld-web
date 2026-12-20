"""Product maintenance only; scenario clocks and NPCs belong to the caller."""

import logging
import os
import time

from workplace_core.db import Conflict, transaction
from teams_workplace_web.sharing import expire
from teams_workplace_web.calls import expire as expire_calls


def maintain(store):
    expire(store)
    expire_calls(store)


def tick(run):
    with transaction(run, True) as store:
        maintain(store)


if __name__ == "__main__":
    while True:
        try:
            tick(os.environ["WORKPLACE_RUN"])
        except Conflict:
            pass
        except Exception:
            logging.exception("Workplace maintenance failed")
        time.sleep(1)
