// ProcureHub on ERPNext's Purchase Order: the tender and award it came from.
frappe.ui.form.on("Purchase Order", {
	refresh(frm) {
		if (!frm.doc.procure_award) return;
		frm.add_custom_button(__("Tender"), () => frappe.set_route("Form", "Procure Tender", frm.doc.procure_tender), __("ProcureHub"));
		frm.add_custom_button(__("Award"), () => frappe.set_route("Form", "Procure Award", frm.doc.procure_award), __("ProcureHub"));
		if (frm.doc.docstatus === 1 && frm.doc.supplier) {
			frm.add_custom_button(__("Rate the Vendor"), () =>
				frappe.new_doc("Procure Vendor Feedback", { vendor: frm.doc.supplier, purchase_order: frm.doc.name }), __("ProcureHub"));
		}
	},
});
