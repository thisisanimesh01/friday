"""Friday AI Assistant package."""

__version__ = "2.1.0"

# Fail-closed automated-testing isolation. When FRIDAY_TEST_MODE is set (the
# test entry points set it automatically and child processes inherit it), the
# OS execution boundary is guarded so no real macOS system action can occur.
from friday import _storage as _storage  # noqa: E402,F401
from friday import isolation as _isolation  # noqa: E402,F401

_ = _isolation.is_installed()
