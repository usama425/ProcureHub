"""Small helpers shared by ProcureHub's script reports."""

import frappe
from frappe.utils import add_days, getdate, nowdate

from procure_hub.utils.permissions import committee_tenders, is_office


def conditions(filters, mapping: dict) -> tuple[str, dict]:
	"""SQL conditions and values for the filters that are set ({filter: column})."""
	parts, values = [], {}
	for key, column in mapping.items():
		value = filters.get(key)
		if value in (None, ""):
			continue
		parts.append(f"{column} = %({key})s")
		values[key] = value
	return "".join(f" and {p}" for p in parts), values


def tender_condition(column: str) -> str:
	"""Committee members who aren't in the procurement office see their own tenders only."""
	if is_office():
		return ""
	listed = ", ".join(frappe.db.escape(t) for t in committee_tenders()) or "''"
	return f" and {column} in ({listed})"


def period(filters, days: int = 90):
	to_date = getdate(filters.get("to_date") or nowdate())
	from_date = getdate(filters.get("from_date") or add_days(to_date, -days))
	if from_date > to_date:
		from_date, to_date = to_date, from_date
	return from_date, to_date, f"{from_date} 00:00:00", f"{to_date} 23:59:59.999999"


def pct(part, whole, digits: int = 1):
	return round(part / whole * 100, digits) if whole else None


def days_between(start, end):
	if not start or not end:
		return None
	return round(
		(frappe.utils.get_datetime(end) - frappe.utils.get_datetime(start)).total_seconds() / 86400, 1
	)
