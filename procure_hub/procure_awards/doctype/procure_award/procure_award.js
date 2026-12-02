// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Award", {
	refresh(frm) {
		frm.set_df_property("items", "cannot_add_rows", true);
		frm.set_df_property("approvals", "cannot_add_rows", true);
		frm.set_df_property("approvals", "cannot_delete_rows", true);
		if (frm.is_new()) return;
		const status = frm.doc.status;
		if (frm.doc.docstatus === 0 && ["Draft", "Rejected"].includes(status)) {
			frm.add_custom_button(__("Request Approval"), async () => {
				if (frm.is_dirty()) await frm.save();
				await procure_hub.call("request_award_approval", { award: frm.doc.name });
				frm.reload_doc();
			}).addClass("btn-primary");
		}
		if (status === "Pending Approval") {
			const decide = (decision) => {
				frappe.prompt(
					[{ fieldname: "remarks", fieldtype: "Small Text", label: __("Remarks"), reqd: decision === "Rejected" ? 1 : 0 }],
					async (v) => {
						await procure_hub.call("act_on_award", { award: frm.doc.name, decision, remarks: v.remarks });
						frm.reload_doc();
					},
					decision === "Approved" ? __("Approve the award") : __("Reject the award"),
					decision === "Approved" ? __("Approve") : __("Reject")
				);
			};
			frm.add_custom_button(__("Approve"), () => decide("Approved"), __("Approval"));
			frm.add_custom_button(__("Reject"), () => decide("Rejected"), __("Approval"));
		}
		if (status === "Approved" && frm.doc.docstatus === 0) {
			frm.dashboard.set_headline_alert(__("Approved: submit the award to notify the bidders and start the standstill period."), "green");
		}
		if (status === "Standstill") {
			frm.dashboard.set_headline_alert(__("Standstill until {0}: bidders can still complain. The orders are created after it.", [frappe.datetime.str_to_user(frm.doc.standstill_until)]), "orange");
			if (frappe.user.has_role(["Procurement Manager", "System Manager"])) {
				frm.add_custom_button(__("Confirm Now"), () =>
					frappe.confirm(__("End the standstill now and create the orders?"), async () => {
						await procure_hub.call("confirm_award", { award: frm.doc.name }, { freeze: true });
						frm.reload_doc();
					})
				);
			}
		}
		if (status === "On Hold") {
			frm.dashboard.set_headline_alert(frappe.utils.escape_html(frm.doc.hold_reason || __("On hold")), "red");
			frm.add_custom_button(__("Complaints"), () => frappe.set_route("List", "Procure Complaint", { award: frm.doc.name }));
		}
		if (status === "Confirmed") {
			frm.add_custom_button(__("Create Orders"), async () => {
				await procure_hub.call("confirm_award", { award: frm.doc.name }, { freeze: true });
				frm.reload_doc();
			}).addClass("btn-primary");
		}
		if (frm.doc.docstatus === 1) {
			frm.add_custom_button(__("Award Letters"), () => window.open(procure_hub.print_url(frm.doctype, frm.doc.name, "Procure Award Letter")), __("Print"));
		}
		frm.add_custom_button(__("Comparison"), () => frappe.set_route("procure-comparison", { tender: frm.doc.tender }), __("View"));
	},
});
