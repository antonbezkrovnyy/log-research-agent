from pathlib import Path

from openpyxl import load_workbook

from log_research.domain import TaxonomyField


_ACTION_VALUES = (
    "access", "alert", "allow", "apply", "assign", "backup", "bind", "call",
    "check", "clean", "close", "configure", "connect", "copy", "create",
    "decrypt", "deescalate", "deliver", "deny", "detect", "disable",
    "disconnect", "down", "download", "enable", "encrypt", "escalate",
    "exclude", "execute", "extract", "grant", "info", "initiate", "inject",
    "install", "leak", "lock", "login", "logout", "modify", "move", "open",
    "print", "protect", "quarantine", "read", "receive", "reject", "remove",
    "rename", "request", "reset", "restart", "restore", "revoke", "rollback",
    "scan", "search", "send", "start", "state", "stop", "sync", "terminate",
    "truncate", "unassign", "unbind", "uninstall", "unlock", "up", "update",
    "upgrade", "upload", "validate", "view",
)


class XlsxTaxonomyRegistry:
    def __init__(self, path: str | Path) -> None:
        self._fields: dict[str, TaxonomyField] = {}
        sheet = load_workbook(path, read_only=True, data_only=True).active
        for row in sheet.iter_rows(min_row=5, values_only=True):
            field = TaxonomyField(
                key=row[1],
                description=row[2] or "",
                status=row[4] or "",
                decision=row[5] or "",
            )
            self._fields[field.key] = field

    def get(self, key: str) -> TaxonomyField | None:
        field = self._fields.get(key)
        if field is None:
            return None
        data_type, required, allowed = _metadata(key)
        return TaxonomyField(
            key=field.key,
            description=field.description,
            status=field.status,
            decision=field.decision,
            data_type=data_type,
            required=required,
            allowed_values=allowed,
        )

    def search(self, query: str) -> tuple[TaxonomyField, ...]:
        terms = query.casefold().split()
        scored = []
        for key in self._fields:
            field = self.get(key)
            searchable = f"{field.key} {field.description}".casefold()
            score = sum(searchable.count(term) for term in terms)
            if not terms or score:
                scored.append((score, key, field))
        scored.sort(key=lambda item: (-item[0], item[1]))
        return tuple(field for _, _, field in scored)


def _metadata(key: str) -> tuple[str | None, bool, tuple[str, ...]]:
    if key == "action":
        return "Enum", True, _ACTION_VALUES
    if key == "status":
        return "Enum", False, ("success", "failure", "ongoing")
    if key == "subject":
        return "Enum", False, ("account", "application", "host", "process", "rule", "service", "system")
    if key == "object":
        return "Enum", True, ()
    if key == "time":
        return "DateTime", True, ()
    if key in ("src.ip", "dst.ip", "event_src.ip", "recv_ipv4", "recv_ipv6"):
        return "IPAddress", False, ()
    if key in ("src.port", "dst.port", "count", "count.subevents"):
        return "Number", False, ()
    if key == "importance":
        return "Enum", False, ("info", "low", "medium", "high", "critical")
    if key == "event_src.category":
        return "Enum", True, ("Firewall", "IDS/IPS", "Mail server", "Other")
    if key in ("event_src.title", "event_src.vendor"):
        return "String", True, ()
    if key in ("original_time", "timestamp", "recv_time"):
        return "DateTime", False, ()
    return None, False, ()
