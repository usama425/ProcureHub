"""Pure helpers (no database): approval routing, document compliance, vendor ratings, deadlines, bid seals and
duplicate vendor checks."""

import difflib
import hashlib
import json
import re
from datetime import date, datetime, timedelta

EPS = 1e-9


def _f(value) -> float:
	try:
		return float(value or 0)
	except (TypeError, ValueError):
		return 0.0


def _day(value):
	if value in (None, ""):
		return None
	if isinstance(value, datetime):
		return value.date()
	if isinstance(value, date):
		return value
	return datetime.strptime(str(value)[:10], "%Y-%m-%d").date()


# ---------------------------------------------------------------- approvals
def approval_steps(
	amount: float, rules: list[dict], company: str | None = None, category: str | None = None
) -> list[dict]:
	"""The approvals an award of `amount` needs, lowest level first.

	rules: [{"name", "level", "min_amount", "max_amount" (0 = none), "approver_role", "approver_user", "company",
	"category", "enabled"}]. A rule with a company or category applies only to those.
	"""
	steps, seen = [], set()
	for r in sorted(rules, key=lambda r: (int(r.get("level") or 0), r.get("name") or "")):
		if not r.get("enabled", 1):
			continue
		if r.get("company") and r["company"] != company:
			continue
		if r.get("category") and r["category"] != category:
			continue
		if _f(amount) + EPS < _f(r.get("min_amount")):
			continue
		if _f(r.get("max_amount")) > EPS and _f(amount) > _f(r["max_amount"]) + EPS:
			continue
		key = (int(r.get("level") or 0), r.get("approver_role") or "", r.get("approver_user") or "")
		if key in seen:
			continue
		seen.add(key)
		steps.append(
			{
				"level": key[0],
				"approver_role": key[1] or None,
				"approver_user": key[2] or None,
				"rule": r.get("name"),
			}
		)
	return steps


def current_level(approvals: list[dict]) -> int | None:
	"""The lowest level still pending (all its steps must approve before the next level)."""
	pending = [int(a.get("level") or 0) for a in approvals if a.get("status") == "Pending"]
	return min(pending) if pending else None


def can_act(step: dict, user: str, roles) -> bool:
	if step.get("approver_user"):
		return step["approver_user"] == user
	return not step.get("approver_role") or step["approver_role"] in set(roles)


# ---------------------------------------------------------------- compliance documents
def document_state(expiry, today=None, warn_days: int = 30) -> str:
	"""Valid, Expiring (within warn_days) or Expired. Documents without an expiry are Valid."""
	expiry, today = _day(expiry), _day(today) or date.today()
	if not expiry:
		return "Valid"
	if expiry < today:
		return "Expired"
	if expiry <= today + timedelta(days=int(warn_days or 0)):
		return "Expiring"
	return "Valid"


def compliance(
	documents: list[dict], required: list[str], today=None, warn_days: int = 30
) -> tuple[str, object]:
	"""A vendor's compliance from its documents ([{"document_type", "expiry_date"}]) and the document types it
	must hold. Returns (status, next expiry date)."""
	today = _day(today) or date.today()
	held: dict = {}
	for d in documents:
		held.setdefault(d["document_type"], []).append(_day(d.get("expiry_date")))
	if any(t not in held for t in required):
		status = "Missing Documents"
	else:
		states = []
		for t in required:
			# the best copy of each required document counts (a renewal uploaded next to the old one)
			best = max(held[t], key=lambda e: e or date.max)
			states.append(document_state(best, today, warn_days))
		status = (
			"Documents Expired"
			if "Expired" in states
			else "Documents Expiring"
			if "Expiring" in states
			else "Compliant"
		)
	upcoming = sorted(e for dates in held.values() for e in dates if e and e >= today)
	return status, upcoming[0] if upcoming else None


# ---------------------------------------------------------------- vendor rating
def on_time_share(deliveries: list[tuple]) -> float | None:
	"""deliveries: [(received on, due on)] -> percent received by the due date (None without data)."""
	rows = [(_day(r), _day(d)) for r, d in deliveries if r and d]
	if not rows:
		return None
	return round(sum(1 for r, d in rows if r <= d) / len(rows) * 100, 2)


def quality_share(received: float, rejected: float) -> float | None:
	if _f(received) <= EPS:
		return None
	return round(max(1 - _f(rejected) / _f(received), 0) * 100, 2)


def responsiveness(invited: int, bids: int) -> float | None:
	if not invited:
		return None
	return round(min(bids / invited, 1.0) * 100, 2)


def price_competitiveness(pairs: list[tuple]) -> float | None:
	"""pairs: [(lowest price bid, this vendor's price)] -> average of lowest/own, in percent."""
	rows = [(_f(low), _f(own)) for low, own in pairs if _f(own) > EPS and _f(low) > EPS]
	if not rows:
		return None
	return round(sum(min(low / own, 1.0) for low, own in rows) / len(rows) * 100, 2)


def feedback_share(ratings: list) -> float | None:
	"""Rating fields hold 0-1 (5 stars = 1)."""
	values = [_f(r) for r in ratings if r not in (None, "") and _f(r) > EPS]
	if not values:
		return None
	return round(sum(values) / len(values) * 100, 2)


def grade(score: float | None, a: float = 85, b: float = 70, c: float = 50) -> str | None:
	if score is None:
		return None
	return "A" if score + EPS >= a else "B" if score + EPS >= b else "C" if score + EPS >= c else "D"


def rating(components: dict, weights: dict, thresholds=(85, 70, 50)) -> dict:
	"""components: {measure: percent or None}; weights: {measure: weight}. Measures without data are left out
	and the remaining weights are scaled up. Returns {"score", "grade", "lines": [{component, value, weight,
	weighted}]}."""
	usable = {k: v for k, v in components.items() if v is not None and _f(weights.get(k)) > EPS}
	total = sum(_f(weights[k]) for k in usable)
	lines, score = [], None
	if total > EPS:
		score = 0.0
		for k, v in usable.items():
			share = _f(weights[k]) / total * 100
			points = _f(v) * share / 100
			score += points
			lines.append(
				{
					"component": k,
					"value": round(_f(v), 2),
					"weight": round(share, 2),
					"weighted": round(points, 2),
				}
			)
		score = round(score, 2)
	for k in components:
		if k not in usable:
			lines.append({"component": k, "value": None, "weight": 0.0, "weighted": 0.0})
	return {"score": score, "grade": grade(score, *thresholds), "lines": lines}


# ---------------------------------------------------------------- deadlines and the opening
def seconds_left(now: datetime, deadline: datetime) -> int:
	return max(int((deadline - now).total_seconds()), 0) if deadline else 0


def is_open_for_bids(now: datetime, deadline: datetime | None) -> bool:
	return bool(deadline) and now < deadline


def quorum_met(confirmed: int, quorum: int) -> bool:
	return confirmed >= max(int(quorum or 1), 1)


def standstill_end(start: datetime, days: int) -> datetime:
	return start + timedelta(days=int(days or 0))


# ---------------------------------------------------------------- seals
def canonical_json(value) -> str:
	"""One spelling of a payload, so the same bid always hashes the same."""

	def normal(v):
		if isinstance(v, float):
			return round(v, 6)
		if isinstance(v, dict):
			return {str(k): normal(x) for k, x in v.items()}
		if isinstance(v, list | tuple):
			return [normal(x) for x in v]
		if isinstance(v, datetime | date):
			return v.isoformat()
		return v

	return json.dumps(normal(value), sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def seal_hash(
	tender: str, supplier: str, revision: int, technical: dict, commercial: dict, submitted_on
) -> str:
	"""The SHA-256 fingerprint printed on the bidder's receipt and checked when the bid is opened."""
	body = canonical_json(
		{
			"tender": tender,
			"supplier": supplier,
			"revision": int(revision or 0),
			"technical": technical,
			"commercial": commercial,
			"submitted_on": str(submitted_on),
		}
	)
	return hashlib.sha256(body.encode()).hexdigest()


# ---------------------------------------------------------------- duplicate vendors
FREE_MAIL = {
	"gmail.com",
	"yahoo.com",
	"hotmail.com",
	"outlook.com",
	"live.com",
	"icloud.com",
	"aol.com",
	"proton.me",
	"protonmail.com",
	"mail.com",
	"gmx.com",
	"yandex.com",
	"zoho.com",
}
LEGAL_WORDS = r"\b(the|limited|ltd|llc|inc|incorporated|co|company|corp|corporation|pvt|private|plc|gmbh|sa|sarl|bv|ag|llp|lp|group|holdings|trading|enterprises?)\b"


def normalise_company(name: str) -> str:
	text = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
	text = re.sub(LEGAL_WORDS, " ", text)
	return " ".join(text.split())


def _clean(value) -> str:
	return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def duplicate_signals(candidate: dict, others: list[dict]) -> list[str]:
	"""Why `candidate` may already be known: matching tax or registration number, bank account, email or
	company domain, or a very similar name. others: [{"label", "tax_id", "registration_number", "iban",
	"bank_account_no", "email", "company_name"}]."""
	out = []
	name = normalise_company(candidate.get("company_name"))
	email = (candidate.get("email") or "").lower().strip()
	domain = email.split("@")[-1] if "@" in email else ""
	for o in others:
		label = o.get("label") or o.get("company_name")
		for field, what in (
			("tax_id", "tax ID"),
			("registration_number", "registration number"),
			("iban", "IBAN"),
			("bank_account_no", "bank account"),
		):
			if _clean(candidate.get(field)) and _clean(candidate.get(field)) == _clean(o.get(field)):
				out.append(f"Same {what} as {label}")
		other_email = (o.get("email") or "").lower().strip()
		if email and email == other_email:
			out.append(f"Same email as {label}")
		elif domain and domain not in FREE_MAIL and other_email.endswith("@" + domain):
			out.append(f"Same email domain ({domain}) as {label}")
		other_name = normalise_company(o.get("company_name"))
		if (
			name
			and other_name
			and (name == other_name or difflib.SequenceMatcher(None, name, other_name).ratio() >= 0.9)
		):
			out.append(f"Similar name to {label}")
	return list(dict.fromkeys(out))
