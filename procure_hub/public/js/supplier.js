// ProcureHub on ERPNext's Supplier: its vendor record (documents, status, rating), or bring it into ProcureHub.
frappe.ui.form.on("Supplier", {
	refresh(frm) {
		if (frm.is_new()) return;
		if (!frappe.user.has_role(["Procurement Officer", "Procurement Manager", "System Manager"])) return;
		if (frm.doc.procure_status) {
			frm.add_custom_button(__("Vendor Record"), () => frappe.set_route("Form", "Procure Vendor", frm.doc.name), __("ProcureHub"));
			frm.dashboard.add_indicator(__("Vendor: {0}", [__(frm.doc.procure_status)]), procure_hub.COLORS[frm.doc.procure_status] || "gray");
			return;
		}
		frm.add_custom_button(__("Enable for Tenders"), () => {
			frappe.prompt(
				[
					{ fieldname: "email", fieldtype: "Data", options: "Email", label: __("Portal login email (optional)"), default: frm.doc.email_id },
					{ fieldname: "contact_name", fieldtype: "Data", label: __("Contact name") },
				],
				async (v) => {
					await procure_hub.call("enable_supplier", { supplier: frm.doc.name, email: v.email, contact_name: v.contact_name });
					frm.reload_doc();
				},
				__("Enable for tenders"),
				__("Enable")
			);
		}, __("ProcureHub"));
	},
});
