"""Compares entity column detection (services/mcp-server/sentinel_tools/entity_columns.py) with the fixed list
(FIXED_ENTITY_COLUMNS) on the recorded table schemas, against entity columns labelled by hand, for ADR-0006 test T3.
Writes eval/results/entity-detection-T3.md; no Azure access.

Usage:
    PYTHONPATH=services/mcp-server:eval uv run python eval/compare_entity_detection.py
"""

import json
from dataclasses import dataclass
from pathlib import Path

from sentinel_tools.entity_columns import FIXED_ENTITY_COLUMNS, EntityType, detect_entity_columns

REPOSITORY = Path(__file__).resolve().parents[1]
SCHEMAS_DIR = REPOSITORY / "services" / "mcp-server" / "tests" / "fixtures" / "table_schemas"
REPORT_PATH = REPOSITORY / "eval" / "results" / "entity-detection-T3.md"

# A pair (entity type, column) is the unit counted: DestinationHostName labelled as host and domain is two pairs.
EntityPairs = set[tuple[EntityType, str]]

METHOD = """\
Each fixture is a table schema: 15 real tables copied from the public Azure Monitor table reference (the page and its
date are in the fixture), and the 7 column families of `infra/security-sources.json` that the 20 test sources use.
In each fixture, the columns that hold a host, an IP address, a user or a domain were labelled by hand from the column
descriptions:

- **host**: the name or FQDN of a machine (device, computer, workstation); ASIM `Dvc`, `Src`, `Dst` aliases.
- **ip**: an IP address, including translated (NAT) addresses, X-Forwarded-For and DNS answers.
- **user**: an account name, a UPN or an e-mail address; not SIDs, object IDs, GUIDs or display names.
- **domain**: a DNS domain, a queried name, a URL with a host part, or the destination host name of traffic (as the
  fixed list treats `DestinationHostName`). Windows (NetBIOS) account domains are not labelled; ASIM fields of the
  Domain type are.

A pair (entity type, column) is counted once: *found* is labelled and returned, *missed* is labelled and not returned,
*wrong* is returned and not labelled. The labels and the detection rules were written by the same author, on these same
schemas, so the detector's scores are an upper bound; a schema not seen while writing the rules gives a fairer test."""


@dataclass(frozen=True)
class Score:
    found: int
    missed: int
    wrong: int


def load_schemas() -> list[dict]:
    return [json.loads(path.read_text()) for path in sorted(SCHEMAS_DIR.glob("*.json"))]


def fixed_list_columns(columns: tuple[str, ...]) -> dict[EntityType, tuple[str, ...]]:
    """What `matching_tables` in lake_expansion.py would search in this schema."""
    return {
        entity_type: tuple(column for column in columns if column in fixed_columns)
        for entity_type, fixed_columns in FIXED_ENTITY_COLUMNS.items()
    }


def labelled_columns(schema: dict) -> dict[EntityType, tuple[str, ...]]:
    return {entity_type: tuple(schema["labelled_entity_columns"][entity_type.value]) for entity_type in EntityType}


def as_pairs(columns_by_type: dict[EntityType, tuple[str, ...]]) -> EntityPairs:
    return {(entity_type, column) for entity_type, columns in columns_by_type.items() for column in columns}


def score(returned: EntityPairs, labelled: EntityPairs) -> Score:
    return Score(found=len(returned & labelled), missed=len(labelled - returned), wrong=len(returned - labelled))


def verdict(fixed: Score, detected: Score) -> str:
    if detected.found > fixed.found:
        coverage = f"found more (+{detected.found - fixed.found})"
    elif detected.found < fixed.found:
        coverage = f"found fewer (-{fixed.found - detected.found})"
    else:
        coverage = "found the same"
    if detected.wrong == 0:
        return f"{coverage}; no wrong match"
    plural = "es" if detected.wrong > 1 else ""
    return f"{coverage}; {detected.wrong} wrong match{plural}"


def format_pairs(pairs: EntityPairs) -> str:
    if not pairs:
        return "—"
    ordered = sorted(pairs, key=lambda pair: (list(EntityType).index(pair[0]), pair[1].lower(), pair[1]))
    return ", ".join(f"`{column}` ({entity_type.value})" for entity_type, column in ordered)


def compare(schema: dict) -> dict:
    columns = tuple(schema["columns"])
    fixed = as_pairs(fixed_list_columns(columns))
    detected = as_pairs(detect_entity_columns(columns))
    labelled = as_pairs(labelled_columns(schema))
    return {
        "schema": schema,
        "fixed": fixed,
        "detected": detected,
        "labelled": labelled,
        "fixed_score": score(fixed, labelled),
        "detected_score": score(detected, labelled),
    }


def summary_rows(comparisons: list[dict]) -> list[str]:
    lines = [
        "| Table | Labelled | Fixed list: found / missed / wrong | Detector: found / missed / wrong | Verdict |",
        "|---|---|---|---|---|",
    ]
    for comparison in comparisons:
        fixed, detected = comparison["fixed_score"], comparison["detected_score"]
        lines.append(
            f"| {comparison['schema']['table']} | {len(comparison['labelled'])} "
            f"| {fixed.found} / {fixed.missed} / {fixed.wrong} "
            f"| {detected.found} / {detected.missed} / {detected.wrong} "
            f"| {verdict(fixed, detected)} |"
        )
    return lines


def total_row(label: str, comparisons: list[dict]) -> str:
    def add(key: str) -> Score:
        scores = [comparison[key] for comparison in comparisons]
        return Score(sum(s.found for s in scores), sum(s.missed for s in scores), sum(s.wrong for s in scores))

    fixed, detected = add("fixed_score"), add("detected_score")
    labelled = sum(len(comparison["labelled"]) for comparison in comparisons)
    return (
        f"| **{label}** | {labelled} | {fixed.found} / {fixed.missed} / {fixed.wrong} "
        f"| {detected.found} / {detected.missed} / {detected.wrong} | {verdict(fixed, detected)} |"
    )


def table_section(comparison: dict) -> list[str]:
    schema = comparison["schema"]
    fixed, detected, labelled = comparison["fixed"], comparison["detected"], comparison["labelled"]
    page = f", page of {schema['page_date']}" if schema["page_date"] else ""
    return [
        f"### {schema['table']}",
        "",
        f"Source: {schema['source']}{page}; {len(schema['columns'])} columns.",
        "",
        f"- Fixed list: {format_pairs(fixed)}",
        f"- Detector: {format_pairs(detected)}",
        f"- Only the detector: {format_pairs(detected - fixed)}",
        f"- Only the fixed list: {format_pairs(fixed - detected)}",
        f"- Missed by the detector: {format_pairs(labelled - detected)}",
        f"- Wrong matches of the detector: {format_pairs(detected - labelled)}",
        f"- Wrong matches of the fixed list: {format_pairs(fixed - labelled)}",
        "",
    ]


def build_report(comparisons: list[dict]) -> str:
    real_tables = [comparison for comparison in comparisons if comparison["schema"]["page_date"]]
    families = [comparison for comparison in comparisons if not comparison["schema"]["page_date"]]
    lines = ["# Entity column detection compared with the fixed list (ADR-0006 test T3)", ""]
    lines += ["Generated by `eval/compare_entity_detection.py`; do not edit by hand.", "", "## Method", "", METHOD, ""]
    lines += ["## Summary", ""] + summary_rows(comparisons)
    lines += [total_row("Real tables (15)", real_tables), total_row("Security-source families (7)", families), ""]
    lines += ["## Per table", ""]
    for comparison in comparisons:
        lines += table_section(comparison)
    return "\n".join(lines)


def main() -> None:
    comparisons = [compare(schema) for schema in load_schemas()]
    REPORT_PATH.write_text(build_report(comparisons))
    print(f"Wrote {REPORT_PATH.relative_to(REPOSITORY)}")


if __name__ == "__main__":
    main()
