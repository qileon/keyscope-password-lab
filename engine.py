"""Bounded, local guessing logic. No GUI, files, or network access."""

from dataclasses import dataclass
from itertools import product
from string import ascii_lowercase, ascii_uppercase, digits, punctuation
from threading import Event
from time import perf_counter, sleep
from typing import Callable


COMMON_PASSWORDS = (
    "123456", "password", "123456789", "12345678", "12345", "qwerty",
    "abc123", "password1", "111111", "123123", "admin", "letmein",
    "welcome", "monkey", "dragon", "football", "iloveyou", "hello123",
    "1234", "0000", "123", "test", "guest", "secret", "sunshine",
    "princess", "master", "login", "welcome1", "changeme", "passw0rd",
    "Password1", "Password123!", "qwerty123", "asdfgh", "zxcvbn",
    "654321", "121212", "112233", "7777777", "888888", "999999",
    "superman", "batman", "trustno1", "baseball", "summer", "winter",
    "hello", "hello1", "hello1234", "testing", "student", "university",
    "computer", "internet", "security", "password123", "welcome123",
    "000000", "101010", "pass123", "test123", "demo123",
)

CHARSETS = {"Digits (0–9)": digits, "Lowercase (a–z)": ascii_lowercase,
            "Digits + lowercase": digits + ascii_lowercase,
            "Letters + digits": digits + ascii_lowercase + ascii_uppercase,
            "Letters, digits + symbols": digits + ascii_lowercase + ascii_uppercase + punctuation}


@dataclass(frozen=True)
class Config:
    method: str = "brute_force"
    charset: str = "Digits (0–9)"
    max_length: int = 4
    max_attempts: int = 100_000
    max_seconds: float = 10.0
    custom_words: tuple[str, ...] = ()
    suffix_digits: int = 3

    def validate(self) -> None:
        if self.method not in ("dictionary", "brute_force", "word_number"):
            raise ValueError("Choose Dictionary Attack, Brute Force, or Word + number.")
        if self.charset not in CHARSETS:
            raise ValueError("Choose an available character set.")
        if type(self.max_length) is not int or not 1 <= self.max_length <= 12:
            raise ValueError("Maximum candidate length must be a whole number from 1 to 12.")
        if type(self.custom_words) is not tuple or len(self.custom_words) > 200 or any(
            not isinstance(word, str) or not 1 <= len(word) <= 128 for word in self.custom_words
        ):
            raise ValueError("Use up to 200 custom words, each 1 to 128 characters long.")
        if type(self.suffix_digits) is not int or not 1 <= self.suffix_digits <= 6:
            raise ValueError("Numeric suffix length must be from 1 to 6.")
        if self.method == "word_number" and not self.custom_words:
            raise ValueError("Add at least one base word for Word + number.")
        if type(self.max_attempts) is not int or not 1 <= self.max_attempts <= 1_000_000:
            raise ValueError("Maximum attempts must be a whole number from 1 to 1,000,000.")
        if not isinstance(self.max_seconds, (int, float)) or not 0.05 <= self.max_seconds <= 60:
            raise ValueError("Time limit must be a number from 0.05 to 60 seconds.")


@dataclass(frozen=True)
class Update:
    status: str  # running, found, not_found, stopped, error
    attempts: int
    elapsed: float
    candidate: str
    reason: str = ""
    message: str = ""

    @property
    def rate(self) -> float:
        return self.attempts / self.elapsed if self.elapsed > 0 else 0.0


def search_size(config: Config) -> int:
    if config.method == "dictionary":
        return len(dictionary_words(config))
    if config.method == "word_number":
        return len(tuple(dict.fromkeys(config.custom_words))) * (1 + sum(10 ** n for n in range(1, config.suffix_digits + 1)))
    size = len(CHARSETS[config.charset])
    return sum(size ** length for length in range(1, config.max_length + 1))


def search_space_warning(target: str, config: Config) -> str:
    if config.method == "word_number":
        return "Each supplied base word is tested alone, then with numeric suffixes. The target is never added automatically."
    if config.method != "brute_force":
        return ""
    problems = []
    if len(target) > config.max_length:
        problems.append(f"the password has {len(target)} characters, but the length limit is {config.max_length}")
    if any(char not in CHARSETS[config.charset] for char in target):
        problems.append("it contains characters outside the selected character set")
    if problems:
        return "This search cannot find the password: " + "; ".join(problems) + "."
    if search_size(config) > config.max_attempts:
        return "The search space exceeds the attempt budget. Only part of it may be tested."
    return ""


def guesses(config: Config):
    if config.method == "dictionary":
        yield from dictionary_words(config)
    elif config.method == "word_number":
        for word in dict.fromkeys(config.custom_words):
            yield word
            for length in range(1, config.suffix_digits + 1):
                for combination in product(digits, repeat=length):
                    yield word + "".join(combination)
    else:
        alphabet = CHARSETS[config.charset]
        for length in range(1, config.max_length + 1):
            for combination in product(alphabet, repeat=length):
                yield "".join(combination)


def dictionary_words(config: Config) -> tuple[str, ...]:
    return tuple(dict.fromkeys(COMMON_PASSWORDS + config.custom_words))


def run_search(target: str, config: Config, stop: Event,
               publish: Callable[[Update], None]) -> Update:
    """Every counted attempt is a real equality test against the supplied target.

    Progress is published at most 20 times/sec, plus start and final updates.
    The worker yields every 256 guesses and checks cancellation and both limits
    before each guess. Large search spaces are generated lazily, never stored.
    """
    config.validate()
    if not isinstance(target, str) or not target:
        raise ValueError("Enter a non-empty test password.")
    if len(target) > 128:
        raise ValueError("Use a test password of at most 128 characters.")
    started = perf_counter()
    attempts = 0
    candidate = ""
    last_publish = started

    def update(status, reason="", message=""):
        snapshot = Update(status, attempts, perf_counter() - started, candidate, reason, message)
        publish(snapshot)
        return snapshot

    update("running")
    # Deliberately skip an impossible brute-force search; disclose zero attempts.
    if stop.is_set():
        return update("stopped", "user_stop", "Stopped by the user.")
    if config.method == "brute_force" and (
        len(target) > config.max_length or any(c not in CHARSETS[config.charset] for c in target)
    ):
        return update("not_found", "outside_space", search_space_warning(target, config)
                      + " No guesses were executed.")

    for proposed in guesses(config):
        if stop.is_set():
            return update("stopped", "user_stop", "Stopped by the user.")
        if perf_counter() - started >= config.max_seconds:
            return update("not_found", "time_limit", "Time limit reached; the remaining candidates were not tested.")
        if attempts >= config.max_attempts:
            return update("not_found", "attempt_limit", "Attempt limit reached; the remaining candidates were not tested.")
        candidate = proposed
        attempts += 1
        matched = candidate == target
        if matched:
            return update("found", "match", "The last candidate matched the test password exactly.")
        now = perf_counter()
        if now - last_publish >= 0.05:
            update("running")
            last_publish = now
        if attempts % 256 == 0:
            sleep(0.001)  # A short yield keeps CPU use bounded during the demonstration.
    return update("not_found", "exhausted", "Every candidate in this configured search was tested without a match.")
