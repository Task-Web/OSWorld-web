"""Business clock publisher entrypoint re-exported from rental_web_core."""

from rental_web_core.business_clock import *  # noqa: F401,F403
from rental_web_core.business_clock import main

if __name__ == "__main__":
    main()
