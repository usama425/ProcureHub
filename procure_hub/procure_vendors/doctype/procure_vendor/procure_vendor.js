// Copyright (c) 2026, Usama Abdullah and contributors
// For license information, please see license.txt

frappe.ui.form.on("Procure Vendor", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (frm.doc.rating_grade) {
			frm.dashboard.add_indicator(__("Grade {0} ({1}%)", [frm.doc.rating_grade, flt(frm.doc.rating_score, 1)]), procure_hub.COLORS[frm.doc.rating_grade] || "gray");
		}
		frm.dashboard.add_indicator(__(frm.doc.compliance_status || "Compliant"), procure_hub.COLORS[frm.doc.compliance_status] || "green");
		frm.add_custom_button(__("Change Status"), () => {
			frappe.prompt(
				[
					{ fieldname: "status", fieldtype: "Select", label: __("Status"), options: "Active\nUnder Watch\nSuspended\nBlacklisted\nInactive", default: frm.doc.status, reqd: 1 },
					{ fieldname: "reason", fieldtype: "Small Text", label: __("Reason") },
					{ fieldname: "until", fieldtype: "Date", label: __("Suspended until"), depends_on: "eval:doc.status=='Suspended'" },
				],
				async (v) => {
					await procure_hub.call("set_vendor_status", { vendor: frm.doc.name, status: v.status, reason: v.reason, until: v.until });
					frm.reload_doc();
				},
				__("Vendor status"),
				__("Save")
			);
		}, __("Actions"));
		frm.add_custom_button(__("Invite a Portal User"), () => {
			frappe.prompt(
				[
					{ fieldname: "email", fieldtype: "Data", options: "Email", label: __("Email"), reqd: 1 },
					{ fieldname: "contact_name", fieldtype: "Data", label: __("Name") },
				],
				async (v) => {
					await procure_hub.call("invite_portal_user", { vendor: frm.doc.name, email: v.email, contact_name: v.contact_name });
					frappe.show_alert({ message: __("Invitation sent"), indicator: "green" });
				},
				__("Portal user"),
				__("Invite")
			);
		}, __("Actions"));
		frm.add_custom_button(__("Refresh Rating and Documents"), async () => {
			await procure_hub.call("refresh_vendor", { vendor: frm.doc.name }, { freeze: true });
			frm.reload_doc();
		}, __("Actions"));
		frm.add_custom_button(__("Supplier"), () => frappe.set_route("Form", "Supplier", frm.doc.supplier), __("View"));
		frm.add_custom_button(__("Bids"), () => frappe.set_route("List", "Procure Bid", { supplier: frm.doc.supplier }), __("View"));
		frm.add_custom_button(__("Ratings"), () => frappe.set_route("List", "Procure Vendor Rating", { vendor: frm.doc.name }), __("View"));
		frm.add_custom_button(__("Give Feedback"), () => frappe.new_doc("Procure Vendor Feedback", { vendor: frm.doc.name }), __("Actions"));
		frm.add_custom_button(__("Certificate"), () => window.open(procure_hub.print_url(frm.doctype, frm.doc.name, "Procure Vendor Certificate")), __("Print"));
	},
});
