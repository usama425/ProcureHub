// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Bid Opening", {
	refresh(frm) {
		frm.set_df_property("register", "cannot_add_rows", true);
		frm.set_df_property("register", "cannot_delete_rows", true);
		if (frm.is_new()) return;
		frm.add_custom_button(frm.doc.status === "Scheduled" ? __("Go to the Opening") : __("Opening Page"), () =>
			frappe.set_route("procure-bid-opening", { opening: frm.doc.name })
		).addClass(frm.doc.status === "Scheduled" ? "btn-primary" : "btn-default");
		if (frm.doc.status === "Opened") {
			frm.add_custom_button(__("Minutes"), () => window.open(procure_hub.print_url(frm.doctype, frm.doc.name, "Procure Opening Minutes")), __("Print"));
		}
	},
});
