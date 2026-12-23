"""Protection for the public site: request limits, the spending cap and memory."""

import threading
import time

import pytest

from app import limits, security
from app.agent import llm
from app.config import settings
from tests.test_llm import ask, piece, provider

WRONG = {"email": "nobody@example.com", "password": "guess"}


def test_password_guessing_is_slowed_down(browser, monkeypatch):
    answers = [browser.post("/api/auth/login", json=WRONG).status_code for _ in range(21)]
    assert answers == [401] * 20 + [429]
    # Other endpoints have their own counter.
    profile = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500}
    assert browser.post("/api/eval/token", json=profile).status_code == 200
    # After the window everything is forgotten.
    later = time.monotonic() + limits.WINDOW + 1
    monkeypatch.setattr(limits.time, "monotonic", lambda: later)
    assert browser.post("/api/auth/login", json=WRONG).status_code == 401


@pytest.mark.anyio
async def test_after_the_daily_budget_only_the_free_model_is_used(monkeypatch):
    paid, free = provider("paid", piece("Paid")), provider("free", piece("Free"), price=0)
    message, *_ = await ask(monkeypatch, paid, free)
    assert message["content"] == "Paid"
    llm._spent_usd[llm.date.today()] = settings.daily_llm_budget_usd
    message, *_ = await ask(monkeypatch, paid, free)
    assert message["content"] == "Free"


def test_only_two_passwords_are_hashed_at_once(monkeypatch):
    running, most = 0, 0
    lock = threading.Lock()

    class SlowHasher:
        def hash(self, _):
            nonlocal running, most
            with lock:
                running += 1
                most = max(most, running)
            time.sleep(0.02)
            with lock:
                running -= 1

    monkeypatch.setattr(security, "_hasher", SlowHasher())
    threads = [threading.Thread(target=security.hash_password, args=("x",)) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert most == 2
