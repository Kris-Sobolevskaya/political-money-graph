"""Source schema contracts: detect upstream format changes before data is staged.

FEC bulk files are pipe-delimited with no header row, so a contract is checked two ways:
the source's published header file against the contract, and the field count of data rows.
"""

from dataclasses import dataclass, field
from pathlib import Path

import yaml


class SchemaDrift(Exception):
    """Upstream format differs from the contract in a way that must stop the run."""


@dataclass(frozen=True)
class Contract:
    source: str
    columns: tuple[str, ...]
    delimiter: str = "|"


@dataclass(frozen=True)
class DriftReport:
    """Non-breaking differences. Breaking differences raise SchemaDrift instead."""

    source: str
    appended_columns: tuple[str, ...] = field(default_factory=tuple)

    @property
    def clean(self):
        return not self.appended_columns


def check_columns(contract, observed):
    """Compare an observed column list (for example a header file) with the contract.

    Columns appended after the contract's columns are reported and ignored.
    Missing, renamed, or reordered columns raise SchemaDrift.
    """
    expected = contract.columns
    observed = tuple(observed)
    if observed[: len(expected)] != expected:
        raise SchemaDrift(
            f"{contract.source}: columns differ from contract; "
            f"expected {list(expected)}, observed {list(observed)}"
        )
    return DriftReport(contract.source, appended_columns=observed[len(expected) :])


def check_field_counts(contract, lines, sample_size=1000):
    """Check that sampled data rows have exactly the contract's number of fields.

    Raises SchemaDrift on the first mismatch; also raises on an empty sample so a
    zero-byte download cannot pass.
    """
    expected = len(contract.columns)
    checked = 0
    for number, line in enumerate(lines, start=1):
        line = line.rstrip("\r\n")
        if not line:
            continue
        found = line.count(contract.delimiter) + 1
        if found != expected:
            raise SchemaDrift(
                f"{contract.source}: row {number} has {found} fields, expected {expected}"
            )
        checked += 1
        if checked >= sample_size:
            break
    if checked == 0:
        raise SchemaDrift(f"{contract.source}: no data rows found")


def load_contract(path):
    """Read a contract from a YAML file under pipeline/contracts/."""
    data = yaml.safe_load(Path(path).read_text())
    return Contract(
        source=data["source"],
        columns=tuple(data["columns"]),
        delimiter=data.get("delimiter", "|"),
    )
