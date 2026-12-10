"""The workspace's table catalogue: each table's plan and retentions, read from the Log Analytics tables API, so that
the tier router needs no code change when a table moves between tiers (ADR-0003 C4)."""

from dataclasses import dataclass, field

from sentinel_agent.http_client import TokenProvider, get_json

TABLES_API_VERSION = "2025-07-01"
ARM_SCOPE = "https://management.azure.com/.default"
# A lake-only table has the Auxiliary plan: the Sentinel portal calls it the "Data Lake tier" (experiment 00 step 19).
LAKE_ONLY_PLAN = "Auxiliary"


@dataclass(frozen=True)
class TableInfo:
    name: str
    plan: str
    analytics_retention_days: int
    total_retention_days: int
    columns: tuple[str, ...] = field(default=())

    @property
    def is_lake_only(self) -> bool:
        return self.plan == LAKE_ONLY_PLAN


def parse_tables(response: dict) -> dict[str, TableInfo]:
    catalog = {}
    for table in response.get("value", []):
        properties = table.get("properties", {})
        info = TableInfo(
            name=table["name"],
            plan=properties.get("plan", "Analytics"),
            analytics_retention_days=properties.get("retentionInDays", 0),
            total_retention_days=properties.get("totalRetentionInDays", 0),
            columns=column_names(properties.get("schema", {})),
        )
        catalog[info.name] = info
    return catalog


def column_names(schema: dict) -> tuple[str, ...]:
    columns = schema.get("columns", []) + schema.get("standardColumns", [])
    return tuple(column["name"] for column in columns)


def load_catalog(workspace_resource_id: str, get_token: TokenProvider) -> dict[str, TableInfo]:
    url = f"https://management.azure.com{workspace_resource_id}/tables?api-version={TABLES_API_VERSION}"
    response = get_json(url, get_token(ARM_SCOPE))
    return parse_tables(response.body)
