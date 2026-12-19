"""Looks for evidence about one entity (host, IP, user, domain) in the lake-only tables, when the model judges the
Analytics evidence not enough (ADR-0003, case B). Code decides where and how much: each lake-only table's own schema
says which of its columns hold the entity (entity_columns.py, ADR-0006); one count query covers them all; details are
fetched only for tables with hits, within fixed caps, so lake cost and lake query limits stay bounded (GOTCHAS G6)."""

import re
from dataclasses import dataclass

from sentinel_tools.entity_columns import EntityType, detect_entity_columns
from sentinel_tools.table_catalog import TableInfo

# Only plain identifiers reach KQL: no quotes, spaces or operators (the value comes from the model).
SAFE_VALUE = re.compile(r"^[A-Za-z0-9._@:\-]{1,253}$")
MAX_TABLES_WITH_DETAILS = 5
ROWS_PER_TABLE = 20


@dataclass(frozen=True)
class TableMatch:
    table: str
    columns: tuple[str, ...]


def matching_tables(catalog: dict[str, TableInfo], entity_type: EntityType) -> list[TableMatch]:
    """Lake-only tables with at least one column for the entity type, in name order."""
    matches = []
    for name, table in sorted(catalog.items()):
        if not table.is_lake_only:
            continue
        columns = detect_entity_columns(table.columns)[entity_type]
        if columns:
            matches.append(TableMatch(name, columns))
    return matches


def tables_to_detail(matches: list[TableMatch], hits: dict[str, int]) -> list[TableMatch]:
    """The tables whose rows are returned: those with hits, fewest hits first. Chosen by name order, the noisy traffic
    and syslog sources of a busy server took every slot and hid the rare sources holding the incident (experiment 11)."""
    with_hits = [match for match in matches if hits.get(match.table)]
    by_fewest_hits = sorted(with_hits, key=lambda match: (hits[match.table], match.table))
    return by_fewest_hits[:MAX_TABLES_WITH_DETAILS]


def check_value(value: str) -> str:
    if not SAFE_VALUE.match(value):
        raise ValueError(f"Unsupported entity value {value!r}: use a plain host, IP, user or domain name.")
    return value


def entity_filter(match: TableMatch, value: str) -> str:
    # `has` matches whole terms, so a domain is found inside a URL and a user inside an e-mail address.
    return " or ".join(f'{column} has "{value}"' for column in match.columns)


def count_query(matches: list[TableMatch], value: str) -> str:
    """One query for all tables: hits per table."""
    parts = [
        f'({match.table} | where {entity_filter(match, value)} | summarize Hits = count() | extend Table = "{match.table}")'
        for match in matches
    ]
    return "union " + ", ".join(parts) + " | where Hits > 0 | project Table, Hits"


def detail_query(match: TableMatch, value: str) -> str:
    return f"{match.table} | where {entity_filter(match, value)} | top {ROWS_PER_TABLE} by TimeGenerated desc"
