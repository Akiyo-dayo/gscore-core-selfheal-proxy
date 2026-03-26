"""CoreSelfHealProxy plugin init."""

from gsuid_core.sv import Plugins

Plugins(
    name="CoreSelfHealProxy",
    allow_empty_prefix=True,
)

from . import selfheal as _selfheal  # noqa: F401,E402
