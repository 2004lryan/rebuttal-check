"""Check that the changes a response letter claims are really in the revised manuscript."""

__version__ = "0.1.0"

from .checks import ItemResult, Settings, check_items  # noqa: E402
from .letter import Item, Quote, Ref, parse_letter, read_letter  # noqa: E402
from .manuscript import Manuscript, load  # noqa: E402

__all__ = ["Item", "ItemResult", "Manuscript", "Quote", "Ref", "Settings", "check_items", "load",
           "parse_letter", "read_letter", "__version__"]
