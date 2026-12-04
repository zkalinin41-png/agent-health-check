"""Errors a person can read without a stack trace."""


class HealthCheckError(Exception):
    """Base class for expected failures."""


class ConfigError(HealthCheckError):
    """The config or golden file is not usable."""

    def __init__(self, messages: list[str]) -> None:
        self.messages = messages
        super().__init__("\n".join(messages))


class TargetError(HealthCheckError):
    """The target could not be prepared (auth, missing secret, bad config)."""
