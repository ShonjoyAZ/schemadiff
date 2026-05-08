"""Exception types.

Every error raised on purpose by schemadiff derives from :class:`SchemaError`,
so the CLI can turn one ``except`` clause into exit code ``2`` with a readable
message.  Nothing here swallows information: the message always names the file,
table or column that caused the problem.
"""

from __future__ import annotations


class SchemaError(Exception):
    """Base class for every schemadiff failure."""


class SourceError(SchemaError):
    """A schema file could not be read or understood."""


class InferError(SchemaError):
    """A value or type name could not be mapped onto the type lattice."""


class CompareError(SchemaError):
    """Two schemas could not be compared."""


class MigrationError(SchemaError):
    """A migration could not be generated for the requested dialect."""


class CliError(SchemaError):
    """A command line argument was unusable."""
