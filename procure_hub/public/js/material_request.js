// ProcureHub on ERPNext's Material Request: put what is still to be ordered out to tender.
frappe.ui.form.on("Material Request", {
	refresh(frm) {
		if (frm.doc.docstatus !== 1 || frm.doc.material_request_type !== "Purchase") return;
		if (!frappe.user.has_role(["Procurement Officer", "Procurement Manager", "System Manager"])) return;
		if (frm.doc.procure_tender) {
			frm.add_custom_button(__("Tender"), () => frappe.set_route("Form", "Procure Tender", frm.doc.procure_tender), __("ProcureHub"));
			return;
		}
		if (["Stopped", "Ordered", "Cancelled"].includes(frm.doc.status)) return;
		frm.add_custom_button(__("Create a Tender"), () => {
			frappe.prompt(
				[
					{ fieldname: "category", fieldtype: "Link", options: "Procure Category", label: __("Category"), reqd: 1, get_query: () => ({ filters: { is_active: 1 } }) },
					{ fieldname: "title", fieldtype: "Data", label: __("Title") },
				],
				async (v) => {
					const name = await procure_hub.call("tender_from_requests", { material_requests: [frm.doc.name], category: v.category, title: v.title });
					frappe.set_route("Form", "Procure Tender", name);
				},
				__("Put out to tender"),
				__("Create")
			);
		}, __("ProcureHub"));
	},
});
