"""The workspace's table catalogue: each table's plan and retentions, read from the Log Analytics tables API, so that
the tier router needs no code change when a table moves between tiers (ADR-0003 C4)."""

from dataclasses import dataclass, field

from sentinel_tools.http_client import TokenProvider, get_json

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
    # What the table and its columns hold, as written in the workspace's table metadata (ADR-0006): facts the model
    # needs to read the rows, such as "EventID 4624 is a successful logon".
    description: str = ""
    column_descriptions: dict[str, str] = field(default_factory=dict)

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
            description=properties.get("schema", {}).get("description") or "",
            column_descriptions=column_descriptions(properties.get("schema", {})),
        )
        catalog[info.name] = info
    return catalog


def column_names(schema: dict) -> tuple[str, ...]:
    columns = schema.get("columns", []) + schema.get("standardColumns", [])
    return tuple(column["name"] for column in columns)


def column_descriptions(schema: dict) -> dict[str, str]:
    columns = schema.get("columns", []) + schema.get("standardColumns", [])
    return {column["name"]: column["description"] for column in columns if column.get("description")}


def load_catalog(workspace_resource_id: str, get_token: TokenProvider) -> dict[str, TableInfo]:
    url = f"https://management.azure.com{workspace_resource_id}/tables?api-version={TABLES_API_VERSION}"
    response = get_json(url, get_token(ARM_SCOPE))
    return parse_tables(response.body)
