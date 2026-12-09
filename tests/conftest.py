"""Unit tests are offline. A developer's .env or shell may select a network provider; ignore it here."""

import os

os.environ["REVIEWBOT_PROVIDER"] = "mock"
os.environ.pop("REVIEWBOT_MODEL", None)
