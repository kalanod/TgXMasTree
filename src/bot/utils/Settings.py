from pathlib import Path


INTERNAL_SECRET_FILE = Path("/run/tgtree/bot/internal-token")


class ConfigurationError(RuntimeError):
    pass


def load_internal_token() -> str:
    try:
        token = INTERNAL_SECRET_FILE.read_text(encoding="ascii")
    except (OSError, UnicodeError) as error:
        raise ConfigurationError("Cannot read the internal API token") from error
    if not token or token != token.strip():
        raise ConfigurationError("Invalid internal API token")
    return token
