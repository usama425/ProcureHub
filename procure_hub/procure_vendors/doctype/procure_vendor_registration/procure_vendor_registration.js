// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Vendor Registration", {
	refresh(frm) {
		frm.set_df_property("documents", "cannot_add_rows", true);
		if (frm.is_new()) return;
		if (frm.doc.duplicate_warnings) {
			frm.dashboard.set_headline_alert(
				`<b>${__("Possible duplicates")}:</b> ${frappe.utils.escape_html(frm.doc.duplicate_warnings).replace(/\n/g, " · ")}`,
				"orange"
			);
		}
		const act = (action, label, ask, primary) => {
			const btn = frm.add_custom_button(label, () => {
				const run = async (message) => {
					await procure_hub.call("review_registration", { name: frm.doc.name, action, message }, { freeze: true });
					frm.reload_doc();
				};
				if (!ask) {
					return action === "approve"
						? frappe.confirm(__("Approve {0}? The ERPNext supplier, contact, portal login and bank account are created.", [frm.doc.company_name]), () => run())
						: run();
				}
				frappe.prompt([{ fieldname: "message", fieldtype: "Small Text", label: ask, reqd: 1 }], (v) => run(v.message), label, label);
			}, __("Review"));
			if (primary) btn.addClass("btn-primary");
		};
		const status = frm.doc.status;
		if (status === "Submitted") act("start", __("Take Up"));
		if (["Submitted", "Under Review"].includes(status)) {
			act("approve", __("Approve"), null, true);
			act("request_info", __("Ask for More Information"), __("What should the vendor send or correct?"));
		}
		if (["Submitted", "Under Review", "More Information Needed"].includes(status)) {
			act("reject", __("Reject"), __("Reason (sent to the vendor)"));
		}
		if (frm.doc.vendor) frm.add_custom_button(__("Vendor"), () => frappe.set_route("Form", "Procure Vendor", frm.doc.vendor));
	},
});
