"""Sealed bids: drafting and submitting on the portal, withdrawing before the deadline, and the opening.

The opening needs the deadline to have passed and a quorum of the tender's opening committee to have
confirmed they are present. Opening decrypts the envelopes, checks every seal (content and attached files),
writes the prices into the bid (unit prices prevail, converted to the tender's currency) and builds the
opening register. With two envelopes, prices are opened later and only for bids that passed the technical
evaluation; the others stay sealed.
"""

import hashlib

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, format_datetime, get_datetime, getdate, now_datetime, nowdate

from procure_hub.utils import emails, files, sealing, tenders
from procure_hub.utils.calculations import is_open_for_bids, quorum_met, seconds_left
from procure_hub.utils.identity import bidding_blocker
from procure_hub.utils.notify import notify, publish, users_with_roles
from procure_hub.utils.permissions import is_manager
from procure_hub.utils.scoring import abnormally_low, apply_discount, check_arithmetic
from procure_hub.utils.settings import setting_float, setting_int

BID = "Procure Bid"
OPENING = "Procure Bid Opening"
TENDER = "Procure Tender"
COMPLIANCE = ("Full", "Partial", "No Bid")
ANSWERS = ("Complies", "Partially Complies", "Does Not Comply")


# ---------------------------------------------------------------- the vendor's bid
def find(tender: str, supplier: str):
	name = frappe.db.get_value(BID, {"tender": tender, "supplier": supplier}, "name")
	return frappe.get_doc(BID, name, for_update=True) if name else None


def _get_or_create(tender, supplier: str):
	bid = find(tender.name, supplier)
	if bid:
		return bid
	bid = frappe.get_doc(
		{"doctype": BID, "tender": tender.name, "supplier": supplier, "status": "Draft", "revision": 0}
	)
	bid.flags.ignore_permissions = True
	bid.insert()
	return bid


def check_can_bid(tender, vendor) -> None:
	if tender.docstatus != 1 or tender.status != "Published":
		frappe.throw(_("This tender isn't open for bids."))
	if not is_open_for_bids(now_datetime(), get_datetime(tender.submission_deadline)):
		frappe.throw(_("Bids closed on {0}.").format(format_datetime(tender.submission_deadline)))
	if not tenders.visible_to(tender, vendor.name):
		frappe.throw(_("This tender is by invitation only."), frappe.PermissionError)
	blocker = bidding_blocker(vendor)
	if blocker:
		frappe.throw(blocker)


def clean(tender, data: dict) -> tuple[dict, dict]:
	"""The technical and commercial envelopes from what the portal sent, checked against the tender."""
	data = frappe._dict(data or {})
	items = {r.name: r for r in tender.items}
	lines = []
	for line in data.get("lines") or []:
		key = line.get("tender_item")
		if key not in items:
			continue
		compliance = line.get("compliance") if line.get("compliance") in COMPLIANCE else "Full"
		rate = flt(line.get("rate"), 6)
		if rate < 0:
			frappe.throw(_("Prices can't be negative."))
		qty = flt(line.get("qty"), 6) or flt(items[key].qty)
		lines.append(
			{
				"tender_item": key,
				"rate": 0.0 if compliance == "No Bid" else rate,
				"qty": qty,
				"amount": None if line.get("amount") in (None, "") else flt(line.get("amount"), 2),
				"lead_time_days": cint(line.get("lead_time_days")),
				"brand": (line.get("brand") or "").strip()[:140],
				"compliance": compliance,
				"remarks": (line.get("remarks") or "").strip()[:500],
			}
		)
	criteria = {c.criterion for c in tender.criteria}
	responses = [
		{
			"criterion": r.get("criterion"),
			"compliance": r.get("compliance") if r.get("compliance") in ANSWERS else "Complies",
			"response": (r.get("response") or "").strip()[:5000],
		}
		for r in data.get("responses") or []
		if r.get("criterion") in criteria
	]
	currency = data.get("currency") or tender.currency
	if not frappe.db.get_value("Currency", currency, "enabled"):
		frappe.throw(_("Currency {0} isn't available.").format(currency))
	technical = {"responses": responses, "notes": (data.get("notes") or "").strip()[:10000]}
	commercial = {
		"currency": currency,
		"lines": lines,
		"discount_percent": min(max(flt(data.get("discount_percent")), 0), 100),
		"validity_until": str(getdate(data.get("validity_until")))
		if data.get("validity_until")
		else str(add_days(nowdate(), cint(tender.bid_validity_days) or setting_int("bid_validity_days", 90))),
		"lead_time_days": cint(data.get("lead_time_days")),
		"payment_terms": (data.get("payment_terms") or "").strip()[:1000],
	}
	return technical, commercial


def _mark_interest(tender, supplier: str, status: str | None = None) -> None:
	tenders.record_view(tender, supplier)
	row = tenders.invitation_of(tender.name, supplier)
	if row:
		values = {"bid_status": status} if status else {}
		if row.response != "Interested":
			values["response"] = "Interested"
		if values:
			frappe.db.set_value("Procure Tender Invitation", row.name, values, update_modified=False)


def save_draft(tender_name: str, vendor, data: dict) -> dict:
	tender = frappe.get_doc(TENDER, tender_name)
	check_can_bid(tender, vendor)
	bid = _get_or_create(tender, vendor.name)
	if bid.status == "Submitted":
		frappe.throw(_("Your bid is submitted and sealed: withdraw it first to change it."))
	technical, commercial = clean(tender, data)
	bid.technical_payload = sealing.seal(technical)
	bid.commercial_payload = sealing.seal(commercial)
	bid.status = "Draft"
	bid.flags.ignore_permissions = True
	bid.save()
	_mark_interest(tender, vendor.name, "Draft")
	return state(tender, vendor)


def _file_prints(bid) -> list[dict]:
	out = []
	for f in files.files_of(BID, bid.name):
		content = frappe.get_doc("File", f.name).get_content()
		if isinstance(content, str):
			content = content.encode()
		out.append(
			{"file": f.name, "file_name": f.file_name, "sha256": hashlib.sha256(content or b"").hexdigest()}
		)
	return out


def submit(tender_name: str, vendor, data: dict, declaration: dict) -> dict:
	tender = frappe.get_doc(TENDER, tender_name)
	check_can_bid(tender, vendor)
	declaration = frappe._dict(declaration or {})
	if not (cint(declaration.accept_terms) and cint(declaration.no_collusion)):
		frappe.throw(_("Please confirm the declarations before submitting."))
	pending = tenders.unacknowledged(tender.name, vendor.name)
	if pending:
		frappe.throw(_("Please acknowledge addendum {0} first.").format(", ".join(pending)))
	bid = _get_or_create(tender, vendor.name)
	if bid.status == "Submitted":
		frappe.throw(_("Your bid is already submitted."))
	technical, commercial = clean(tender, data)
	quoted = [line for line in commercial["lines"] if line["compliance"] != "No Bid" and line["rate"] > 0]
	if not quoted:
		frappe.throw(_("Enter a price for at least one item."))
	if tender.award_basis == "Whole Tender" and len(quoted) < len(tender.items):
		frappe.throw(_("This tender is awarded as a whole: quote every item."))
	answered = {r["criterion"] for r in technical["responses"] if r["response"]}
	missing = [
		c.criterion
		for c in tender.criteria
		if c.criterion_type != "Pass/Fail" and c.criterion not in answered
	]
	if missing:
		frappe.throw(_("Please answer: {0}").format(", ".join(missing)))
	technical["files"] = _file_prints(bid)
	bid.revision = cint(bid.revision) + 1
	bid.submitted_on = now_datetime().replace(microsecond=0)
	bid.submitted_by = frappe.session.user
	bid.seal_hash = sealing.fingerprint(bid, technical, commercial)
	bid.technical_payload = sealing.seal(technical)
	bid.commercial_payload = sealing.seal(commercial)
	bid.status = "Submitted"
	bid.declaration_accepted = 1
	bid.addenda_acknowledged = len(tenders.addenda(tender.name))
	bid.flags.ignore_permissions = True
	bid.save()
	_mark_interest(tender, vendor.name, "Submitted")
	_count_bids(tender)
	emails.bid_receipt(bid, tender)
	publish("bid", tender=tender.name)
	return {
		"name": bid.name,
		"revision": bid.revision,
		"submitted_on": str(bid.submitted_on),
		"seal_hash": bid.seal_hash,
	}


def withdraw(tender_name: str, vendor) -> None:
	tender = frappe.get_doc(TENDER, tender_name)
	check_can_bid(tender, vendor)
	bid = find(tender.name, vendor.name)
	if not bid or bid.status != "Submitted":
		frappe.throw(_("You have no submitted bid to withdraw."))
	bid.status = "Withdrawn"
	bid.flags.ignore_permissions = True
	bid.save()
	_mark_interest(tender, vendor.name, "Withdrawn")
	_count_bids(tender)
	publish("bid", tender=tender.name)


def reopen(tender_name: str, vendor) -> None:
	"""A withdrawn bid back to a draft, to change it and submit it again before the deadline."""
	tender = frappe.get_doc(TENDER, tender_name)
	check_can_bid(tender, vendor)
	bid = find(tender.name, vendor.name)
	if not bid or bid.status != "Withdrawn":
		frappe.throw(_("Only a withdrawn bid can be reopened."))
	bid.status = "Draft"
	bid.flags.ignore_permissions = True
	bid.save()
	_mark_interest(tender, vendor.name, "Draft")


def _count_bids(tender) -> None:
	tender.db_set(
		"bids_received",
		frappe.db.count(BID, {"tender": tender.name, "status": "Submitted"}),
		update_modified=False,
	)


def upload(tender_name: str, vendor, file_name: str, data: str) -> str:
	tender = frappe.get_doc(TENDER, tender_name)
	check_can_bid(tender, vendor)
	bid = _get_or_create(tender, vendor.name)
	if bid.status == "Submitted":
		frappe.throw(_("Your bid is sealed: withdraw it first to change its documents."))
	if len(files.files_of(BID, bid.name)) >= 20:
		frappe.throw(_("A bid can have up to 20 documents."))
	return files.attach(BID, bid.name, file_name, files.decode(file_name, data))


def remove_file(tender_name: str, vendor, file: str) -> None:
	tender = frappe.get_doc(TENDER, tender_name)
	check_can_bid(tender, vendor)
	bid = find(tender.name, vendor.name)
	if not bid or bid.status == "Submitted":
		frappe.throw(_("Your bid is sealed: withdraw it first to change its documents."))
	row = frappe.db.get_value("File", file, ["attached_to_doctype", "attached_to_name"], as_dict=True)
	if not row or row.attached_to_doctype != BID or row.attached_to_name != bid.name:
		frappe.throw(_("Unknown file."), frappe.PermissionError)
	frappe.delete_doc("File", file, ignore_permissions=True)


def state(tender, vendor) -> dict:
	"""Everything the bid page shows: the vendor's own bid, decrypted for them only."""
	bid = find(tender.name, vendor.name)
	deadline = get_datetime(tender.submission_deadline)
	out = {
		"status": bid.status if bid else None,
		"revision": bid.revision if bid else 0,
		"submitted_on": str(bid.submitted_on) if bid and bid.submitted_on else None,
		"seal_hash": bid.seal_hash if bid and bid.status == "Submitted" else None,
		"seconds_left": seconds_left(now_datetime(), deadline),
		"deadline": str(deadline),
		"can_edit": tender.status == "Published" and is_open_for_bids(now_datetime(), deadline),
		"blocker": bidding_blocker(vendor),
		"pending_addenda": tenders.unacknowledged(tender.name, vendor.name),
		"technical": {},
		"commercial": {},
		"files": [],
	}
	if bid and bid.status in ("Draft", "Submitted", "Withdrawn"):
		out["technical"] = sealing.unseal(bid.technical_payload)
		out["commercial"] = sealing.unseal(bid.commercial_payload)
		out["files"] = [
			{"name": f.name, "file_name": f.file_name, "file_size": f.file_size}
			for f in files.files_of(BID, bid.name)
		]
	elif bid:
		out["result"] = {
			"status": bid.status,
			"rank": bid.rank if bid.status in ("Awarded", "Partially Awarded", "Not Awarded") else None,
		}
	return out


# ---------------------------------------------------------------- the opening
def opening_members(tender) -> list[str]:
	return [
		r.user for r in tender.committee if r.committee_role in ("Opening", "Opening and Evaluation", "Chair")
	]


def schedule_opening(tender, envelope: str = "All") -> str:
	existing = frappe.db.get_value(
		OPENING, {"tender": tender.name, "envelope": envelope, "status": ("!=", "Cancelled")}
	)
	if existing:
		return existing
	members = list(dict.fromkeys(opening_members(tender))) or ([tender.buyer] if tender.buyer else [])
	quorum = min(cint(tender.opening_quorum) or setting_int("opening_quorum", 2), len(members)) or 1
	scheduled = get_datetime(tender.submission_deadline)
	if tender.opening_on and get_datetime(tender.opening_on) > scheduled:
		scheduled = get_datetime(tender.opening_on)
	doc = frappe.get_doc(
		{
			"doctype": OPENING,
			"tender": tender.name,
			"envelope": envelope,
			"status": "Scheduled",
			"scheduled_on": scheduled,
			"quorum": quorum,
			"attendees": [{"user": u} for u in members],
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	link = emails.portal_link(f"/desk/procure-bid-opening?opening={doc.name}")
	notify(
		members or users_with_roles(),
		_("Bids for {0} are ready to be opened").format(tender.title),
		doctype=OPENING,
		name=doc.name,
	)
	emails.committee_task(tender, members, "commercial" if envelope == "Commercial" else "opening", link)
	publish("opening", tender=tender.name, opening=doc.name)
	return doc.name


def confirm_presence(opening: str, remark: str | None = None) -> dict:
	doc = frappe.get_doc(OPENING, opening, for_update=True)
	if doc.status != "Scheduled":
		frappe.throw(_("This opening is {0}.").format(_(doc.status).lower()))
	deadline = get_datetime(frappe.db.get_value(TENDER, doc.tender, "submission_deadline"))
	if now_datetime() < deadline:
		frappe.throw(_("Bids are open until {0}.").format(format_datetime(deadline)))
	user = frappe.session.user
	row = next((a for a in doc.attendees if a.user == user), None)
	if not row:
		if not is_manager():
			frappe.throw(_("You are not on the opening committee."), frappe.PermissionError)
		row = doc.append("attendees", {"user": user})
	if not row.confirmed:
		row.confirmed = 1
		row.confirmed_on = now_datetime()
		row.remark = (remark or "").strip()[:140] or None
		doc.flags.ignore_permissions = True
		doc.save()
	publish("opening", tender=doc.tender, opening=doc.name)
	return opening_state(doc.name)


def opening_state(opening: str) -> dict:
	doc = frappe.get_doc(OPENING, opening)
	# the register's totals are permlevel 1: only those allowed to see them get them
	doc.apply_fieldlevel_read_permissions()
	tender = frappe.db.get_value(
		TENDER,
		doc.tender,
		["name", "title", "submission_deadline", "status", "two_envelope", "currency"],
		as_dict=True,
	)
	confirmed = sum(1 for a in doc.attendees if a.confirmed)
	waiting = frappe.db.count(
		BID, {"tender": doc.tender, "status": "Qualified" if doc.envelope == "Commercial" else "Submitted"}
	)
	return {
		"name": doc.name,
		"tender": tender,
		"envelope": doc.envelope,
		"status": doc.status,
		"scheduled_on": str(doc.scheduled_on) if doc.scheduled_on else None,
		"quorum": doc.quorum,
		"confirmed": confirmed,
		"quorum_met": quorum_met(confirmed, doc.quorum),
		"deadline_passed": now_datetime() >= get_datetime(tender.submission_deadline),
		"sealed_bids": waiting,
		"attendees": [
			{
				"user": a.user,
				"full_name": a.full_name or frappe.utils.get_fullname(a.user),
				"confirmed": a.confirmed,
				"confirmed_on": str(a.confirmed_on) if a.confirmed_on else None,
				"me": a.user == frappe.session.user,
			}
			for a in doc.attendees
		],
		"register": [r.as_dict() for r in doc.register] if doc.status == "Opened" else [],
		"opened_on": str(doc.opened_on) if doc.opened_on else None,
		"seal_failures": doc.seal_failures,
	}


def _exchange_rate(from_currency: str, to_currency: str, day=None) -> float:
	if not from_currency or from_currency == to_currency:
		return 1.0
	try:
		from erpnext.setup.utils import get_exchange_rate

		return flt(get_exchange_rate(from_currency, to_currency, day or nowdate()), 9)
	except Exception:
		frappe.clear_last_message()
		return 0.0


def _files_ok(bid, technical: dict) -> bool:
	expected = {(f["file"], f["sha256"]) for f in technical.get("files") or []}
	return expected == {(f["file"], f["sha256"]) for f in _file_prints(bid)}


def write_technical(bid, technical: dict) -> None:
	bid.set(
		"responses",
		[
			{
				"criterion": r.get("criterion"),
				"compliance": r.get("compliance"),
				"response": r.get("response"),
			}
			for r in technical.get("responses") or []
		],
	)
	bid.technical_notes = technical.get("notes")


def write_commercial(bid, commercial: dict, tender) -> None:
	items = {r.name: r for r in tender.items}
	quoted = [
		dict(line, key=line["tender_item"])
		for line in commercial.get("lines") or []
		if line.get("tender_item") in items
	]
	checked, total, corrected = check_arithmetic(quoted)
	rows = []
	for line in checked:
		item = items[line["key"]]
		rows.append(
			{
				"tender_item": item.name,
				"item_code": item.item_code,
				"description": item.description,
				"lot": item.lot,
				"qty": line["qty"],
				"uom": item.uom,
				"rate": line["rate"],
				"amount": line["amount"],
				"quoted_amount": line["quoted_amount"],
				"lead_time_days": line.get("lead_time_days"),
				"brand": line.get("brand"),
				"compliance": line.get("compliance") or "Full",
				"remarks": line.get("remarks"),
			}
		)
	bid.set("items", rows)
	bid.currency = commercial.get("currency") or tender.currency
	bid.total_amount = apply_discount(total, commercial.get("discount_percent"))
	bid.exchange_rate = _exchange_rate(bid.currency, tender.currency)
	bid.evaluated_total = flt(bid.total_amount * bid.exchange_rate, 2)
	bid.arithmetic_corrected = 1 if corrected else 0
	bid.validity_until = commercial.get("validity_until")
	bid.lead_time_days = commercial.get("lead_time_days")
	bid.payment_terms = commercial.get("payment_terms")


def open_envelopes(opening: str) -> dict:
	doc = frappe.get_doc(OPENING, opening, for_update=True)
	if doc.status != "Scheduled":
		frappe.throw(_("This opening is {0}.").format(_(doc.status).lower()))
	tender = frappe.get_doc(TENDER, doc.tender, for_update=True)
	now = now_datetime()
	if now < get_datetime(tender.submission_deadline) or (
		doc.scheduled_on and now < get_datetime(doc.scheduled_on)
	):
		frappe.throw(
			_("The opening is set for {0}.").format(
				format_datetime(doc.scheduled_on or tender.submission_deadline)
			)
		)
	user = frappe.session.user
	me = next((a for a in doc.attendees if a.user == user), None)
	if not (me and me.confirmed) and not is_manager():
		frappe.throw(_("Confirm that you are present first."), frappe.PermissionError)
	confirmed = sum(1 for a in doc.attendees if a.confirmed)
	if not quorum_met(confirmed, doc.quorum):
		frappe.throw(
			_("{0} of the {1} committee members needed are present.").format(confirmed, doc.quorum),
			title=_("No Quorum"),
		)
	envelope = doc.envelope
	status_in = "Qualified" if envelope == "Commercial" else "Submitted"
	bids = [
		frappe.get_doc(BID, n, for_update=True)
		for n in frappe.get_all(
			BID,
			filters={"tender": tender.name, "status": status_in},
			pluck="name",
			order_by="submitted_on asc",
		)
	]
	register, failures = [], 0
	for bid in bids:
		ok, technical, commercial = sealing.check(bid)
		ok = ok and _files_ok(bid, technical)
		if envelope in ("All", "Technical"):
			write_technical(bid, technical)
			bid.technical_opened_on = now
			bid.status = "Opened"
		if envelope in ("All", "Commercial"):
			write_commercial(bid, commercial, tender)
			bid.commercial_opened_on = now
		if envelope != "Commercial":
			bid.seal_verified = 1 if ok else 0
		elif not ok:
			bid.seal_verified = 0
		bid.flags.ignore_permissions = True
		bid.save()
		failures += 0 if ok else 1
		register.append(
			{
				"bid": bid.name,
				"supplier": bid.supplier,
				"vendor_name": bid.vendor_name,
				"submitted_on": bid.submitted_on,
				"revision": bid.revision,
				"currency": bid.currency if envelope != "Technical" else None,
				"total_amount": bid.total_amount if envelope != "Technical" else None,
				"seal_ok": 1 if ok else 0,
				"result": _("Opened") if ok else _("Seal broken"),
			}
		)
	if envelope != "Technical":
		low = abnormally_low(
			{b.name: b.evaluated_total for b in bids if flt(b.evaluated_total) > 0},
			setting_float("abnormally_low_percent", 30),
		)
		for b in bids:
			frappe.db.set_value(
				BID, b.name, "abnormally_low", 1 if b.name in low else 0, update_modified=False
			)
	doc.set("register", register)
	doc.update(
		{
			"status": "Opened",
			"opened_on": now,
			"opened_by": user,
			"bids_opened": len(bids),
			"seal_failures": failures,
		}
	)
	doc.flags.ignore_permissions = True
	doc.save()
	stage = "Technical Opened" if envelope == "Technical" else "Opened"
	values = {
		"opening_stage": stage,
		"status": "Under Evaluation",
		"bids_opened": frappe.db.count(
			BID, {"tender": tender.name, "status": ("not in", ("Draft", "Submitted", "Withdrawn"))}
		),
	}
	if envelope != "Commercial":
		values["opened_on"] = now
	tender.db_set(values, update_modified=False)
	from procure_hub.utils import evaluation

	if envelope in ("All", "Technical"):
		evaluation.create_sheets(tender.name)
	if envelope in ("All", "Commercial"):
		evaluation.consolidate(tender.name)
	_tell_bidders(tender, envelope, register)
	if failures:
		notify(
			users_with_roles(),
			_("{0} bid seal(s) failed at the opening of {1}").format(failures, tender.title),
			_("The content changed after submission. Look at the opening register."),
			OPENING,
			doc.name,
		)
	publish("opening", tender=tender.name, opening=doc.name)
	return opening_state(doc.name)


def _tell_bidders(tender, envelope: str, register: list[dict]) -> None:
	public = None
	if setting_int("share_opening_results", 1):
		public = [
			{
				"vendor_name": r["vendor_name"] or r["supplier"],
				"total": None if envelope == "Technical" else r["total_amount"],
				"currency": r["currency"],
			}
			for r in register
		]
	for r in register:
		emails.opening_result(tender, r["supplier"], envelope, public)


# ---------------------------------------------------------------- the buyer's decisions on single bids
def disqualify(bid_name: str, reason: str) -> None:
	from procure_hub.utils.evaluation import consolidate

	bid = frappe.get_doc(BID, bid_name)
	if bid.status not in ("Opened", "Qualified"):
		frappe.throw(_("Only opened bids can be disqualified."))
	if not (reason or "").strip():
		frappe.throw(_("Give the reason."))
	tender_status = frappe.db.get_value(TENDER, bid.tender, "status")
	if tender_status != "Under Evaluation":
		frappe.throw(_("The evaluation of this tender is over."))
	bid.db_set({"status": "Disqualified", "disqualified_reason": reason.strip()})
	consolidate(bid.tender)
	publish("bid", tender=bid.tender)


def requalify(bid_name: str) -> None:
	from procure_hub.utils.evaluation import consolidate

	bid = frappe.get_doc(BID, bid_name)
	if bid.status != "Disqualified":
		frappe.throw(_("This bid isn't disqualified."))
	if frappe.db.get_value(TENDER, bid.tender, "status") != "Under Evaluation":
		frappe.throw(_("The evaluation of this tender is over."))
	bid.db_set({"status": "Opened", "disqualified_reason": None})
	consolidate(bid.tender)
	publish("bid", tender=bid.tender)
