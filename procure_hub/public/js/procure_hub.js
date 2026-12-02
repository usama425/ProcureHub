// Shared desk helpers for ProcureHub.
frappe.provide("procure_hub");

procure_hub.COLORS = {
	Draft: "gray",
	Published: "blue",
	Closed: "orange",
	"Under Evaluation": "purple",
	Evaluated: "cyan",
	Awarded: "green",
	"No Award": "gray",
	Cancelled: "gray",
	Submitted: "blue",
	Opened: "purple",
	Qualified: "green",
	Disqualified: "red",
	"Partially Awarded": "green",
	"Not Awarded": "gray",
	Withdrawn: "gray",
	"Pending Verification": "gray",
	"Under Review": "orange",
	"More Information Needed": "yellow",
	Approved: "green",
	Rejected: "red",
	Active: "green",
	"Under Watch": "orange",
	Suspended: "red",
	Blacklisted: "red",
	Inactive: "gray",
	Compliant: "green",
	"Documents Expiring": "orange",
	"Documents Expired": "red",
	"Missing Documents": "red",
	Valid: "green",
	Expiring: "orange",
	Expired: "red",
	"Pending Review": "yellow",
	"Pending Approval": "yellow",
	Standstill: "orange",
	"On Hold": "red",
	Confirmed: "blue",
	Ordered: "green",
	Scheduled: "blue",
	Open: "orange",
	Answered: "green",
	"Upheld": "red",
	Dismissed: "gray",
	Pending: "yellow",
	A: "green",
	B: "blue",
	C: "orange",
	D: "red",
};

procure_hub.e = (value) => frappe.utils.escape_html(value == null ? "" : String(value));

procure_hub.pill = (text, color) => {
	const c = color || procure_hub.COLORS[text] || "gray";
	return `<span class="indicator-pill ${c}">${procure_hub.e(__(text || ""))}</span>`;
};

procure_hub.indicator = (status, field = "status") => [__(status), procure_hub.COLORS[status] || "gray", `${field},=,${status}`];

procure_hub.link = (doctype, name, label) =>
	`<a href="/desk/${frappe.router.slug(doctype)}/${encodeURIComponent(name)}">${procure_hub.e(label || name)}</a>`;

procure_hub.money = (value, currency) => format_currency(flt(value), currency);

procure_hub.call = (method, args, opts = {}) =>
	frappe
		.call(Object.assign({ method: method.includes(".") ? method : `procure_hub.api.${method}`, args: args || {} }, opts))
		.then((r) => r && r.message);

procure_hub.print_url = (doctype, name, format) =>
	`/printview?doctype=${encodeURIComponent(doctype)}&name=${encodeURIComponent(name)}&format=${encodeURIComponent(format)}&trigger_print=1`;

// "2 days 4 h" until a deadline
procure_hub.countdown = (seconds) => {
	seconds = cint(seconds);
	if (seconds <= 0) return __("closed");
	const d = Math.floor(seconds / 86400);
	const h = Math.floor((seconds % 86400) / 3600);
	const m = Math.floor((seconds % 3600) / 60);
	return d ? __("{0} d {1} h", [d, h]) : h ? __("{0} h {1} min", [h, m]) : __("{0} min", [m]);
};

// pages listen to "procure_update" (published by procure_hub.utils.notify.publish) and reload, at most every 2 s
procure_hub.watch = (handler, filter) => {
	let timer = null;
	const listener = (data) => {
		if (filter && !filter(data || {})) return;
		clearTimeout(timer);
		timer = setTimeout(handler, 2000);
	};
	frappe.realtime.on("procure_update", listener);
	return () => {
		clearTimeout(timer);
		frappe.realtime.off("procure_update", listener);
	};
};

// Instant pop-up (published by procure_hub.utils.notify.notify)
$(document).on("app_ready", function () {
	if (!frappe.realtime || procure_hub._listening) return;
	procure_hub._listening = true;
	frappe.realtime.on("procure_alert", (data) => {
		const link = data.doctype && data.name ? ` ${procure_hub.link(data.doctype, data.name, __("Open"))}` : "";
		frappe.show_alert({ message: procure_hub.e(data.subject) + link, indicator: "blue" }, 10);
	});
});
