"""One module for each town. A new town is a new module here and nothing else: no list to extend, no new version of the app."""

from importlib import import_module
from pkgutil import iter_modules

ALL = [import_module(f"{__name__}.{m.name}") for m in iter_modules(__path__) if m.name != "tools"]
