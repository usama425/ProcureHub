"""Tenders: drafting (from ERPNext Material Requests), publishing and inviting vendors, questions and answers,
addenda, closing at the deadline and reminders."""

import frappe
from frappe import _
from frappe.utils import add_days, add_to_date, cint, flt, get_datetime, now_datetime, nowdate

from procure_hub.utils import emails
from procure_hub.utils.identity import bidding_blocker
from procure_hub.utils.notify import notify, publish, users_with_roles
from procure_hub.utils.settings import default_company, setting, setting_int

TENDER = "Procure Tender"
PUBLIC_TYPES = ("Open Tender", "Framework Agreement")
LIVE = ("Published", "Closed", "Under Evaluation", "Evaluated", "Awarded")


def apply_template(tender, template: str | None = None) -> None:
	"""Copy an evaluation template's method, weights and criteria onto a draft tender."""
	template = template or tender.evaluation_template
	if not template:
		return
	t = frappe.get_cached_doc("Procure Evaluation Template", template)
	tender.evaluation_method = t.evaluation_method
	tender.two_envelope = t.two_envelope
	tender.technical_weight = t.technical_weight
	tender.pass_mark = t.pass_mark
	tender.set(
		"criteria",
		[
			{
				"criterion": c.criterion,
				"criterion_type": c.criterion_type,
				"weight": c.weight,
				"max_score": c.max_score,
				"guidance": c.guidance,
			}
			for c in t.criteria
		],
	)


def new_tender(category: str | None = None, company: str | None = None):
	"""A draft tender with the defaults from ProcureHub Settings and the category."""
	tender = frappe.new_doc(TENDER)
	company = company or default_company()
	days = max(setting_int("submission_days", 14), 1)
	question_days = min(setting_int("clarification_days", 7), days - 1)
	tender.update(
		{
			"company": company,
			"currency": frappe.get_cached_value("Company", company, "default_currency") if company else None,
			"category": category,
			"submission_deadline": get_datetime(f"{add_days(nowdate(), days)} 12:00:00"),
			"clarification_deadline": get_datetime(f"{add_days(nowdate(), question_days)} 12:00:00")
			if question_days > 0
			else None,
			"bid_validity_days": setting_int("bid_validity_days", 90),
			"technical_weight": setting("technical_weight", 70),
			"pass_mark": setting("pass_mark", 70),
			"opening_quorum": setting_int("opening_quorum", 2),
			"evaluation_template": (
				frappe.db.get_value("Procure Category", category, "default_template") if category else None
			)
			or setting("default_evaluation_template"),
			"buyer": (frappe.db.get_value("Procure Category", category, "buyer") if category else None)
			or frappe.session.user,
		}
	)
	apply_template(tender)
	return tender


def from_material_requests(
	material_requests: list[str], category: str | None = None, title: str | None = None
) -> str:
	"""A draft tender for what is still to be ordered on purchase Material Requests."""
	material_requests = [m for m in dict.fromkeys(material_requests or []) if m]
	if not material_requests:
		frappe.throw(_("Choose the Material Requests."))
	mrs = frappe.get_all(
		"Material Request",
		filters={"name": ("in", material_requests)},
		fields=["name", "company", "docstatus", "material_request_type", "status", "set_warehouse"],
	)
	companies = {m.company for m in mrs}
	if len(companies) != 1:
		frappe.throw(_("The Material Requests must be of one company."))
	for m in mrs:
		if (
			m.docstatus != 1
			or m.material_request_type != "Purchase"
			or m.status in ("Stopped", "Cancelled", "Ordered")
		):
			frappe.throw(_("{0} is not an open purchase request.").format(m.name))
	tender = new_tender(category, companies.pop())
	tender.title = title or _("Purchase of {0}").format(", ".join(material_requests))
	tender.description = _("Supply of the items listed below, as requested on {0}.").format(
		", ".join(material_requests)
	)
	warehouse = None
	for row in frappe.get_all(
		"Material Request Item",
		filters={"parent": ("in", material_requests), "parenttype": "Material Request"},
		fields=[
			"name",
			"parent",
			"item_code",
			"item_name",
			"description",
			"qty",
			"ordered_qty",
			"uom",
			"stock_uom",
			"conversion_factor",
			"schedule_date",
			"warehouse",
		],
		order_by="parent asc, idx asc",
	):
		left = flt(row.qty) - flt(row.ordered_qty) / (flt(row.conversion_factor) or 1)
		if left <= 0:
			continue
		warehouse = warehouse or row.warehouse
		tender.append(
			"items",
			{
				"item_code": row.item_code,
				"item_name": row.item_name,
				"description": row.description or row.item_name or row.item_code,
				"qty": left,
				"uom": row.uom or row.stock_uom,
				"required_by": row.schedule_date,
				"material_request": row.parent,
				"material_request_item": row.name,
			},
		)
	if not tender.items:
		frappe.throw(_("Everything on these Material Requests has been ordered."))
	tender.deliver_to = warehouse or next((m.set_warehouse for m in mrs if m.set_warehouse), None)
	tender.insert()
	for m in material_requests:
		frappe.db.set_value("Material Request", m, "procure_tender", tender.name, update_modified=False)
	return tender.name


# ---------------------------------------------------------------- publishing and inviting
def category_vendors(category: str) -> list[str]:
	"""Vendors that supply a category (or one of its sub-categories) and may bid."""
	categories = {category}
	frontier = [category]
	while frontier:
		children = frappe.get_all(
			"Procure Category", filters={"parent_category": ("in", frontier), "is_active": 1}, pluck="name"
		)
		frontier = [c for c in children if c not in categories]
		categories.update(frontier)
	suppliers = frappe.get_all(
		"Procure Vendor Category",
		filters={"parenttype": "Procure Vendor", "category": ("in", list(categories))},
		pluck="parent",
		distinct=True,
	)
	return frappe.get_all(
		"Procure Vendor",
		filters={"name": ("in", suppliers or [""]), "status": ("in", ("Active", "Under Watch"))},
		pluck="name",
	)


def on_publish(tender) -> None:
	"""Called when the tender is submitted: invite the vendors and tell the committee."""
	now = now_datetime()
	invite = [r.supplier for r in tender.invitations]
	if tender.tender_type in PUBLIC_TYPES and setting_int("notify_category_vendors", 1):
		invite += [s for s in category_vendors(tender.category) if s not in invite]
	tender.db_set({"status": "Published", "published_on": now}, update_modified=False)
	invite_suppliers(tender, invite)
	notify(
		[r.user for r in tender.committee],
		_("You are on the committee of tender {0}").format(tender.title),
		doctype=TENDER,
		name=tender.name,
	)
	publish("tender", tender=tender.name)
	# the form gets the invitations and status written above
	tender.reload()


def invite_suppliers(tender, suppliers: list[str]) -> int:
	"""Add invitations (also after publishing) and email the vendors. Returns how many were invited."""
	if isinstance(tender, str):
		tender = frappe.get_doc(TENDER, tender)
	have = {r.supplier: r for r in tender.invitations}
	now = now_datetime()
	invited = 0
	for supplier in dict.fromkeys(suppliers or []):
		vendor = frappe.db.get_value(
			"Procure Vendor", supplier, ["name", "status", "compliance_status", "primary_email"], as_dict=True
		)
		if not vendor:
			continue
		row = have.get(supplier)
		if row and row.invited_on:
			continue
		values = {"supplier": supplier, "email": vendor.primary_email, "invited_on": now}
		if row:
			frappe.db.set_value("Procure Tender Invitation", row.name, values, update_modified=False)
		else:
			child = frappe.get_doc(
				{
					"doctype": "Procure Tender Invitation",
					"parent": tender.name,
					"parenttype": TENDER,
					"parentfield": "invitations",
					"idx": len(have) + invited + 1,
					"docstatus": tender.docstatus,
					**values,
				}
			)
			child.db_insert()
		emails.invitation(tender, supplier)
		invited += 1
	return invited


def visible_to(tender, supplier: str | None) -> bool:
	"""Open tenders are public; restricted tenders and RFQs only for invited vendors."""
	if tender.docstatus != 1 or tender.status not in LIVE:
		return False
	if tender.tender_type in PUBLIC_TYPES:
		return True
	return bool(supplier) and frappe.db.exists(
		"Procure Tender Invitation", {"parenttype": TENDER, "parent": tender.name, "supplier": supplier}
	)


def invitation_of(tender: str, supplier: str):
	return frappe.db.get_value(
		"Procure Tender Invitation",
		{"parenttype": TENDER, "parent": tender, "supplier": supplier},
		"*",
		as_dict=True,
	)


def record_view(tender, supplier: str) -> None:
	row = invitation_of(tender.name, supplier)
	if row and not row.viewed_on:
		frappe.db.set_value(
			"Procure Tender Invitation", row.name, "viewed_on", now_datetime(), update_modified=False
		)
	elif not row and tender.tender_type in PUBLIC_TYPES and tender.status == "Published":
		# a vendor who found an open tender on its own counts as invited from now on
		frappe.get_doc(
			{
				"doctype": "Procure Tender Invitation",
				"parent": tender.name,
				"parenttype": TENDER,
				"parentfield": "invitations",
				"idx": frappe.db.count(
					"Procure Tender Invitation", {"parent": tender.name, "parenttype": TENDER}
				)
				+ 1,
				"docstatus": 1,
				"supplier": supplier,
				"email": frappe.db.get_value("Procure Vendor", supplier, "primary_email"),
				"viewed_on": now_datetime(),
			}
		).db_insert()


def respond(tender, supplier: str, response: str, reason: str | None = None) -> None:
	if response not in ("Interested", "Declined"):
		frappe.throw(_("Unknown response."))
	if tender.status != "Published":
		frappe.throw(_("This tender is no longer open."))
	if response == "Declined" and not (reason or "").strip():
		frappe.throw(_("Please tell us why you won't bid: it helps us improve our tenders."))
	record_view(tender, supplier)
	row = invitation_of(tender.name, supplier)
	frappe.db.set_value(
		"Procure Tender Invitation",
		row.name,
		{"response": response, "decline_reason": (reason or "").strip() or None},
		update_modified=False,
	)
	publish("tender", tender=tender.name)


def participants(tender: str) -> list[str]:
	"""Vendors taking part: invited (and not declined) or with a bid."""
	rows = frappe.get_all(
		"Procure Tender Invitation",
		filters={"parenttype": TENDER, "parent": tender},
		fields=["supplier", "response"],
	)
	out = [r.supplier for r in rows if r.response != "Declined"]
	out += frappe.get_all("Procure Bid", filters={"tender": tender}, pluck="supplier")
	return list(dict.fromkeys(out))


# ---------------------------------------------------------------- questions and addenda
def ask(tender, supplier: str, question: str) -> str:
	question = (question or "").strip()
	if not question:
		frappe.throw(_("Write your question."))
	if len(question) > 4000:
		frappe.throw(_("Please keep the question under 4000 characters."))
	now = now_datetime()
	until = tender.clarification_deadline or tender.submission_deadline
	if tender.status != "Published" or now > get_datetime(until):
		frappe.throw(_("Questions on this tender closed on {0}.").format(frappe.utils.format_datetime(until)))
	doc = frappe.get_doc(
		{
			"doctype": "Procure Tender Clarification",
			"tender": tender.name,
			"supplier": supplier,
			"question": question,
			"asked_on": now,
			"status": "Open",
		}
	)
	doc.flags.ignore_permissions = True
	doc.insert()
	notify(
		[tender.buyer] if tender.buyer else users_with_roles(),
		_("New question on {0}").format(tender.title),
		question[:200],
		"Procure Tender Clarification",
		doc.name,
	)
	return doc.name


def answer(name: str, text: str, publish_to_all: int = 1) -> None:
	doc = frappe.get_doc("Procure Tender Clarification", name)
	doc.check_permission("write")
	if not (text or "").strip():
		frappe.throw(_("Write the answer."))
	doc.update(
		{
			"answer": text,
			"publish_to_all": cint(publish_to_all),
			"status": "Answered",
			"answered_by": frappe.session.user,
			"answered_on": now_datetime(),
		}
	)
	doc.save()


def on_answer(doc) -> None:
	"""Called by the clarification when it is answered."""
	tender = frappe.get_doc(TENDER, doc.tender)
	suppliers = participants(tender.name) if doc.publish_to_all else [doc.supplier]
	emails.tender_update(
		tender,
		suppliers,
		"Clarification",
		_("Answer to a question"),
		f"<p><b>{frappe.utils.escape_html(doc.question)}</b></p>{doc.answer or ''}",
	)
	publish("tender", tender=tender.name)


def published_answers(tender: str) -> list:
	return frappe.get_all(
		"Procure Tender Clarification",
		filters={"tender": tender, "status": "Answered", "publish_to_all": 1},
		fields=["name", "question", "answer", "answered_on"],
		order_by="answered_on asc",
	)


def on_addendum(addendum) -> None:
	"""Called when an addendum is issued: move the deadlines and tell every vendor taking part."""
	tender = frappe.get_doc(TENDER, addendum.tender)
	values = {}
	if addendum.new_submission_deadline:
		values["submission_deadline"] = addendum.new_submission_deadline
		if not tender.opening_on or get_datetime(tender.opening_on) < get_datetime(
			addendum.new_submission_deadline
		):
			values["opening_on"] = addendum.new_submission_deadline
	if addendum.new_clarification_deadline:
		values["clarification_deadline"] = addendum.new_clarification_deadline
	if values:
		tender.flags.from_addendum = True
		tender.db_set(values, update_modified=False)
	emails.tender_update(tender, participants(tender.name), "Addendum", addendum.title, addendum.changes)
	publish("tender", tender=tender.name)


def acknowledge(addendum: str, supplier: str) -> None:
	doc = frappe.get_doc("Procure Tender Addendum", addendum)
	if doc.docstatus != 1:
		frappe.throw(_("Unknown addendum."))
	if any(r.supplier == supplier for r in doc.acknowledgements):
		return
	frappe.get_doc(
		{
			"doctype": "Procure Addendum Acknowledgement",
			"parent": doc.name,
			"parenttype": "Procure Tender Addendum",
			"parentfield": "acknowledgements",
			"idx": len(doc.acknowledgements) + 1,
			"docstatus": 1,
			"supplier": supplier,
			"acknowledged_by": frappe.session.user,
			"acknowledged_on": now_datetime(),
		}
	).db_insert()


def addenda(tender: str) -> list:
	return frappe.get_all(
		"Procure Tender Addendum",
		filters={"tender": tender, "docstatus": 1},
		fields=["name", "title", "changes", "issued_on", "new_submission_deadline", "attachment"],
		order_by="issued_on asc",
	)


def unacknowledged(tender: str, supplier: str) -> list[str]:
	done = set(
		frappe.get_all(
			"Procure Addendum Acknowledgement",
			filters={"parenttype": "Procure Tender Addendum", "supplier": supplier},
			pluck="parent",
		)
	)
	return [a.name for a in addenda(tender) if a.name not in done]


# ---------------------------------------------------------------- deadlines
def close(tender_name: str) -> None:
	"""Bids are due: close the tender and get the opening ready."""
	from procure_hub.utils import bidding

	tender = frappe.get_doc(TENDER, tender_name, for_update=True)
	if tender.status != "Published":
		return
	received = frappe.db.count("Procure Bid", {"tender": tender.name, "status": "Submitted"})
	tender.db_set(
		{"status": "Closed", "closed_on": now_datetime(), "bids_received": received}, update_modified=False
	)
	team = [tender.buyer] if tender.buyer else users_with_roles()
	if not received:
		notify(
			team, _("No bids were received for {0}").format(tender.title), doctype=TENDER, name=tender.name
		)
		publish("tender", tender=tender.name)
		return
	if received < setting_int("min_bids_warning", 3):
		notify(
			team,
			_("Only {0} bid(s) were received for {1}").format(received, tender.title),
			doctype=TENDER,
			name=tender.name,
		)
	bidding.schedule_opening(tender, "Technical" if tender.two_envelope else "All")
	publish("tender", tender=tender.name)


def close_due() -> int:
	names = frappe.get_all(
		TENDER,
		filters={"docstatus": 1, "status": "Published", "submission_deadline": ("<=", now_datetime())},
		pluck="name",
	)
	for name in names:
		frappe.db.savepoint("procure_close")
		try:
			close(name)
		except Exception:
			frappe.db.rollback(save_point="procure_close")
			frappe.log_error(title=f"ProcureHub: closing {name} failed")
	return len(names)


def remind() -> int:
	"""Remind invited vendors who haven't bid that the deadline is near (once per tender)."""
	hours = setting_int("reminder_hours", 24)
	if not hours:
		return 0
	now = now_datetime()
	sent = 0
	for t in frappe.get_all(
		TENDER,
		filters={
			"docstatus": 1,
			"status": "Published",
			"submission_deadline": ("between", (now, add_to_date(now, hours=hours))),
		},
		fields=["name"],
	):
		tender = frappe.get_doc(TENDER, t.name)
		left = max(int((get_datetime(tender.submission_deadline) - now).total_seconds() // 3600), 1)
		bidders = set(
			frappe.get_all(
				"Procure Bid", filters={"tender": tender.name, "status": "Submitted"}, pluck="supplier"
			)
		)
		for row in tender.invitations:
			if row.reminded_on or row.response == "Declined" or row.supplier in bidders:
				continue
			vendor = frappe.db.get_value(
				"Procure Vendor", row.supplier, ["status", "compliance_status"], as_dict=True
			)
			if not vendor or bidding_blocker(vendor):
				continue
			emails.deadline_reminder(tender, row.supplier, left)
			frappe.db.set_value(
				"Procure Tender Invitation", row.name, "reminded_on", now, update_modified=False
			)
			sent += 1
	return sent


def on_cancel(tender) -> None:
	tender.db_set("status", "Cancelled", update_modified=False)
	for name in frappe.get_all(
		"Procure Bid Opening", filters={"tender": tender.name, "status": "Scheduled"}, pluck="name"
	):
		frappe.db.set_value("Procure Bid Opening", name, "status", "Cancelled")
	for name in frappe.get_all(
		"Procure Bid", filters={"tender": tender.name, "status": ("in", ("Draft", "Submitted"))}, pluck="name"
	):
		frappe.db.set_value("Procure Bid", name, "status", "Withdrawn", update_modified=False)
	emails.tender_update(tender, participants(tender.name), "Cancelled", _("Tender cancelled"))
	publish("tender", tender=tender.name)
