"""Finds the columns that hold a host, IP address, user or domain from a table's own schema, so that a new source needs
no code change (ADR-0006, test T3): ASIM field names first, then column-name patterns for tables that aren't ASIM."""

import re
from enum import StrEnum


class EntityType(StrEnum):
    HOST = "host"
    IP = "ip"
    USER = "user"
    DOMAIN = "domain"


# The fixed list used before ADR-0006, kept only as the baseline of the T3 comparison
# (eval/compare_entity_detection.py).
FIXED_ENTITY_COLUMNS = {
    EntityType.HOST: ("SourceHostName", "SrcHostName", "HostName", "Computer", "DeviceName"),
    EntityType.IP: ("SourceIP", "SrcIP", "DestinationIP", "HostIP", "IpAddress", "ResponseIP"),
    EntityType.USER: ("UserName", "AccountName", "Account", "Recipient"),
    EntityType.DOMAIN: ("DestinationHostName", "QueryName", "DstHostName", "RequestURL"),
}

# ASIM field names that hold each kind of entity, from the ASIM schemas (logical types Hostname, FQDN, IP address,
# Username, Domain and URL; `Dvc`, `Src` and `Dst` are aliases that hold a hostname or an IP address):
# https://learn.microsoft.com/azure/sentinel/normalization-common-fields
# https://learn.microsoft.com/azure/sentinel/normalization-schema-network
# https://learn.microsoft.com/azure/sentinel/normalization-schema-dns
# https://learn.microsoft.com/azure/sentinel/normalization-schema-authentication
# https://learn.microsoft.com/azure/sentinel/normalization-schema-web
# https://learn.microsoft.com/azure/sentinel/normalization-schema-dhcp
# Destination host names also count as domains, as in the fixed list (DestinationHostName, DstHostName): the
# destination of outbound traffic is often an Internet domain.
ASIM_ENTITY_FIELDS = {
    EntityType.HOST: (
        "Dvc",
        "DvcHostname",
        "DvcFQDN",
        "Src",
        "SrcHostname",
        "SrcFQDN",
        "Dst",
        "DstHostname",
        "DstFQDN",
        "TargetHostname",
        "TargetFQDN",
        "Hostname",
    ),
    EntityType.IP: (
        "Dvc",
        "DvcIpAddr",
        "Src",
        "SrcIpAddr",
        "SrcNatIpAddr",
        "Dst",
        "DstIpAddr",
        "DstNatIpAddr",
        "TargetIpAddr",
        "ThreatIpAddr",
        "IpAddr",
        "HttpRequestXff",
        "RequestedIpAddr",
        # The DNS answers, usually IP addresses.
        "DnsResponseName",
    ),
    EntityType.USER: ("ActorUsername", "TargetUsername", "SrcUsername", "DstUsername", "Username", "User"),
    EntityType.DOMAIN: (
        "DvcDomain",
        "SrcDomain",
        "DstDomain",
        "TargetDomain",
        "Domain",
        "Dst",
        "DstHostname",
        "DstFQDN",
        "DnsQuery",
        "Url",
        "UrlOriginal",
        "TargetUrl",
        "HttpHost",
        "HttpReferrer",
    ),
}
# A mandatory field of every ASIM schema: in an ASIM table, a column that isn't an ASIM entity field holds no entity,
# even when its name looks like one (EventReportUrl, SrcUserId).
ASIM_TABLE_MARKER = "EventSchemaVersion"

# Patterns read the last words of a column name: "DestinationHostName" ends with "host name", "HostCustomEntity" with
# "entity". The words before the last one only qualify it ("SourceIP", "UserAgent").
HOST_NAME_QUALIFIERS = ("host", "device", "computer", "machine", "workstation")
HOST_WORDS = ("hostname", "computer", "workstation", "fqdn")
IP_WORDS = ("ip", "ipaddr", "ipv4", "ipv6")
ADDRESS_WORDS = ("address", "addresses", "addr")
USER_WORDS = ("username", "user", "account", "upn", "smtp", "recipient", "sender")
USER_NAME_QUALIFIERS = ("user", "account")
DOMAIN_WORDS = ("url", "fqdn")
# The Windows (NetBIOS) domain of an account, as in "AccountDomain", "SourceNTDomain", "SubjectDomainName": not an
# Internet domain.
WINDOWS_DOMAIN_QUALIFIERS = ("nt", "account", "subject", "target", "user")
DESTINATION_WORDS = ("destination", "dst")


def detect_entity_columns(columns: tuple[str, ...]) -> dict[EntityType, tuple[str, ...]]:
    """The columns that hold each kind of entity, in schema order; only names taken from `columns`."""
    is_asim_table = ASIM_TABLE_MARKER in columns
    found = {entity_type: [] for entity_type in EntityType}
    for column in columns:
        for entity_type in column_entity_types(column, is_asim_table):
            found[entity_type].append(column)
    return {entity_type: tuple(names) for entity_type, names in found.items()}


def column_entity_types(column: str, is_asim_table: bool) -> list[EntityType]:
    asim_types = [entity_type for entity_type, fields in ASIM_ENTITY_FIELDS.items() if column in fields]
    if asim_types or is_asim_table:
        return asim_types
    return pattern_entity_types(name_words(column))


def name_words(column: str) -> list[str]:
    """'DestinationHostName' -> ['destination', 'host', 'name'], 'clientIP_s' -> ['client', 'ip'],
    'NASIPv4Address' -> ['nas', 'ipv4', 'address'], 'DeviceCustomIPv6Address1' -> [..., 'ipv6', 'address']."""
    # AzureDiagnostics adds a type suffix (`_s` for strings); CEF numbers its custom fields.
    name = column.removesuffix("_s").rstrip("0123456789")
    name = name.replace("IPv4", "Ipv4").replace("IPv6", "Ipv6")
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    # An acronym followed by a word: "IPAddress" -> "IP_Address".
    name = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", name)
    return [word for word in name.lower().split("_") if word]


def pattern_entity_types(words: list[str]) -> list[EntityType]:
    if not words:
        return []
    checks = {
        EntityType.HOST: is_host_name(words),
        EntityType.IP: is_ip_address(words),
        EntityType.USER: is_user_name(words),
        EntityType.DOMAIN: is_domain(words),
    }
    return [entity_type for entity_type, matches in checks.items() if matches]


def last_word_and_qualifier(words: list[str]) -> tuple[str, str]:
    qualifier = words[-2] if len(words) > 1 else ""
    return words[-1], qualifier


def is_host_name(words: list[str]) -> bool:
    last_word, qualifier = last_word_and_qualifier(words)
    if last_word in HOST_WORDS:
        return True
    return last_word == "name" and qualifier in HOST_NAME_QUALIFIERS


def is_ip_address(words: list[str]) -> bool:
    last_word, qualifier = last_word_and_qualifier(words)
    if last_word in IP_WORDS:
        return True
    return last_word in ADDRESS_WORDS and qualifier in IP_WORDS


def is_user_name(words: list[str]) -> bool:
    last_word, qualifier = last_word_and_qualifier(words)
    if last_word in USER_WORDS:
        return True
    if last_word == "name" and qualifier in USER_NAME_QUALIFIERS:
        return True
    is_user_principal_name = words[-3:] == ["user", "principal", "name"]
    is_email_address = last_word == "address" and qualifier == "email"
    return is_user_principal_name or is_email_address


def is_domain(words: list[str]) -> bool:
    last_word, qualifier = last_word_and_qualifier(words)
    is_domain_name = last_word == "domain" or (last_word == "name" and qualifier == "domain")
    if is_domain_name:
        return not any(word in WINDOWS_DOMAIN_QUALIFIERS for word in words)
    if last_word in DOMAIN_WORDS:
        return True
    if last_word == "name" and qualifier == "query":
        return True
    if last_word == "query" and qualifier == "dns":
        return True
    return words[0] in DESTINATION_WORDS and is_host_name(words)
