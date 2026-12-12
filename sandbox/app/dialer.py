"""Outbound dialer of the sample product."""


def can_call(hour_ist: int, config: dict) -> bool:
    """Calls are allowed inside the configured window."""
    return int(config["calling_start_hour"]) <= hour_ist < int(config["calling_end_hour"])
