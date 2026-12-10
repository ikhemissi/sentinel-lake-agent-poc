"""Looks for evidence about one entity (host, IP, user, domain) in the lake-only tables, when the model judges the
Analytics evidence not enough (ADR-0003, case B). Code decides where and how much: the catalogue says which lake-only
tables have a column for the entity; one count query covers them all; details are fetched only for tables with hits,
within fixed caps, so lake cost and lake query limits stay bounded (GOTCHAS G6)."""

import re
from dataclasses import dataclass
from enum import StrEnum

from sentinel_agent.table_catalog import TableInfo


class EntityType(StrEnum):
    HOST = "host"
    IP = "ip"
    USER = "user"
    DOMAIN = "domain"


# Columns that name each kind of entity in the Sentinel-style schemas of the lake tables.
ENTITY_COLUMNS = {
    EntityType.HOST: ("SourceHostName", "SrcHostName", "HostName", "Computer", "DeviceName"),
    EntityType.IP: ("SourceIP", "SrcIP", "DestinationIP", "HostIP", "IpAddress", "ResponseIP"),
    EntityType.USER: ("UserName", "AccountName", "Account", "Recipient"),
    EntityType.DOMAIN: ("DestinationHostName", "QueryName", "DstHostName", "RequestURL"),
}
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
    wanted = ENTITY_COLUMNS[entity_type]
    matches = []
    for name, table in sorted(catalog.items()):
        columns = tuple(column for column in wanted if column in table.columns)
        if table.is_lake_only and columns:
            matches.append(TableMatch(name, columns))
    return matches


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
