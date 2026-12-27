"""Cassette: curation tools for perturbation-screen data."""

from importlib.metadata import PackageNotFoundError, version

from ._name import DISPLAY_NAME, DISTRIBUTION, NAME, SLUG

try:
    __version__ = version(DISTRIBUTION)
except PackageNotFoundError:  # not installed: a source tree, or the copy bundled in the Claude Code plugin
    try:
        from ._bundled_version import VERSION as __version__  # written by scripts/build_plugin_bundle.py
    except ImportError:
        __version__ = "0.0.0+local"

from .compare import ComparisonReport, compare_screens  # noqa: E402
from .export import export  # noqa: E402
from .schema import (  # noqa: E402
    SCHEMA_VERSION,
    FieldStatus,
    PerturbationType,
    ScreenDesignRow,
    load_design_table,
    upgrade_design,
)
from .splits import SplitResult, make_splits  # noqa: E402
from .validate import ValidationReport, validate_design  # noqa: E402

__all__ = [
    "DISPLAY_NAME",
    "DISTRIBUTION",
    "NAME",
    "SLUG",
    "__version__",
    "SCHEMA_VERSION",
    "ComparisonReport",
    "FieldStatus",
    "PerturbationType",
    "ScreenDesignRow",
    "SplitResult",
    "ValidationReport",
    "compare_screens",
    "export",
    "load_design_table",
    "make_splits",
    "upgrade_design",
    "validate_design",
]
