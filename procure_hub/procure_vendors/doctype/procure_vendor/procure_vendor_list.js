frappe.listview_settings["Procure Vendor"] = {
	add_fields: ["status", "compliance_status"],
	get_indicator(doc) {
		if (doc.status === "Active" && doc.compliance_status && doc.compliance_status !== "Compliant") {
			return [__(doc.compliance_status), procure_hub.COLORS[doc.compliance_status], `compliance_status,=,${doc.compliance_status}`];
		}
		return procure_hub.indicator(doc.status);
	},
};
