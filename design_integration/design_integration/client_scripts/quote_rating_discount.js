const MARGIN_BY_TYPE = {
    BO: 10,
    DG: 10,
    EX: 10,
    REF: 13,
    FAB: 15,
    GL: 15,
    FS: 10
};

const TYPES_WITHOUT_PRICING = [
    'ID',
    'CNCL',
    'NA'
];


/* =========================================================
   PERFORMANCE: BULK MODE
   When a bulk action (save/validate, Apply Discount, Clear
   All, bulk Type/Make/Area update) recalculates rows itself,
   the per-field row handlers below must not ALSO recalculate
   and re-render the whole items grid for every single row.
   That cascade (row x field x full grid refresh) is what made
   big quotations hang. Results are unchanged: the bulk action
   still recalculates every row and refreshes once at the end.
========================================================= */

function qr_is_bulk(frm) {
    return (frm.__qr_bulk_depth || 0) > 0;
}

async function qr_run_bulk(frm, fn) {
    frm.__qr_bulk_depth = (frm.__qr_bulk_depth || 0) + 1;

    try {
        return await fn();
    } finally {
        frm.__qr_bulk_depth -= 1;
    }
}


/* =========================================================
   QUOTATION EVENTS
========================================================= */

frappe.ui.form.on('Quotation', {
    refresh(frm) {
        setup_base_price_expression_capture(frm);
        calculate_total_discount(frm);
        enforce_no_pricing_rows(frm);

        add_discount_by_type_button(frm);
        add_view_discounts_button(frm);
    },

    async validate(frm) {
        /*
         * First calculate every row (bulk mode: no per-row
         * handler cascade / grid re-render).
         */
        await qr_run_bulk(frm, async () => {
            for (const row of frm.doc.items || []) {
                const item_type =
                    normalize_type(row.custom_type);

                if (
                    TYPES_WITHOUT_PRICING.includes(
                        item_type
                    )
                ) {
                    await clear_pricing_fields(
                        frm,
                        row.doctype,
                        row.name,
                        false
                    );
                } else {
                    await calculate_rate(
                        frm,
                        row.doctype,
                        row.name,
                        false,
                        true
                    );
                }
            }
        });

        /*
         * Allow ERPNext to calculate totals and taxes once.
         */
        await calculate_erpnext_totals(frm);

        /*
         * ERPNext may reset rate/amount for some Service items.
         * Restore our calculated values after its calculation.
         */
        force_standard_rate_values(frm);

        calculate_total_discount(frm);

        frm.refresh_field('items');
        frm.refresh_field('taxes');
    },

    before_save(frm) {
        /*
         * Final protection immediately before the document
         * is sent to the server.
         */
        force_standard_rate_values(frm);
        calculate_total_discount(frm);

        frm.refresh_field('items');
    },

    items_on_form_rendered(frm) {
        setup_base_price_expression_capture(frm);
    }
});


/* =========================================================
   QUOTATION ITEM EVENTS
========================================================= */

frappe.ui.form.on('Quotation Item', {
    async custom_type(frm, cdt, cdn) {
        const row = locals[cdt][cdn];

        if (!row) {
            return;
        }

        const item_type =
            normalize_type(row.custom_type);

        /*
         * ID, CNCL and NA must have no pricing.
         */
        if (
            TYPES_WITHOUT_PRICING.includes(
                item_type
            )
        ) {
            await clear_pricing_fields(
                frm,
                cdt,
                cdn
            );

            calculate_total_discount(frm);
            return;
        }

        /*
         * Apply default margin according to Type.
         */
        const margin =
            MARGIN_BY_TYPE[item_type];

        if (margin !== undefined) {
            /*
             * Bulk mode so the margin handler does not run a
             * second full calculation; we calculate once below.
             */
            await qr_run_bulk(frm, () =>
                frappe.model.set_value(
                    cdt,
                    cdn,
                    'custom_margin_percent',
                    margin
                )
            );
        }

        await calculate_rate(
            frm,
            cdt,
            cdn
        );
    },

    async custom_base_price(frm, cdt, cdn) {
        if (qr_is_bulk(frm)) return;

        save_base_price_expression(
            frm,
            cdt,
            cdn
        );

        await calculate_rate(
            frm,
            cdt,
            cdn
        );
    },

    async custom_margin_percent(frm, cdt, cdn) {
        if (qr_is_bulk(frm)) return;

        await calculate_rate(
            frm,
            cdt,
            cdn
        );
    },

    async custom_packing_percent(frm, cdt, cdn) {
        if (qr_is_bulk(frm)) return;

        await calculate_rate(
            frm,
            cdt,
            cdn
        );
    },

    async custom_misc_amount(frm, cdt, cdn) {
        if (qr_is_bulk(frm)) return;

        await calculate_rate(
            frm,
            cdt,
            cdn
        );
    },

    async custom_discount_percent(frm, cdt, cdn) {
        if (qr_is_bulk(frm)) return;

        await calculate_rate(
            frm,
            cdt,
            cdn
        );
    },

    async qty(frm, cdt, cdn) {
        if (qr_is_bulk(frm)) return;

        await calculate_rate(
            frm,
            cdt,
            cdn
        );
    },

    custom_discountamount(frm) {
        if (qr_is_bulk(frm)) return;
        calculate_total_discount(frm);
    },

    igst_amount: calculate_gst,
    cgst_amount: calculate_gst,
    sgst_amount: calculate_gst,

    items_add(frm) {
        calculate_total_discount(frm);
    },

    items_remove(frm) {
        calculate_total_discount(frm);
    }
});


/* =========================================================
   DISCOUNT DIALOG
   - Type-wise discount only. Overall (document-level) discounts
     are applied directly on the standard ERPNext
     "Additional Discount" fields on the form itself, and are
     picked up automatically by calculate_total_discount().
   - Item Type is required.
   - Discount Type: Percentage / Amount
========================================================= */

function add_discount_by_type_button(frm) {
    frm.add_custom_button(
        __('Apply Discount'),
        () => {
            const types = [
                ...new Set(
                    (frm.doc.items || [])
                        .map(row => normalize_type(row.custom_type))
                        .filter(type =>
                            type &&
                            !TYPES_WITHOUT_PRICING.includes(type)
                        )
                )
            ];

            if (!types.length) {
                frappe.msgprint(
                    __('No item types are available for discount.')
                );
                return;
            }

            const dialog = new frappe.ui.Dialog({
                title: __('Apply Discount'),

                fields: [
                    {
                        fieldname: 'type',
                        label: __('Item Type'),
                        fieldtype: 'Select',
                        options: types.join('\n'),
                        reqd: 1
                    },
                    {
                        fieldname: 'discount_mode',
                        label: __('Discount Type'),
                        fieldtype: 'Select',
                        options: ['Percentage', 'Amount'].join('\n'),
                        default: 'Percentage',
                        reqd: 1,
                        onchange() {
                            dialog.refresh();
                        }
                    },
                    {
                        fieldname: 'discount_percent',
                        label: __('Discount %'),
                        fieldtype: 'Percent',
                        precision: 2,
                        depends_on:
                            'eval:doc.discount_mode == "Percentage"',
                        mandatory_depends_on:
                            'eval:doc.discount_mode == "Percentage"'
                    },
                    {
                        fieldname: 'discount_amount',
                        label: __('Discount Amount'),
                        fieldtype: 'Currency',
                        depends_on:
                            'eval:doc.discount_mode == "Amount"',
                        mandatory_depends_on:
                            'eval:doc.discount_mode == "Amount"',
                        description: __(
                            'Amount per unit, applied to all items of the selected Type.'
                        )
                    }
                ],

                primary_action_label: __('Apply'),

                async primary_action(values) {
                    const is_amount_mode =
                        values.discount_mode === 'Amount';

                    const selected_type = normalize_type(
                        values.type
                    );

                    const matching_rows = (frm.doc.items || [])
                        .filter(row => {
                            const item_type = normalize_type(
                                row.custom_type
                            );

                            return (
                                item_type === selected_type &&
                                !TYPES_WITHOUT_PRICING.includes(
                                    item_type
                                )
                            );
                        });

                    if (!matching_rows.length) {
                        frappe.msgprint(
                            __('No matching items found.')
                        );
                        return;
                    }

                    if (is_amount_mode) {
                        const discount_amount = flt(
                            values.discount_amount
                        );

                        if (discount_amount < 0) {
                            frappe.msgprint(
                                __(
                                    'Discount Amount cannot be negative.'
                                )
                            );
                            return;
                        }
                    } else {
                        const discount_percent = flt(
                            values.discount_percent
                        );

                        if (
                            discount_percent < 0 ||
                            discount_percent >= 100
                        ) {
                            frappe.msgprint(
                                __(
                                    'Discount % must be between 0 and 99.99.'
                                )
                            );
                            return;
                        }
                    }

                    await qr_run_bulk(frm, async () => {
                    for (const row of matching_rows) {
                        if (is_amount_mode) {
                            /*
                             * Applies the entered amount exactly
                             * to custom_discountamount for this
                             * row (per unit), instead of routing
                             * it through custom_discount_percent.
                             */
                            await apply_amount_discount_to_row(
                                frm,
                                row.doctype,
                                row.name,
                                flt(values.discount_amount)
                            );
                        } else {
                            await frappe.model.set_value(
                                row.doctype,
                                row.name,
                                'custom_discount_percent',
                                flt(values.discount_percent)
                            );

                            await calculate_rate(
                                frm,
                                row.doctype,
                                row.name,
                                false
                            );
                        }
                    }
                    });

                    await calculate_erpnext_totals(frm);

                    force_standard_rate_values(frm);

                    calculate_total_discount(frm);

                    frm.refresh_field('items');
                    frm.refresh_field('taxes');
                    frm.dirty();

                    dialog.hide();

                    frappe.show_alert({
                        message: __(
                            'Discount applied to {0} items',
                            [selected_type]
                        ),
                        indicator: 'green'
                    });
                }
            });

            dialog.show();
        },
        __('Discount')
    );
}


/* =========================================================
   APPLY AN EXACT PER-UNIT AMOUNT DISCOUNT TO A ROW
   Writes straight to custom_discountamount (no percent
   round-trip), and keeps rate/amount fields consistent.
========================================================= */

async function apply_amount_discount_to_row(
    frm,
    cdt,
    cdn,
    discount_per_unit
) {
    /*
     * Refresh the base (pre-discount) rate and its supporting
     * fields (margin, packing, misc) — these do not depend on
     * the discount, so this is safe regardless of what discount
     * is currently on the row.
     */
    await calculate_rate(frm, cdt, cdn, false);

    const row = locals[cdt][cdn];

    if (!row) {
        return;
    }

    const base_rate = flt(row.custom_rate_before_discount);
    const qty = flt(row.qty);

    if (!base_rate || !qty) {
        return;
    }

    const clamped_discount_per_unit = Math.min(
        Math.max(discount_per_unit, 0),
        base_rate
    );

    const final_rate = flt(
        base_rate - clamped_discount_per_unit,
        2
    );

    const final_amount = flt(final_rate * qty, 2);

    const total_discount = flt(
        clamped_discount_per_unit * qty,
        2
    );

    const equivalent_percent = base_rate
        ? flt((clamped_discount_per_unit / base_rate) * 100, 2)
        : 0;

    const percent_changed =
        row.custom_discount_percent !== equivalent_percent;

    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_discount_percent',
        equivalent_percent
    );

    /*
     * Previously the custom_discount_percent row handler
     * recalculated here (with a full grid refresh). In bulk
     * mode that handler is skipped, so do the same
     * calculation directly, without the refresh.
     */
    if (percent_changed && qr_is_bulk(frm)) {
        await calculate_rate(frm, cdt, cdn, false);
    }

    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_discountamount',
        total_discount
    );

    set_standard_row_values(
        frm,
        row,
        base_rate,
        final_rate,
        final_amount,
        equivalent_percent
    );
}


/* =========================================================
   VIEW / CLEAR APPLIED DISCOUNTS
========================================================= */

function add_view_discounts_button(frm) {
    frm.add_custom_button(
        __('View Discounts'),
        () => {
            open_discounts_dialog(frm);
        },
        __('Discount')
    );
}

function open_discounts_dialog(frm) {
    const dialog = new frappe.ui.Dialog({
        title: __('Discounts Applied'),
        size: 'large',
        fields: [
            {
                fieldname: 'discounts_html',
                fieldtype: 'HTML'
            }
        ],
        primary_action_label: __('Clear All Discounts'),
        async primary_action() {
            await clear_all_discounts(frm, dialog);
        }
    });

    dialog.show();
    render_discounts_table(frm, dialog);
}

function render_discounts_table(frm, dialog) {
    const wrapper = dialog.fields_dict.discounts_html.$wrapper;
    wrapper.empty();

    const row_discounts = (frm.doc.items || []).filter(row => {
        return (
            flt(row.custom_discount_percent) > 0 ||
            flt(row.custom_discountamount) > 0
        );
    });

    const has_overall_discount =
        flt(frm.doc.additional_discount_percentage) > 0 ||
        flt(frm.doc.discount_amount) > 0;

    if (!row_discounts.length && !has_overall_discount) {
        wrapper.html(
            `<div class="text-muted" style="padding: 15px 0;">${__(
                'No discounts are currently applied.'
            )}</div>`
        );
        return;
    }

    let rows_html = '';

    if (has_overall_discount) {
        const overall_percent = flt(
            frm.doc.additional_discount_percentage
        );

        const overall_amount = flt(
            frm.doc.discount_amount
        );

        rows_html += `
            <tr>
                <td>${__('Overall (Grand Total)')}</td>
                <td>—</td>
                <td>${
                    overall_percent
                        ? overall_percent.toFixed(2) + '%'
                        : '—'
                }</td>
                <td>${
                    overall_amount
                        ? format_currency(
                              overall_amount,
                              frm.doc.currency
                          )
                        : '—'
                }</td>
                <td>
                    <button
                        class="btn btn-xs btn-danger clear-discount-btn"
                        data-scope="overall"
                    >
                        ${__('Clear')}
                    </button>
                </td>
            </tr>
        `;
    }

    row_discounts.forEach(row => {
        const row_percent = flt(
            row.custom_discount_percent
        );

        const row_amount = flt(
            row.custom_discountamount
        );

        rows_html += `
            <tr>
                <td>${__('Row')} ${row.idx}</td>
                <td>${frappe.utils.escape_html(
                    row.custom_type || ''
                )}</td>
                <td>${
                    row_percent
                        ? row_percent.toFixed(2) + '%'
                        : '—'
                }</td>
                <td>${
                    row_amount
                        ? format_currency(
                              row_amount,
                              frm.doc.currency
                          )
                        : '—'
                }</td>
                <td>
                    <button
                        class="btn btn-xs btn-danger clear-discount-btn"
                        data-scope="row"
                        data-cdt="${row.doctype}"
                        data-cdn="${row.name}"
                    >
                        ${__('Clear')}
                    </button>
                </td>
            </tr>
        `;
    });

    const table_html = `
        <table class="table table-bordered" style="margin-top: 10px;">
            <thead>
                <tr>
                    <th>${__('Item / Scope')}</th>
                    <th>${__('Type')}</th>
                    <th>${__('Discount %')}</th>
                    <th>${__('Discount Amount')}</th>
                    <th>${__('Action')}</th>
                </tr>
            </thead>
            <tbody>
                ${rows_html}
            </tbody>
        </table>
    `;

    wrapper.html(table_html);

    wrapper.find('.clear-discount-btn').on('click', async function () {
        const $btn = $(this);
        const scope = $btn.data('scope');

        $btn.prop('disabled', true);

        if (scope === 'overall') {
            await clear_overall_discount(frm);
        } else {
            const cdt = $btn.data('cdt');
            const cdn = $btn.data('cdn');

            await clear_row_discount(frm, cdt, cdn);
        }

        render_discounts_table(frm, dialog);
    });
}

async function clear_row_discount(frm, cdt, cdn) {
    await qr_run_bulk(frm, async () => {
        await frappe.model.set_value(
            cdt,
            cdn,
            'custom_discount_percent',
            0
        );

        await calculate_rate(frm, cdt, cdn, false);
    });

    await calculate_erpnext_totals(frm);

    force_standard_rate_values(frm);

    calculate_total_discount(frm);

    frm.refresh_field('items');
    frm.refresh_field('taxes');
    frm.dirty();
}

async function clear_overall_discount(frm) {
    await frm.set_value(
        'additional_discount_percentage',
        0
    );

    await frm.set_value('discount_amount', 0);

    await calculate_erpnext_totals(frm);

    force_standard_rate_values(frm);

    calculate_total_discount(frm);

    frm.refresh_field('items');
    frm.refresh_field('taxes');
    frm.dirty();
}

async function clear_all_discounts(frm, dialog) {
    await qr_run_bulk(frm, async () => {
    for (const row of frm.doc.items || []) {
        if (
            flt(row.custom_discount_percent) > 0 ||
            flt(row.custom_discountamount) > 0
        ) {
            await frappe.model.set_value(
                row.doctype,
                row.name,
                'custom_discount_percent',
                0
            );

            await calculate_rate(
                frm,
                row.doctype,
                row.name,
                false
            );
        }
    }
    });

    await frm.set_value(
        'additional_discount_percentage',
        0
    );

    await frm.set_value('discount_amount', 0);

    await calculate_erpnext_totals(frm);

    force_standard_rate_values(frm);

    calculate_total_discount(frm);

    frm.refresh_field('items');
    frm.refresh_field('taxes');
    frm.dirty();

    frappe.show_alert({
        message: __('All discounts cleared'),
        indicator: 'green'
    });

    if (dialog) {
        render_discounts_table(frm, dialog);
    }
}


/* =========================================================
   TYPE NORMALIZATION
========================================================= */

function normalize_type(value) {
    return String(value || '')
        .trim()
        .toUpperCase();
}


/* =========================================================
   CLEAR PRICING FOR ID / CNCL / NA
========================================================= */

const QR_PRICING_FIELDS = [
    'custom_base_price',
    'custom_base_price_calculation',
    'custom_base_price_breakup',

    'custom_qty_x_bp',

    'custom_margin_percent',
    'custom_margin_amount',

    'custom_packing_percent',
    'custom_packing_amount',

    'custom_misc_amount',
    'custom_total_misc_amount',

    'custom_discount_percent',
    'custom_discountamount',

    'custom_gst_amount',

    'custom_rate_before_discount',
    'custom_total_before_discount',

    'price_list_rate',
    'base_price_list_rate',

    'margin_rate_or_amount',
    'rate_with_margin',
    'base_rate_with_margin',

    'discount_percentage',
    'discount_amount',

    'rate',
    'net_rate',
    'amount',
    'net_amount',

    'base_rate',
    'base_net_rate',
    'base_amount',
    'base_net_amount',

    'taxable_value',
    'stock_uom_rate'
];

function qr_row_needs_clear(row) {
    return QR_PRICING_FIELDS.some(fieldname =>
        row[fieldname] !== undefined &&
        row[fieldname] !== 0
    );
}


async function clear_pricing_fields(
    frm,
    cdt,
    cdn,
    refresh = true
) {
    const row = locals[cdt][cdn];

    if (!row) {
        return;
    }

    if (
        frm.__base_price_expression_cache?.[cdn]
    ) {
        delete frm
            .__base_price_expression_cache[cdn];
    }

    const fields_to_clear = QR_PRICING_FIELDS;

    /*
     * Bulk mode: setting these to 0 used to fire the margin /
     * packing / base price / discount handlers, which called
     * calculate_rate -> clear_pricing_fields again (recursive
     * loop with a full grid refresh each time).
     */
    await qr_run_bulk(frm, async () => {
        for (
            const fieldname of fields_to_clear
        ) {
            if (
                row[fieldname] !== undefined
            ) {
                await frappe.model.set_value(
                    cdt,
                    cdn,
                    fieldname,
                    0
                );
            }
        }
    });

    if (!qr_is_bulk(frm)) {
        calculate_total_discount(frm);
    }

    if (refresh) {
        frm.refresh_field('items');
        frm.dirty();
    }
}


async function enforce_no_pricing_rows(frm) {
    /*
     * Submitted / cancelled quotations cannot be changed, so
     * there is nothing to enforce (and touching them only
     * marked the form as "Not Saved").
     */
    if (frm.doc.docstatus !== 0) {
        return;
    }

    let changed = false;

    await qr_run_bulk(frm, async () => {
        for (const row of frm.doc.items || []) {
            const item_type =
                normalize_type(
                    row.custom_type
                );

            if (
                TYPES_WITHOUT_PRICING.includes(
                    item_type
                ) &&
                qr_row_needs_clear(row)
            ) {
                changed = true;

                await clear_pricing_fields(
                    frm,
                    row.doctype,
                    row.name,
                    false
                );
            }
        }
    });

    /*
     * Only re-render the grid when something actually changed
     * (this runs on every form refresh).
     */
    if (changed) {
        calculate_total_discount(frm);
        frm.refresh_field('items');
    }
}


/* =========================================================
   BASE PRICE EXPRESSION CAPTURE
========================================================= */

function setup_base_price_expression_capture(
    frm
) {
    const grid =
        frm.fields_dict.items?.grid;

    if (!grid?.wrapper?.[0]) {
        return;
    }

    frm.__base_price_expression_cache =
        frm.__base_price_expression_cache ||
        {};

    const wrapper =
        grid.wrapper[0];

    if (
        wrapper
            .__base_price_capture_attached
    ) {
        return;
    }

    wrapper
        .__base_price_capture_attached = true;

    wrapper.addEventListener(
        'input',
        function (event) {
            const input =
                event.target;

            if (
                !(
                    input instanceof
                    HTMLInputElement
                )
            ) {
                return;
            }

            const field_wrapper =
                input.closest(
                    '[data-fieldname="custom_base_price"]'
                );

            if (!field_wrapper) {
                return;
            }

            const typed_value =
                String(
                    input.value || ''
                ).trim();

            /*
             * Save expressions such as:
             * 1000 + 500
             * 2500 * 2
             * (1000 + 500) / 2
             */
            if (
                !/[+\-*/()]/.test(
                    typed_value
                )
            ) {
                return;
            }

            const row_name =
                get_base_price_row_name(
                    input
                );

            if (!row_name) {
                return;
            }

            frm
                .__base_price_expression_cache[
                    row_name
                ] = typed_value;
        },
        true
    );
}


function save_base_price_expression(
    frm,
    cdt,
    cdn
) {
    const row =
        locals[cdt][cdn];

    if (!row) {
        return;
    }

    const item_type =
        normalize_type(
            row.custom_type
        );

    if (
        TYPES_WITHOUT_PRICING.includes(
            item_type
        )
    ) {
        if (
            frm
                .__base_price_expression_cache?.[
                    cdn
                ]
        ) {
            delete frm
                .__base_price_expression_cache[
                    cdn
                ];
        }

        return;
    }

    const expression =
        frm
            .__base_price_expression_cache?.[
                cdn
            ];

    if (!expression) {
        return;
    }

    frappe.model.set_value(
        cdt,
        cdn,
        'custom_base_price_calculation',
        expression
    );

    delete frm
        .__base_price_expression_cache[
            cdn
        ];
}


function get_base_price_row_name(input) {
    /*
     * Merged from the old "Base price breakup field" client
     * script (now disabled - it defined this same function and
     * a second custom_base_price handler, so every base price
     * change was processed twice). Also handles the expanded
     * row editor.
     */
    const grid_row =
        input.closest('.grid-row');

    if (grid_row) {
        const row_name =
            grid_row.getAttribute(
                'data-name'
            ) ||
            grid_row.dataset.name;

        if (row_name) {
            return row_name;
        }
    }

    const expanded_row =
        input
            .closest('.grid-form')
            ?.closest('.grid-row');

    if (expanded_row) {
        return (
            expanded_row.getAttribute(
                'data-name'
            ) ||
            expanded_row.dataset.name ||
            null
        );
    }

    return null;
}


/* =========================================================
   CALCULATE RATE
========================================================= */

async function calculate_rate(
    frm,
    cdt,
    cdn,
    refresh = true,
    preserve_discount_amount = false
) {
    const row =
        locals[cdt][cdn];

    if (!row) {
        return;
    }

    const item_type =
        normalize_type(
            row.custom_type
        );

    if (
        TYPES_WITHOUT_PRICING.includes(
            item_type
        )
    ) {
        await clear_pricing_fields(
            frm,
            cdt,
            cdn,
            refresh
        );

        return;
    }

    const base_price =
        flt(row.custom_base_price);

    const qty =
        flt(row.qty);

    if (!base_price || !qty) {
        return;
    }

    const margin_percent =
        flt(
            row.custom_margin_percent
        );

    const margin_factor =
        1 -
        margin_percent / 100;

    if (margin_factor <= 0) {
        frappe.msgprint(
            __(
                'Margin % must be less than 100.'
            )
        );

        return;
    }

    const packing_percent =
        flt(
            row.custom_packing_percent
        );

    const misc_per_unit =
        flt(
            row.custom_misc_amount
        );

    const misc_total =
        misc_per_unit * qty;

    const qty_x_bp =
        base_price * qty;

    const raw_packing =
        qty_x_bp *
        packing_percent /
        100;

    const packing_amount =
        Math.ceil(
            raw_packing / 100
        ) * 100;

    const grossed_up =
        base_price /
        margin_factor;

    const per_unit_extras =
        (
            packing_amount +
            misc_total
        ) / qty;

    /*
     * Rate before discount.
     */
    const base_rate =
        Math.ceil(
            (
                grossed_up +
                per_unit_extras
            ) * 100
        ) / 100;

    const total_before_discount =
        base_rate * qty;

    let final_rate;
    let total_discount;
    let discount_percent;

    if (preserve_discount_amount) {
        /*
         * Re-validating a row that already has a discount
         * applied (e.g. on save). Reuse the exact stored
         * custom_discountamount instead of re-deriving it from
         * custom_discount_percent — the percent field is lower
         * precision, so re-deriving from it on every save would
         * slowly drift an exact "Amount mode" discount away
         * from what was actually entered.
         */
        const stored_total_discount =
            flt(row.custom_discountamount);

        const discount_per_unit =
            qty ? stored_total_discount / qty : 0;

        const clamped_discount_per_unit =
            Math.min(
                Math.max(discount_per_unit, 0),
                base_rate
            );

        final_rate = flt(
            base_rate - clamped_discount_per_unit,
            2
        );

        total_discount = flt(
            clamped_discount_per_unit * qty,
            2
        );

        discount_percent = base_rate
            ? flt(
                  (clamped_discount_per_unit / base_rate) *
                      100,
                  2
              )
            : 0;
    } else {
        discount_percent =
            flt(
                row.custom_discount_percent
            );

        if (
            discount_percent < 0 ||
            discount_percent >= 100
        ) {
            frappe.msgprint(
                __(
                    'Discount % must be between 0 and 99.99.'
                )
            );

            return;
        }

        /*
         * Final rate after discount.
         */
        final_rate =
            Math.ceil(
                base_rate *
                (
                    1 -
                    discount_percent / 100
                ) *
                100
            ) / 100;

        const discount_per_unit =
            base_rate -
            final_rate;

        total_discount =
            discount_per_unit *
            qty;
    }

    const final_amount =
        final_rate * qty;

    const margin_amount =
        final_amount -
        misc_total -
        packing_amount -
        qty_x_bp;

    /*
     * Custom fields
     */
    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_rate_before_discount',
        base_rate
    );

    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_total_before_discount',
        total_before_discount
    );

    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_qty_x_bp',
        qty_x_bp
    );

    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_packing_amount',
        packing_amount
    );

    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_margin_amount',
        margin_amount
    );

    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_total_misc_amount',
        misc_total
    );

    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_discountamount',
        total_discount
    );

    /*
     * Standard ERPNext fields.
     */
    set_standard_row_values(
        frm,
        row,
        base_rate,
        final_rate,
        final_amount,
        discount_percent
    );
    
    /*
     * Bulk actions total the discount once at the end.
     */
    if (!qr_is_bulk(frm)) {
        calculate_total_discount(frm);
    }

    if (refresh) {
        frm.refresh_field('items');
        frm.dirty();
    }
}


/* =========================================================
   STANDARD ERPNext RATE VALUES
========================================================= */

function set_standard_row_values(
    frm,
    row,
    base_rate,
    final_rate,
    final_amount,
    discount_percent
) {
    const conversion_rate =
        flt(
            frm.doc.conversion_rate
        ) || 1;

    const conversion_factor =
        flt(
            row.conversion_factor
        ) || 1;

    const discount_per_unit =
        base_rate -
        final_rate;

    row.price_list_rate =
        base_rate;

    row.base_price_list_rate =
        base_rate *
        conversion_rate;

    row.discount_percentage =
        discount_percent;

    row.discount_amount =
        discount_per_unit;

    row.rate =
        final_rate;

    row.net_rate =
        final_rate;

    row.amount =
        final_amount;

    row.net_amount =
        final_amount;

    row.base_rate =
        final_rate *
        conversion_rate;

    row.base_net_rate =
        final_rate *
        conversion_rate;

    row.base_amount =
        final_amount *
        conversion_rate;

    row.base_net_amount =
        final_amount *
        conversion_rate;

    row.stock_uom_rate =
        final_rate /
        conversion_factor;

    row.taxable_value =
        final_amount;

    row.__unsaved = 1;
}


/* =========================================================
   RESTORE RATE AFTER ERPNext CALCULATION
========================================================= */

function force_standard_rate_values(frm) {
    const conversion_rate =
        flt(
            frm.doc.conversion_rate
        ) || 1;

    for (
        const row of frm.doc.items || []
    ) {
        const item_type =
            normalize_type(
                row.custom_type
            );

        if (
            TYPES_WITHOUT_PRICING.includes(
                item_type
            )
        ) {
            row.rate = 0;
            row.net_rate = 0;

            row.amount = 0;
            row.net_amount = 0;

            row.base_rate = 0;
            row.base_net_rate = 0;

            row.base_amount = 0;
            row.base_net_amount = 0;

            row.stock_uom_rate = 0;
            row.taxable_value = 0;

            row.__unsaved = 1;
            continue;
        }

        const qty =
            flt(row.qty);

        const base_rate =
            flt(
                row
                    .custom_rate_before_discount
            );

        if (!qty || !base_rate) {
            continue;
        }

        /*
         * custom_discountamount is a custom field, so ERPNext's
         * own totals engine never resets it — it's the exact,
         * reliable source for the per-unit discount, whether it
         * was set via Percentage mode or Amount mode.
         */
        const total_discount =
            flt(row.custom_discountamount);

        const discount_per_unit =
            total_discount / qty;

        const discount_percent =
            flt(
                row
                    .custom_discount_percent
            );

        const final_rate =
            flt(
                base_rate -
                discount_per_unit,
                2
            );

        const final_amount =
            flt(final_rate * qty, 2);

        const conversion_factor =
            flt(
                row.conversion_factor
            ) || 1;

        row.price_list_rate =
            base_rate;

        row.base_price_list_rate =
            base_rate *
            conversion_rate;

        row.discount_percentage =
            discount_percent;

        row.discount_amount =
            discount_per_unit;

        /*
         * These are the fields that were
         * becoming zero for rows 2 and 3.
         */
        row.rate =
            final_rate;

        row.net_rate =
            final_rate;

        row.amount =
            final_amount;

        row.net_amount =
            final_amount;

        row.base_rate =
            final_rate *
            conversion_rate;

        row.base_net_rate =
            final_rate *
            conversion_rate;

        row.base_amount =
            final_amount *
            conversion_rate;

        row.base_net_amount =
            final_amount *
            conversion_rate;

        row.stock_uom_rate =
            final_rate /
            conversion_factor;

        row.taxable_value =
            final_amount;

        row.__unsaved = 1;
    }

    frm.refresh_field('items');
    frm.dirty();
}


/* =========================================================
   ERPNext TOTALS AND TAXES
========================================================= */

async function calculate_erpnext_totals(frm) {
    try {
        if (
            frm.cscript
                ?.calculate_taxes_and_totals
        ) {
            await frm.cscript
                .calculate_taxes_and_totals();
        } else {
            await frm.script_manager.trigger(
                'calculate_taxes_and_totals'
            );
        }
    } catch (error) {
        console.error(
            'Unable to calculate ERPNext totals:',
            error
        );
    }
}


/* =========================================================
   GST CALCULATION
========================================================= */

async function calculate_gst(
    frm,
    cdt,
    cdn
) {
    const row =
        locals[cdt][cdn];

    if (!row) {
        return;
    }

    const item_type =
        normalize_type(
            row.custom_type
        );

    if (
        TYPES_WITHOUT_PRICING.includes(
            item_type
        )
    ) {
        await frappe.model.set_value(
            cdt,
            cdn,
            'custom_gst_amount',
            0
        );

        return;
    }

    const gst_amount =
        flt(row.igst_amount) +
        flt(row.cgst_amount) +
        flt(row.sgst_amount) +
        flt(row.cess_amount) +
        flt(
            row.cess_non_advol_amount
        );

    await frappe.model.set_value(
        cdt,
        cdn,
        'custom_gst_amount',
        gst_amount
    );
}


/* =========================================================
   TOTAL CUSTOM DISCOUNT
========================================================= */

function calculate_total_discount(frm) {
    let total = 0;

    for (
        const row of frm.doc.items || []
    ) {
        total += flt(
            row.custom_discountamount
        );
    }

    /*
     * Additional Discount Amount (INR) — the document-level
     * overall discount. ERPNext resolves this to the correct
     * currency value whether it was entered as a % or a flat
     * amount, so it's safe to add directly.
     */
    total += flt(
        frm.doc.discount_amount
    );

    if (
        flt(
            frm.doc.custom_total_discout
        ) !== total
    ) {
        frm.set_value(
            'custom_total_discout',
            total
        );
    }
}