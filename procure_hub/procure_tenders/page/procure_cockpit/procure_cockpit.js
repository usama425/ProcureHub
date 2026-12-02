// Procurement Cockpit: tenders by stage with their deadlines, openings and evaluations waiting for you,
// approvals, vendor registrations to review, expiring vendor documents and awards in standstill.
frappe.pages["procure-cockpit"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: __("Procurement Cockpit"), single_column: true });
	wrapper.cockpit = new procure_hub.Cockpit(page);
};

frappe.pages["procure-cockpit"].on_page_show = function (wrapper) {
	wrapper.cockpit && wrapper.cockpit.show();
};

frappe.pages["procure-cockpit"].on_page_hide = function (wrapper) {
	wrapper.cockpit && wrapper.cockpit.hide();
};

frappe.provide("procure_hub");

procure_hub.Cockpit = class Cockpit {
	constructor(page) {
		this.page = page;
		page.set_primary_action(__("Refresh"), () => this.load(), "refresh");
		page.add_inner_button(__("New Tender"), () => frappe.new_doc("Procure Tender"));
		page.add_inner_button(__("Bid Opening"), () => frappe.set_route("procure-bid-opening"));
		page.add_inner_button(__("Comparison"), () => frappe.set_route("procure-comparison"));
		this.$root = $(`<div class="ph-cockpit"></div>`).appendTo(page.main);
	}

	show() {
		this.load();
		this.stop_watch = procure_hub.watch(() => this.load());
		this.timer = setInterval(() => this.tick(), 60 * 1000);
	}

	hide() {
		this.stop_watch && this.stop_watch();
		clearInterval(this.timer);
	}

	async load() {
		this.d = await procure_hub.call("cockpit");
		this.loaded_at = Date.now();
		this.render();
	}

	tick() {
		this.$root.find("[data-deadline]").each((_, el) => {
			const left = cint(el.dataset.seconds) - Math.round((Date.now() - this.loaded_at) / 1000);
			el.textContent = procure_hub.countdown(left);
		});
	}

	kpi(label, value, route, color, money) {
		return `<a class="ph-kpi ${value && color ? color : ""}" href="${route}"><span class="ph-kpi__value">${money ? format_currency(value) : cint(value)}</span>
			<span class="ph-kpi__label">${label}</span></a>`;
	}

	render() {
		const d = this.d;
		const k = d.kpis;
		const now = frappe.datetime.now_datetime();
		this.$root.html(`
			<div class="ph-kpis">
				${this.kpi(__("Open for bids"), k.open, "/desk/procure-tender?status=Published", "blue")}
				${this.kpi(__("Closing in 3 days"), k.closing_soon, "/desk/procure-tender?status=Published", "orange")}
				${this.kpi(__("To open"), k.to_open, "/desk/procure-bid-opening", "purple")}
				${this.kpi(__("Being evaluated"), k.evaluating, "/desk/procure-tender?status=Under%20Evaluation", "purple")}
				${this.kpi(__("To award"), k.to_award, "/desk/procure-tender?status=Evaluated", "green")}
				${this.kpi(__("Approvals"), k.approvals, "/desk/procure-award?status=Pending%20Approval", "yellow")}
				${d.office ? this.kpi(__("Registrations"), k.registrations, "/desk/procure-vendor-registration?status=Submitted", "orange") : ""}
				${d.office ? this.kpi(__("Complaints"), k.complaints, "/desk/procure-complaint?status=Open", "red") : ""}
				${d.office ? this.kpi(__("Saved this year"), k.savings, "/desk/query-report/Procure Savings", "green", true) : ""}
			</div>
			<div class="ph-grid">
				<div class="ph-card ph-span2"><h5>${__("Tenders")}</h5>${this.tenders_html()}</div>
				${this.list_card(__("Openings for you"), d.openings, (o) => `<div class="ph-row"><div><b>${procure_hub.e(o.tender_title || o.tender)}</b>
					<div class="text-muted small">${__(o.envelope === "All" ? "All envelopes" : o.envelope + " envelope")} · ${frappe.datetime.str_to_user(o.scheduled_on)}</div></div>
					<a class="btn btn-xs btn-primary" href="/desk/procure-bid-opening?opening=${encodeURIComponent(o.name)}">${o.scheduled_on <= now ? __("Open") : __("View")}</a></div>`, __("No openings waiting."))}
				${this.list_card(__("Your evaluations"), d.my_evaluations, (e) => `<div class="ph-row"><div>${procure_hub.link("Procure Evaluation", e.name, e.tender_title || e.tender)}</div>
					<span class="text-muted small">${frappe.datetime.comment_when(e.creation, true)}</span></div>`, __("Nothing to evaluate."))}
				${this.list_card(__("Awards waiting for your approval"), d.approvals, (a) => `<div class="ph-row"><div>${procure_hub.link("Procure Award", a.name, a.tender_title || a.tender)}</div>
					<b>${procure_hub.money(a.total_amount, a.currency)}</b></div>`, __("No approvals waiting."))}
				${d.office ? this.list_card(__("Vendor registrations"), d.registrations, (r) => `<div class="ph-row"><div>${procure_hub.link("Procure Vendor Registration", r.name, r.company_name)}
					<div class="text-muted small">${procure_hub.e(r.country || "")}${r.duplicate_warnings ? ` · <span class="text-warning">${__("possible duplicate")}</span>` : ""}</div></div>
					${procure_hub.pill(r.status)}</div>`, __("None to review.")) : ""}
				${d.office ? this.list_card(__("Vendor documents"), d.expiring, (v) => `<div class="ph-row"><div>${procure_hub.link("Procure Vendor", v.name, v.vendor_name)}</div>
					<div>${procure_hub.pill(v.compliance_status)} <span class="text-muted small">${v.next_expiry ? frappe.datetime.str_to_user(v.next_expiry) : ""}</span></div></div>`, __("Every vendor is compliant.")) : ""}
				${d.office ? this.list_card(__("Awards in standstill"), d.standstill, (a) => `<div class="ph-row"><div>${procure_hub.link("Procure Award", a.name, a.tender_title)}
					<div class="text-muted small">${a.status === "On Hold" ? procure_hub.e(a.hold_reason || "") : __("until {0}", [frappe.datetime.str_to_user(a.standstill_until)])}</div></div>
					${procure_hub.pill(a.status)}</div>`, __("None.")) : ""}
			</div>`);
	}

	tenders_html() {
		const rows = this.d.tenders;
		if (!rows.length) return `<div class="ph-empty">${__("No live tenders.")}</div>`;
		const nowMs = Date.now();
		return `<table class="table table-condensed"><thead><tr><th>${__("Tender")}</th><th>${__("Stage")}</th><th>${__("Bids due")}</th><th class="text-right">${__("Bids")}</th><th></th></tr></thead><tbody>${rows
			.map((t) => {
				const seconds = Math.round((moment(t.submission_deadline).valueOf() - nowMs) / 1000);
				const next =
					t.status === "Closed" ? `<a href="/desk/procure-bid-opening">${__("open the bids")}</a>`
					: ["Under Evaluation", "Evaluated"].includes(t.status) ? `<a href="/desk/procure-comparison?tender=${encodeURIComponent(t.name)}">${__("compare")}</a>` : "";
				return `<tr><td>${procure_hub.link("Procure Tender", t.name, t.title)}<div class="text-muted small">${procure_hub.e(t.category)} · ${__(t.tender_type)}</div></td>
					<td>${procure_hub.pill(t.status)}${t.opening_stage === "Technical Opened" ? ` <span class="text-muted small">${__("technical")}</span>` : ""}</td>
					<td>${t.status === "Published" ? `<span data-deadline="1" data-seconds="${seconds}">${procure_hub.countdown(seconds)}</span>` : frappe.datetime.str_to_user(t.submission_deadline)}</td>
					<td class="text-right">${cint(t.bids_received)}</td><td>${next}</td></tr>`;
			})
			.join("")}</tbody></table>`;
	}

	list_card(title, rows, fn, empty) {
		return `<div class="ph-card"><h5>${title}</h5>${(rows || []).length ? rows.map(fn).join("") : `<div class="ph-empty">${empty}</div>`}</div>`;
	}
};
