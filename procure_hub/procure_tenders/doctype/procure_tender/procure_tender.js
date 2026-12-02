// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Tender", {
	setup(frm) {
		frm.set_query("supplier", "invitations", () => ({ filters: { procure_status: ["in", ["Active", "Under Watch"]] } }));
		frm.set_query("category", () => ({ filters: { is_active: 1 } }));
		frm.set_query("deliver_to", () => ({ filters: { company: frm.doc.company, is_group: 0 } }));
		frm.set_query("user", "committee", () => ({ filters: { enabled: 1, user_type: "System User" } }));
	},

	category(frm) {
		if (!frm.doc.category || frm.doc.docstatus) return;
		frappe.db.get_value("Procure Category", frm.doc.category, ["default_template", "buyer"]).then((r) => {
			const c = (r && r.message) || {};
			if (c.default_template && !frm.doc.evaluation_template) frm.set_value("evaluation_template", c.default_template);
			if (c.buyer && !frm.doc.buyer) frm.set_value("buyer", c.buyer);
		});
	},

	async evaluation_template(frm) {
		if (!frm.doc.evaluation_template || frm.doc.docstatus) return;
		const t = await procure_hub.call("template_criteria", { template: frm.doc.evaluation_template });
		frm.set_value({ evaluation_method: t.evaluation_method, two_envelope: t.two_envelope, technical_weight: t.technical_weight, pass_mark: t.pass_mark });
		frm.clear_table("criteria");
		t.criteria.forEach((c) => frm.add_child("criteria", c));
		frm.refresh_field("criteria");
	},

	company(frm) {
		if (frm.doc.company && !frm.doc.currency) {
			frappe.db.get_value("Company", frm.doc.company, "default_currency").then((r) => frm.set_value("currency", r.message.default_currency));
		}
	},

	async refresh(frm) {
		if (frm.is_new()) return;
		const status = frm.doc.status;
		frm.add_custom_button(__("Tender Document"), () => window.open(procure_hub.print_url(frm.doctype, frm.doc.name, "Procure Tender Document")), __("Print"));
		if (frm.doc.docstatus !== 1) return;
		const s = await procure_hub.call("tender_summary", { tender: frm.doc.name });
		const deadline = frappe.datetime.str_to_obj(frm.doc.submission_deadline);
		if (status === "Published") {
			frm.dashboard.set_headline_alert(
				__("Open for bids until {0}: {1} invited, {2} viewed, {3} declined · {4} draft(s), {5} sealed bid(s) · {6} open question(s)", [
					frappe.datetime.str_to_user(frm.doc.submission_deadline), s.invited, s.viewed, s.declined, s.drafts, s.submitted, s.questions,
				]),
				"blue"
			);
			frm.add_custom_button(__("Invite Vendors"), () => procure_hub.invite_dialog(frm), __("Actions"));
			frm.add_custom_button(__("Issue Addendum"), () => frappe.new_doc("Procure Tender Addendum", { tender: frm.doc.name }), __("Actions"));
			frm.add_custom_button(__("Questions"), () => frappe.set_route("List", "Procure Tender Clarification", { tender: frm.doc.name }), __("View"));
			if (deadline && deadline <= new Date()) {
				frm.add_custom_button(__("Close Now"), async () => {
					await procure_hub.call("close_now", { tender: frm.doc.name });
					frm.reload_doc();
				}, __("Actions"));
			}
		}
		const scheduled = (s.openings || []).find((o) => o.status === "Scheduled");
		if (scheduled) {
			frm.add_custom_button(__("Go to the Opening"), () => frappe.set_route("procure-bid-opening", { opening: scheduled.name })).addClass("btn-primary");
			frm.dashboard.set_headline_alert(__("{0} sealed bid(s) are waiting to be opened.", [s.submitted]), "orange");
		}
		if (["Under Evaluation", "Evaluated", "Awarded"].includes(status)) {
			frm.add_custom_button(__("Comparison"), () => frappe.set_route("procure-comparison", { tender: frm.doc.name }));
			frm.add_custom_button(__("Evaluation Report"), () => window.open(procure_hub.print_url(frm.doctype, frm.doc.name, "Procure Evaluation Report")), __("Print"));
			frm.add_custom_button(__("Bids"), () => frappe.set_route("List", "Procure Bid", { tender: frm.doc.name }), __("View"));
		}
		if (s.award) frm.add_custom_button(__("Award"), () => frappe.set_route("Form", "Procure Award", s.award), __("View"));
		if (status === "Under Evaluation" && (s.evaluations || []).length) {
			const done = s.evaluations.filter((e) => e.docstatus === 1).length;
			frm.dashboard.set_headline_alert(__("{0} of {1} evaluators have submitted their scores.", [done, s.evaluations.length]), "purple");
		}
	},
});

frappe.provide("procure_hub");

procure_hub.invite_dialog = async (frm) => {
	const vendors = await procure_hub.call("category_vendors", { category: frm.doc.category });
	const invited = new Set((frm.doc.invitations || []).map((r) => r.supplier));
	const d = new frappe.ui.Dialog({
		title: __("Invite vendors"),
		fields: [
			{
				fieldname: "suppliers",
				fieldtype: "MultiSelectList",
				label: __("Vendors"),
				get_data: () =>
					vendors
						.filter((v) => !invited.has(v.name))
						.map((v) => ({ value: v.name, description: `${v.vendor_name || v.name} · ${__(v.compliance_status)}${v.rating_grade ? " · " + v.rating_grade : ""}` })),
			},
			{ fieldname: "other", fieldtype: "Link", options: "Supplier", label: __("Another vendor"),
				get_query: () => ({ filters: { procure_status: ["in", ["Active", "Under Watch"]] } }) },
		],
		primary_action_label: __("Invite"),
		primary_action: async (v) => {
			const suppliers = [...(v.suppliers || []), v.other].filter(Boolean);
			if (!suppliers.length) return;
			const n = await procure_hub.call("invite_vendors", { tender: frm.doc.name, suppliers });
			d.hide();
			frappe.show_alert({ message: __("{0} vendor(s) invited", [n]), indicator: "green" });
			frm.reload_doc();
		},
	});
	d.show();
};
