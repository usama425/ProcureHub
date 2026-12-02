// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Tender Addendum", {
	setup(frm) {
		frm.set_query("tender", () => ({ filters: { docstatus: 1, status: "Published" } }));
	},
	refresh(frm) {
		if (frm.doc.docstatus === 1) {
			frm.dashboard.set_headline(__("{0} bidder(s) have acknowledged this addendum.", [(frm.doc.acknowledgements || []).length]));
		}
	},
});
