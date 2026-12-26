"""Errors raised while reading the inverter."""


class SajError(Exception):
    """Base class for every error of the client."""


class SajConnectionError(SajError):
    """The inverter does not answer."""


class SajAuthError(SajError):
    """The inverter rejects the credentials."""


class SajResponseError(SajError):
    """The inverter answers something that is not valid."""


class SajNotFoundError(SajResponseError):
    """The inverter does not have the requested page."""
