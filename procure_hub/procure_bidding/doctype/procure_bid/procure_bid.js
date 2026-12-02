// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Bid", {
	refresh(frm) {
		frm.disable_save();
		if (frm.doc.seal_hash) {
			frm.dashboard.set_headline(
				frm.doc.seal_verified
					? __("Seal checked at the opening: the bid is exactly what the bidder submitted.")
					: __("The seal didn't match at the opening: the content changed after submission."),
				frm.doc.seal_verified ? "green" : "red"
			);
		}
		if (["Opened", "Qualified", "Disqualified", "Awarded", "Partially Awarded", "Not Awarded"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Comparison"), () => frappe.set_route("procure-comparison", { tender: frm.doc.tender }));
			frm.add_custom_button(__("Receipt"), () => window.open(procure_hub.print_url(frm.doctype, frm.doc.name, "Procure Bid Receipt")), __("Print"));
			if (frm.doc.status === "Not Awarded") {
				frm.add_custom_button(__("Regret Letter"), () => window.open(procure_hub.print_url(frm.doctype, frm.doc.name, "Procure Regret Letter")), __("Print"));
			}
		}
	},
});
