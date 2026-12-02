// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Complaint", {
	refresh(frm) {
		if (frm.is_new() || !["Open", "Under Review"].includes(frm.doc.status)) return;
		frm.add_custom_button(__("Decide"), () => {
			frappe.prompt(
				[
					{ fieldname: "status", fieldtype: "Select", label: __("Decision"), options: "Dismissed\nUpheld", reqd: 1 },
					{ fieldname: "decision", fieldtype: "Small Text", label: __("Reasons"), reqd: 1 },
				],
				async (v) => {
					await procure_hub.call("decide_complaint", { name: frm.doc.name, status: v.status, decision: v.decision });
					frm.reload_doc();
				},
				__("Decide the complaint"),
				__("Save")
			);
		}).addClass("btn-primary");
	},
});
