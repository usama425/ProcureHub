// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Evaluation", {
	refresh(frm) {
		["scores", "conflicts"].forEach((t) => {
			frm.set_df_property(t, "cannot_add_rows", true);
			frm.set_df_property(t, "cannot_delete_rows", true);
		});
		if (frm.doc.docstatus === 0) {
			frm.dashboard.set_headline(
				__("Score each bid on each criterion out of its maximum, or Pass/Fail. Your scores stay private until you submit. A score of 0 needs a comment.")
			);
		}
	},
});

frappe.ui.form.on("Procure Conflict Declaration", {
	has_conflict(frm) {
		if ((frm.doc.conflicts || []).some((c) => c.has_conflict)) frm.set_value("no_conflict", 0);
	},
});
