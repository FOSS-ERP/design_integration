frappe.ui.form.on("Purchase Receipt", {
	refresh(frm) {
		render_subcontract_rm_rate_summary(frm);
	},

	is_subcontracted(frm) {
		render_subcontract_rm_rate_summary(frm);
	},

	custom_apply_subcontract_rm_rates(frm) {
		apply_subcontract_rm_rates(frm);
	},
});

frappe.ui.form.on("Purchase Receipt Item", {
	item_code(frm) {
		render_subcontract_rm_rate_summary(frm);
	},

	qty(frm) {
		render_subcontract_rm_rate_summary(frm);
	},

	custom_subcontract_raw_materials(frm) {
		render_subcontract_rm_rate_summary(frm);
	},

	items_remove(frm) {
		render_subcontract_rm_rate_summary(frm);
	},
});

function parse_pr_subcontract_rm_details(row) {
	if (!row.custom_subcontract_raw_materials) return [];

	try {
		return JSON.parse(row.custom_subcontract_raw_materials) || [];
	} catch (e) {
		return [];
	}
}

function get_pr_rm_totals(frm) {
	const totals = {};
	(frm.doc.items || []).forEach((row) => {
		parse_pr_subcontract_rm_details(row).forEach((rm) => {
			if (!rm.item_code) return;

			if (!totals[rm.item_code]) {
				totals[rm.item_code] = {
					item_code: rm.item_code,
					item_name: rm.item_name || rm.description || "",
					stock_uom: rm.stock_uom || "",
					qty: 0,
				};
			}

			totals[rm.item_code].qty += flt(rm.qty);
		});
	});

	return Object.values(totals).sort((a, b) => a.item_code.localeCompare(b.item_code));
}

function pr_rm_locked_message(frm) {
	return frm.doc.docstatus === 1
		? __("This Purchase Receipt has been submitted. Rates cannot be edited.")
		: __("This Purchase Receipt has been cancelled. Rates cannot be edited.");
}

function render_subcontract_rm_rate_summary(frm) {
	const editable = frm.doc.docstatus === 0;
	frm.toggle_display("custom_apply_subcontract_rm_rates", editable && !!frm.doc.is_subcontracted);
	const field = frm.fields_dict.custom_subcontract_rm_rate_summary;
	if (!field) return;

	if (!frm.doc.is_subcontracted) {
		field.$wrapper.empty();
		return;
	}

	const totals = get_pr_rm_totals(frm);
	if (!totals.length) {
		field.$wrapper.html(`<div class="text-muted">${editable ? __("Save the subcontracting Purchase Receipt to fetch raw materials from BOM.") : pr_rm_locked_message(frm)}</div>`);
		return;
	}

	const rows = totals.map((row) => `
		<tr>
			<td>${frappe.utils.escape_html(row.item_code)}</td>
			<td>${frappe.utils.escape_html(row.item_name)}</td>
			<td class="text-right">${format_number(row.qty)}</td>
			<td>${frappe.utils.escape_html(row.stock_uom)}</td>
			<td>
				<input class="form-control input-sm subcontract-rm-rate"
					data-item-code="${frappe.utils.escape_html(row.item_code)}"
					type="number"
					step="any"
					${editable ? "" : "disabled"}
					value="">
			</td>
		</tr>
	`).join("");

	field.$wrapper.html(`
		${editable ? "" : `<p class="text-muted">${pr_rm_locked_message(frm)}</p>`}
		<table class="table table-bordered table-condensed" style="margin-bottom: 8px">
			<thead>
				<tr>
					<th>${__("Raw Material")}</th>
					<th>${__("Raw Material Name")}</th>
					<th class="text-right">${__("Total Qty")}</th>
					<th>${__("UOM")}</th>
					<th>${__("Amount")}</th>
				</tr>
			</thead>
			<tbody>${rows}</tbody>
		</table>
	`);
}

async function apply_subcontract_rm_rates(frm) {
	if (frm.doc.docstatus !== 0) {
		frappe.msgprint(pr_rm_locked_message(frm));
		return;
	}

	if (!frm.doc.is_subcontracted) {
		frappe.msgprint(__("This action is only for subcontracting Purchase Receipts."));
		return;
	}

	const field = frm.fields_dict.custom_subcontract_rm_rate_summary;
	if (!field) return;

	const amounts = {};
	field.$wrapper.find(".subcontract-rm-rate").each(function () {
		const item_code = $(this).data("item-code");
		const amount = flt($(this).val());
		if (item_code && amount) {
			amounts[item_code] = amount;
		}
	});

	if (!Object.keys(amounts).length) {
		frappe.msgprint(__("Enter at least one raw material amount."));
		return;
	}

	const total_qty_by_item = {};
	(frm.doc.items || []).forEach((row) => {
		parse_pr_subcontract_rm_details(row).forEach((rm) => {
			if (!rm.item_code || !amounts[rm.item_code]) return;
			total_qty_by_item[rm.item_code] = flt(total_qty_by_item[rm.item_code]) + flt(rm.qty);
		});
	});

	let updated = 0;
	await pr_run_with_deferred_totals(frm, async () => {
	for (const row of frm.doc.items || []) {
		const materials = parse_pr_subcontract_rm_details(row);
		const row_qty_by_item = {};

		materials.forEach((rm) => {
			if (!rm.item_code || !amounts[rm.item_code]) return;
			row_qty_by_item[rm.item_code] = flt(row_qty_by_item[rm.item_code]) + flt(rm.qty);
		});

		let row_amount = 0;
		Object.entries(row_qty_by_item).forEach(([item_code, row_rm_qty]) => {
			const total_rm_qty = flt(total_qty_by_item[item_code]);
			if (!total_rm_qty) return;
			row_amount += flt(amounts[item_code]) * flt(row_rm_qty) / total_rm_qty;
		});

		if (row_amount > 0 && flt(row.qty) > 0) {
			const rate = row_amount / flt(row.qty);
			const amount = row_amount;
			await frappe.model.set_value(row.doctype, row.name, {
				rate,
				base_rate: rate,
				net_rate: rate,
				// Totals are calculated once at the end (see
				// pr_run_with_deferred_totals), so give ERPNext's per-row
				// item tax template lookup the same base net rate the
				// per-row totals calculation used to produce.
				base_net_rate: pr_expected_base_net_rate(frm, row, rate),
				stock_uom_rate: rate,
				amount,
				base_amount: amount,
				net_amount: amount,
				base_net_amount: amount,
			});
			updated += 1;
		}
	}
	});

	frm.refresh_field("items");
	frm.trigger("calculate_taxes_and_totals");
	frappe.show_alert({
		message: __("Applied raw material amounts to {0} Purchase Receipt row(s).", [updated]),
		indicator: "green",
	});
}

/*
 PERFORMANCE: setting "rate" on a row fires ERPNext's rate handler,
 which recalculates taxes and totals for the WHOLE document and
 refreshes the whole form. Doing that once per row made applying
 amounts on a receipt with many rows very slow (rows x rows work,
 looked like the form was looping). The per-row rate handler still
 runs exactly as before (margin/discount fields, stock UOM rate,
 item tax template); only the document-wide totals calculation is
 postponed and run once at the end.
*/
async function pr_run_with_deferred_totals(frm, fn) {
	const cscript = frm.cscript;
	if (!cscript || typeof cscript.calculate_taxes_and_totals !== "function") {
		return fn();
	}

	const had_own_property = Object.prototype.hasOwnProperty.call(cscript, "calculate_taxes_and_totals");
	const original = cscript.calculate_taxes_and_totals;
	let deferred = 0;

	cscript.calculate_taxes_and_totals = function () {
		deferred += 1;
		return Promise.resolve();
	};

	try {
		return await fn();
	} finally {
		if (had_own_property) {
			cscript.calculate_taxes_and_totals = original;
		} else {
			delete cscript.calculate_taxes_and_totals;
		}

		if (deferred) {
			await cscript.calculate_taxes_and_totals();
		}
	}
}

function pr_expected_base_net_rate(frm, row, rate) {
	const get_precision = (fieldname) =>
		typeof precision === "function" ? precision(fieldname, row) : 2;

	const rounded_rate = flt(rate, get_precision("rate"));
	return flt(rounded_rate * (flt(frm.doc.conversion_rate) || 1), get_precision("base_net_rate"));
}
