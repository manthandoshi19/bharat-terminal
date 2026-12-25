from collections.abc import Callable
from ipaddress import IPv4Address, IPv6Address
import os
import re
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Clearly fake development-only fallback. Non-development environments must
# provide a real secret through JWT_SECRET_KEY or startup fails.
DEV_JWT_SECRET_KEY = "dev-only-insecure-jwt-secret-change-me"
MIN_JWT_SECRET_LENGTH = 32
MAX_JWT_SECRET_LENGTH = 4096
_MIN_JWT_SECRET_DISTINCT_CHARACTERS = 6
_MIN_SEQUENTIAL_RUN_LENGTH = 8
_MIN_SEQUENCE_MARK_LENGTH = 3
_MIN_REPEATED_CHARACTER_RUN_LENGTH = 3
_MIN_KEYBOARD_RUN_LENGTH = 4
_NGRAM_MARK_LENGTH = 4
_MAX_NEAR_PERIOD_DEVIATIONS = 2
_NEAR_PERIOD_REPETITION_FACTORS = (2, 3, 4, 5, 6, 7, 8)
_COMMON_WEAK_BASES = (
    "password",
    "passwd",
    "passw0rd",
    "p@ssw0rd",
    "secret",
    "admin",
    "administrator",
    "welcome",
    "letmein",
    "root",
    "guest",
    "qwerty",
    "changeme",
    "default",
    "login",
    "master",
)
_INSECURE_JWT_SECRET_KEYS = {
    DEV_JWT_SECRET_KEY.lower(),
    "replace-with-a-strong-random-secret-key",
    "dev-only-insecure-change-me-generate-a-real-secret",
    "secret",
    "password",
    "changeme",
    "change-me",
    "your-secret-key",
    "jwt-secret",
    "jwt-secret-key",
    "your-secret-key-here",
    "change-me-in-production",
    "secret-key",
    "development-secret",
    "dev-secret",
    "test-secret",
    "default-secret",
}
_JWT_PLACEHOLDER_PATTERNS = (
    "change-me",
    "change_me",
    "changeme",
    "replace-me",
    "replace_me",
    "replace-with",
    "replace_with",
    "placeholder",
    "dev-only",
    "insecure",
    "your-secret",
    "your_secret",
    "secret-key",
    "secret_key",
    "jwt-secret",
    "jwt_secret",
    "example",
    "sample",
    "dummy",
    "not-a-real",
    "not_real",
    "todo",
    "fixme",
)
_DEVELOPMENT_ENVIRONMENTS = {"development", "dev", "test", "testing"}
_KEYBOARD_ROWS = (
    "`1234567890-=",
    "qwertyuiop[]\\",
    "asdfghjkl;'",
    "zxcvbnm,./",
)


def _build_keyboard_neighbors() -> set[tuple[str, str]]:
    neighbors: set[tuple[str, str]] = set()

    def add_pair(first: str, second: str) -> None:
        neighbors.add((first, second))
        neighbors.add((second, first))

    for sequence in _KEYBOARD_ROWS:
        for first, second in zip(sequence, sequence[1:]):
            add_pair(first, second)

    # Adjacent rows are staggered. Treat keys in nearby columns (including
    # diagonals) as neighbors so alternating paths such as q1w2e3r4... form
    # one continuous keyboard walk.
    for upper, lower in zip(_KEYBOARD_ROWS, _KEYBOARD_ROWS[1:]):
        for upper_index, upper_key in enumerate(upper):
            lower_start = max(0, upper_index - 1)
            lower_end = min(len(lower), upper_index + 2)
            for lower_index in range(lower_start, lower_end):
                add_pair(upper_key, lower[lower_index])

    return neighbors


_KEYBOARD_NEIGHBORS = _build_keyboard_neighbors()


def _normalize_origin(origin: str, *, development: bool) -> str:
    # Reject characters that URL parsers may silently strip or reinterpret.
    if not origin.isascii() or not origin.isprintable() or any(
        char in origin for char in " ?#@%*\\"
    ):
        raise ValueError
    url = urlsplit(origin)
    if url.scheme != "https" and not (development and url.scheme == "http"):
        raise ValueError
    host = url.hostname
    if not host or url.path or url.netloc.endswith(":"):
        raise ValueError
    port = url.port  # Also rejects non-numeric and out-of-range ports.
    if port == 0:
        raise ValueError
    if ":" in host:
        canonical = f"[{IPv6Address(host)}]"
        authority = f"[{host}]"
    else:
        labels = host.removesuffix(".").split(".")
        if len(host.rstrip(".")) > 253 or any(
            not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            for label in labels
        ):
            raise ValueError
        # Browsers can interpret numeric host suffixes as noncanonical IPv4.
        if re.fullmatch(r"[0-9]+|0x[0-9a-f]*", labels[-1]):
            IPv4Address(host)
        canonical = authority = host
    if port is not None:
        authority += f":{port}"
    if url.netloc.lower() != authority:
        raise ValueError
    if port is not None and port != (443 if url.scheme == "https" else 80):
        canonical += f":{port}"
    return f"{url.scheme}://{canonical}"


def _parse_origins(value: str | None, *, development: bool) -> list[str]:
    if value is None and development:
        return ["http://localhost:5173"]
    try:
        origins = [
            _normalize_origin(item.strip(" "), development=development)
            for item in (value or "").split(",")
        ]
    except ValueError:
        raise ValueError(
            "ALLOWED_ORIGINS requires explicit, comma-separated origins "
            "(HTTPS only outside development and testing)"
        ) from None
    return list(dict.fromkeys(origins))


class Settings(BaseSettings):
    app_name: str = "Bharat Terminal"
    allowed_origins: str | None = None
    database_url: str = "sqlite:///./bharat_terminal.db"
    sql_echo: bool = False

    # Authentication / JWT (Phase 3)
    # Fields are ordered so security validation can run on the non-secret
    # environment field; validation errors then never carry the raw secret.
    jwt_secret_key: SecretStr | None = Field(default=None, repr=False)
    jwt_algorithm: str = "HS256"
    environment: str | None = Field(default=None, validate_default=True)
    session_cookie_secure: bool = True
    access_token_expire_minutes: int = Field(default=15, gt=0)

    # Server-managed authentication sessions (M11)
    session_absolute_lifetime_minutes: int = Field(default=7 * 24 * 60, gt=0)
    session_idle_timeout_minutes: int = Field(default=24 * 60, gt=0)

    # Authentication rate limiting (Phase 3)
    auth_rate_limit_max_requests: int = Field(default=5, gt=0)
    auth_rate_limit_window_seconds: int = Field(default=60, gt=0)

    # Assistant chat rate limiting (Phase 4)
    assistant_rate_limit_max_requests: int = Field(default=20, gt=0)
    assistant_rate_limit_window_seconds: int = Field(default=60, gt=0)

    # Gemini AI (Backend only; never expose to frontend or logs)
    gemini_api_key: str | None = Field(default=None, repr=False)
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: int = Field(default=30, gt=0, le=120)
    gemini_max_output_tokens: int = Field(default=1024, gt=0, le=8192)

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    @field_validator("jwt_secret_key")
    @classmethod
    def _normalize_jwt_secret(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return None
        return SecretStr(value.get_secret_value().strip())

    @field_validator("environment")
    @classmethod
    def _validate_environment_and_security(
        cls,
        value: str | None,
        info: ValidationInfo,
    ) -> str:
        environment = (value or "").strip().lower()
        if not environment:
            raise ValueError("ENVIRONMENT must be explicitly set to a non-empty value")

        if info.data.get("jwt_algorithm") != "HS256":
            raise ValueError("JWT_ALGORITHM must be HS256")

        secret_setting = info.data.get("jwt_secret_key")
        secret = (
            secret_setting.get_secret_value()
            if isinstance(secret_setting, SecretStr)
            else ""
        ).strip()

        if len(secret) > MAX_JWT_SECRET_LENGTH:
            raise ValueError(
                f"JWT_SECRET_KEY must be at most {MAX_JWT_SECRET_LENGTH} "
                f"characters when ENVIRONMENT={environment!r}"
            )

        if environment in _DEVELOPMENT_ENVIRONMENTS:
            # Explicitly selected development/test environments may fall back
            # to the known development-only secret when no usable secret is set.
            if (
                not secret
                or _is_known_insecure_secret(secret)
                or len(secret) < MIN_JWT_SECRET_LENGTH
            ):
                info.data["jwt_secret_key"] = SecretStr(DEV_JWT_SECRET_KEY)
            else:
                info.data["jwt_secret_key"] = SecretStr(secret)
        else:
            if not secret:
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a non-empty value when "
                    f"ENVIRONMENT={environment!r}"
                )
            if _is_known_insecure_secret(secret):
                raise ValueError(
                    "JWT_SECRET_KEY must not be a known development or placeholder "
                    f"secret when ENVIRONMENT={environment!r}"
                )
            if len(secret) < MIN_JWT_SECRET_LENGTH:
                raise ValueError(
                    f"JWT_SECRET_KEY must be at least {MIN_JWT_SECRET_LENGTH} "
                    f"characters when ENVIRONMENT={environment!r}"
                )
            if _is_low_complexity_secret(secret):
                raise ValueError(
                    "JWT_SECRET_KEY must not be a repeated or low-complexity "
                    f"secret when ENVIRONMENT={environment!r}"
                )
            info.data["jwt_secret_key"] = SecretStr(secret)

        origins = _parse_origins(
            info.data.get("allowed_origins"),
            development=environment in _DEVELOPMENT_ENVIRONMENTS,
        )
        info.data["allowed_origins"] = ",".join(origins)
        return environment

    @field_validator("gemini_api_key")
    @classmethod
    def _normalize_gemini_api_key(cls, value: str | None) -> str | None:
        return (value or "").strip() or None

    @field_validator("gemini_model")
    @classmethod
    def _normalize_gemini_model(cls, value: str) -> str:
        normalized_model = (value or "").strip()
        if not normalized_model:
            raise ValueError("GEMINI_MODEL must not be blank")
        return normalized_model

    @model_validator(mode="after")
    def _validate_session_lifetimes(self) -> "Settings":
        if self.session_idle_timeout_minutes > self.session_absolute_lifetime_minutes:
            raise ValueError(
                "SESSION_IDLE_TIMEOUT_MINUTES must not exceed "
                "SESSION_ABSOLUTE_LIFETIME_MINUTES"
            )
        return self

    @property
    def is_development(self) -> bool:
        return self.environment in _DEVELOPMENT_ENVIRONMENTS

    @property
    def allowed_origins_list(self) -> list[str]:
        return self.allowed_origins.split(",") if self.allowed_origins else []


def _contains_placeholder_pattern(normalized: str, pattern: str) -> bool:
    if len(pattern) > 4:
        return pattern in normalized

    # Very short placeholder words (for example "todo") can occur by chance
    # inside a generated secret, so require a non-alphanumeric boundary.
    start = normalized.find(pattern)
    while start != -1:
        before = normalized[start - 1] if start > 0 else ""
        end = start + len(pattern)
        after = normalized[end] if end < len(normalized) else ""
        if not (before.isalnum() or after.isalnum()):
            return True
        start = normalized.find(pattern, start + 1)
    return False


def _is_known_insecure_secret(secret: str) -> bool:
    normalized = secret.strip().lower()
    if normalized in _INSECURE_JWT_SECRET_KEYS:
        return True
    return any(
        _contains_placeholder_pattern(normalized, pattern)
        for pattern in _JWT_PLACEHOLDER_PATTERNS
    )


def _has_repeated_character(secret: str) -> bool:
    return bool(secret) and len(set(secret)) == 1


def _has_repeating_pattern(secret: str) -> bool:
    length = len(secret)
    if length < 2:
        return False
    prefix = [0] * length
    for index in range(1, length):
        border = prefix[index - 1]
        while border and secret[index] != secret[border]:
            border = prefix[border - 1]
        if secret[index] == secret[border]:
            border += 1
        prefix[index] = border
    period = length - prefix[-1]
    # Treat a string as repeating when it contains at least one full period
    # followed by all but one character of a second period, which also catches
    # truncated repetitions such as (abcde * 2)[:-1].
    return length >= (2 * period - 1)


def _has_long_sequential_run(secret: str) -> bool:
    if len(secret) < _MIN_SEQUENTIAL_RUN_LENGTH:
        return False
    run = 1
    for previous, current in zip(secret, secret[1:]):
        if ord(current) - ord(previous) in (1, -1):
            run += 1
            if run >= _MIN_SEQUENTIAL_RUN_LENGTH:
                return True
        else:
            run = 1
    return False


def _has_near_repeating_pattern(secret: str) -> bool:
    length = len(secret)
    if length < 2:
        return False

    candidates: set[int] = set()
    for factor in _NEAR_PERIOD_REPETITION_FACTORS:
        approximate = length // factor
        for period in range(approximate - 2, approximate + 3):
            if 1 <= period < length and length >= (2 * period - 1):
                candidates.add(period)

    for period in sorted(candidates):
        mismatches = 0
        for index in range(period, length):
            if secret[index] != secret[index - period]:
                mismatches += 1
                if mismatches > _MAX_NEAR_PERIOD_DEVIATIONS:
                    break
        else:
            return True
    return False


def _is_sequential_pair(first: str, second: str) -> bool:
    return ord(second) - ord(first) in (1, -1)


def _mark_related_runs(
    marked: bytearray,
    text: str,
    is_related: Callable[[str, str], bool],
    min_run_length: int,
) -> None:
    run_start = 0
    for index in range(1, len(text) + 1):
        if index == len(text) or not is_related(text[index - 1], text[index]):
            if index - run_start >= min_run_length:
                marked[run_start:index] = b"\x01" * (index - run_start)
            run_start = index


def _has_predictable_dominant_structure(secret: str) -> bool:
    length = len(secret)
    if length == 0:
        return True

    marked = bytearray(length)

    def are_same_characters(first: str, second: str) -> bool:
        return first == second

    def are_keyboard_neighbors(first: str, second: str) -> bool:
        return (first, second) in _KEYBOARD_NEIGHBORS

    _mark_related_runs(
        marked,
        secret,
        are_same_characters,
        _MIN_REPEATED_CHARACTER_RUN_LENGTH,
    )
    _mark_related_runs(
        marked,
        secret,
        _is_sequential_pair,
        _MIN_SEQUENCE_MARK_LENGTH,
    )
    _mark_related_runs(
        marked,
        secret,
        are_keyboard_neighbors,
        _MIN_KEYBOARD_RUN_LENGTH,
    )

    ngram_length = _NGRAM_MARK_LENGTH
    ngram_counts: dict[str, int] = {}
    for index in range(length - ngram_length + 1):
        ngram = secret[index : index + ngram_length]
        ngram_counts[ngram] = ngram_counts.get(ngram, 0) + 1
    min_repetitions = max(2, length // 256 + 1)
    for index in range(length - ngram_length + 1):
        ngram = secret[index : index + ngram_length]
        if ngram_counts[ngram] >= min_repetitions:
            marked[index : index + ngram_length] = b"\x01" * ngram_length

    # Common weak bases are only one structural signal, never a gate: the
    # whole-secret predictable-coverage requirement still applies.
    for weak_base in _COMMON_WEAK_BASES:
        start = secret.find(weak_base)
        while start != -1:
            marked[start : start + len(weak_base)] = b"\x01" * len(weak_base)
            start = secret.find(weak_base, start + 1)

    # Require predictable material to cover at least half of the secret.
    # Isolated coincidental runs in random secrets remain well below this.
    return sum(marked) * 2 >= length


def _is_low_complexity_secret(secret: str) -> bool:
    normalized = secret.strip().lower()
    if _has_repeated_character(normalized):
        return True
    if len(set(normalized)) < _MIN_JWT_SECRET_DISTINCT_CHARACTERS:
        return True
    if _has_repeating_pattern(normalized):
        return True
    if _has_near_repeating_pattern(normalized):
        return True
    if _has_long_sequential_run(normalized):
        return True
    return _has_predictable_dominant_structure(normalized)


settings = Settings(_env_file=None) if os.getenv("ENVIRONMENT") == "test" else Settings()
