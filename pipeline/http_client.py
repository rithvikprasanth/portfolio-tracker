"""Polite, retrying access to the free data sources."""
import logging
import time

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger(__name__)

TIMEOUT_SECONDS = 30
PAUSE_BETWEEN_CALLS_SECONDS = 1.0


def make_session():
    """A requests session that retries failed calls, waiting 1s, 2s, 4s (exponential backoff).

    It retries network errors and "busy" answers (429 and 5xx), but not 404:
    a wrong scheme code won't start working if we ask again.
    """
    retry = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504],
                  allowed_methods=["GET"])
    session = requests.Session()
    session.headers["User-Agent"] = "portfolio-tracker/0.1 (student project)"
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


session = make_session()


def polite_pause():
    """Wait a moment between calls so we don't hammer free public APIs."""
    time.sleep(PAUSE_BETWEEN_CALLS_SECONDS)


def call_with_retries(func, description, attempts=3, retry_on=Exception, give_up_on=()):
    """Call func(). If it raises, wait 2s, 4s, ... and try again, up to `attempts` times.

    Used for yfinance, which has its own web code that our session can't wrap.
    Exceptions listed in give_up_on are re-raised at once (they are answers, not glitches).
    """
    for attempt in range(1, attempts + 1):
        try:
            return func()
        except give_up_on:
            raise
        except retry_on as error:
            if attempt == attempts:
                raise
            wait = 2 ** attempt
            log.warning("%s failed (%s). Retry %d of %d in %ds",
                        description, error, attempt, attempts - 1, wait)
            time.sleep(wait)
