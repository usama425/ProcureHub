// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Vendor Feedback", {
	setup(frm) {
		frm.set_query("purchase_order", () => ({ filters: { supplier: frm.doc.vendor, docstatus: 1 } }));
	},
});
