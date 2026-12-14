frappe.ui.form.on('Quotation', {
    refresh(frm) {
        add_bulk_update_controls(frm);
        schedule_filter_refresh(frm);
    },

    items_on_form_rendered(frm) {
        add_bulk_update_controls(frm);
        schedule_filter_refresh(frm);
    }
});


frappe.ui.form.on('Quotation Item', {
    items_add(frm) {
        schedule_filter_refresh(frm);
    },

    custom_type(frm) {
        schedule_filter_refresh(frm);
    },

    custom_make(frm) {
        schedule_filter_refresh(frm);
    },
    
    custom_area(frm) {
        schedule_filter_refresh(frm);
    },

    items_remove(frm) {
        schedule_filter_refresh(frm);
    }
});


/*
 FIX: this function was called throughout the script
 but never defined, causing an uncaught ReferenceError
 on every form refresh. That error was breaking the
 rest of the refresh cycle and interfering with core
 Frappe button rendering (Create, Set as Lost, etc).

 This debounces apply_row_filter so it doesn't run
 excessively while rows are being added/edited.
*/
function schedule_filter_refresh(frm) {
    if (frm.__filter_refresh_timeout) {
        clearTimeout(frm.__filter_refresh_timeout);
    }

    frm.__filter_refresh_timeout = setTimeout(() => {
        apply_row_filter(frm);
    }, 100);
}


function add_bulk_update_controls(frm) {
    const grid = frm.fields_dict.items?.grid;

    if (!grid) return;

    // Do not create the controls more than once
    if (
        grid.wrapper
            .find('.custom-bulk-update-filter')
            .length
    ) {
        return;
    }

    const type_field = frappe.meta.get_docfield(
        'Quotation Item',
        'custom_type',
        frm.doc.name
    );

    const type_options = (type_field?.options || '')
        .split('\n')
        .map(option => option.trim())
        .filter(Boolean);

    const wrapper = $(`
        <div class="custom-bulk-update-filter">

            <div class="bulk-filter-field">
                <label>Type</label>

                <select class="form-control type-filter">
                    <option value="">All Types</option>
                </select>
            </div>

            <div class="bulk-filter-field">
                <label>Make</label>

                <div class="make-link-control"></div>
            </div>

            <div class="bulk-filter-field">
                <label>Area</label>

                <div class="area-link-control"></div>
            </div>

            <div class="bulk-filter-field">
                <label>SxLxD %</label>

                <input
                    type="number"
                    class="form-control bulk-packing-percent"
                    step="0.01"
                >
            </div>

            <div class="bulk-filter-field">
                <label>Misc Amount</label>

                <input
                    type="number"
                    class="form-control bulk-misc-amount"
                    step="0.01"
                >
            </div>

            <div class="bulk-filter-field">
                <label>Margin %</label>

                <input
                    type="number"
                    class="form-control bulk-margin-percent"
                    step="0.01"
                >
            </div>

            <div class="bulk-filter-actions">
                <button
                    type="button"
                    class="btn btn-primary btn-sm apply-bulk-values"
                >
                    Apply
                </button>

                <button
                    type="button"
                    class="btn btn-default btn-sm clear-bulk-filter"
                >
                    Clear
                </button>
            </div>

        </div>
    `);

    grid.wrapper.prepend(wrapper);

    /*
     Main container alignment
    */
    wrapper.css({
        display: 'grid',
        gridTemplateColumns:
            '140px 190px 190px 120px 140px 120px auto',
        alignItems: 'end',
        columnGap: '12px',
        rowGap: '10px',
        padding: '12px',
        marginBottom: '10px',
        border: '1px solid var(--border-color)',
        borderRadius: '6px',
        background: 'var(--fg-color)'
    });

    /*
     Every field has exactly:
     - 20px label
     - 5px gap
     - 34px input
    */
    wrapper.find('.bulk-filter-field').css({
        display: 'grid',
        gridTemplateRows: '20px 34px',
        rowGap: '5px',
        alignItems: 'end',
        minWidth: 0
    });

    wrapper
        .find('.bulk-filter-field > label')
        .css({
            display: 'block',
            margin: 0,
            padding: 0,
            height: '20px',
            lineHeight: '20px',
            fontWeight: 500
        });

    wrapper.find(
        '.type-filter, ' +
        '.bulk-packing-percent, ' +
        '.bulk-misc-amount, ' +
        '.bulk-margin-percent'
    ).css({
        width: '100%',
        height: '34px',
        minHeight: '34px',
        margin: 0
    });

    wrapper
        .find('.bulk-filter-actions')
        .css({
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            height: '34px',
            margin: 0,
            padding: 0
        });

    /*
     Responsive layout for smaller screens
    */
    if (window.innerWidth < 1200) {
        wrapper.css({
            gridTemplateColumns:
                'repeat(3, minmax(140px, 1fr))'
        });

        wrapper
            .find('.bulk-filter-actions')
            .css({
                justifyContent: 'flex-start'
            });
    }

    const type_select =
        wrapper.find('.type-filter');

    type_options.forEach(type => {
        type_select.append(
            $('<option>', {
                value: type,
                text: type
            })
        );
    });

    /*
     Make Link field.

     The query returns only Makes present in the
     current Items table.

     When Type is selected, it returns only Makes
     belonging to rows of that Type.
    */
    const make_control =
        frappe.ui.form.make_control({
            parent:
                wrapper.find('.make-link-control'),

            df: {
                fieldtype: 'Link',
                fieldname: 'bulk_make',
                options: 'Make',
                placeholder: 'All Makes',

                get_query() {
                    const available_makes =
                        get_available_makes(frm);

                    if (!available_makes.length) {
                        return {
                            filters: {
                                name: [
                                    '=',
                                    '__NO_MATCHING_MAKE__'
                                ]
                            }
                        };
                    }

                    return {
                        filters: {
                            name: [
                                'in',
                                available_makes
                            ]
                        }
                    };
                },

                change() {
                    validate_selected_area(frm);
                    clear_bulk_inputs(frm);
                    apply_row_filter(frm);
                }
            },

            render_input: true
        });

    make_control.refresh();

    frm.__bulk_make_control = make_control;

    style_link_control(wrapper.find('.make-link-control'));

    /*
     Area Link field.

     Options come from the Quote Area doctype.

     The query returns only Areas present in the
     current Items table, scoped to whichever
     Type and/or Make are currently selected.
    */
    const area_control =
        frappe.ui.form.make_control({
            parent:
                wrapper.find('.area-link-control'),

            df: {
                fieldtype: 'Link',
                fieldname: 'bulk_area',
                options: 'Quote Area',
                placeholder: 'All Areas',

                get_query() {
                    const available_areas =
                        get_available_areas(frm);

                    if (!available_areas.length) {
                        return {
                            filters: {
                                name: [
                                    '=',
                                    '__NO_MATCHING_AREA__'
                                ]
                            }
                        };
                    }

                    return {
                        filters: {
                            name: [
                                'in',
                                available_areas
                            ]
                        }
                    };
                },

                change() {
                    clear_bulk_inputs(frm);
                    apply_row_filter(frm);
                }
            },

            render_input: true
        });

    area_control.refresh();

    frm.__bulk_area_control = area_control;

    style_link_control(wrapper.find('.area-link-control'));

    /*
     When Type changes:
     - Recalculate the allowed Makes and Areas
     - Clear Make/Area if they no longer belong to Type
     - Filter the rows
    */
    type_select.on(
        'change',
        async function () {
            await validate_selected_make(frm);
            await validate_selected_area(frm);

            clear_bulk_inputs(frm);
            apply_row_filter(frm);
        }
    );

    wrapper
        .find('.apply-bulk-values')
        .on('click', async function () {
            await apply_bulk_values(frm);
        });

    wrapper
        .find('.clear-bulk-filter')
        .on('click', async function () {
            type_select.val('');

            await make_control.set_value('');
            await area_control.set_value('');

            clear_bulk_inputs(frm);
            apply_row_filter(frm);
        });
}


/*
 Fix Frappe Link field alignment.
 Shared between Make and Area link controls.
*/
function style_link_control(link_wrapper) {
    link_wrapper.css({
        width: '100%',
        height: '34px',
        margin: 0,
        padding: 0
    });

    link_wrapper
        .find('.frappe-control')
        .css({
            margin: 0,
            padding: 0
        });

    link_wrapper
        .find('.form-group')
        .css({
            margin: 0,
            padding: 0
        });

    link_wrapper
        .find('.control-label')
        .css({
            display: 'none',
            height: 0,
            margin: 0,
            padding: 0
        });

    link_wrapper
        .find('.help-box')
        .hide();

    link_wrapper
        .find('.control-input-wrapper')
        .css({
            margin: 0,
            padding: 0,
            height: '34px'
        });

    link_wrapper
        .find('.control-input')
        .css({
            margin: 0,
            padding: 0,
            height: '34px'
        });

    link_wrapper
        .find('.link-field')
        .css({
            margin: 0,
            padding: 0,
            height: '34px'
        });

    link_wrapper
        .find('.awesomplete')
        .css({
            width: '100%',
            height: '34px',
            display: 'block'
        });

    link_wrapper
        .find('.form-control')
        .css({
            width: '100%',
            height: '34px',
            minHeight: '34px',
            margin: 0
        });
}


/*
 Returns Makes available in the Items table.

 When a Type is selected, only rows belonging
 to that Type are considered.
*/
function get_available_makes(frm) {
    const grid = frm.fields_dict.items?.grid;

    if (!grid) return [];

    const wrapper =
        grid.wrapper.find(
            '.custom-bulk-update-filter'
        );

    const selected_type =
        wrapper.find('.type-filter').val() || '';

    const makes = (frm.doc.items || [])
        .filter(row => {
            const row_type =
                (row.custom_type || '').trim();

            return (
                !selected_type ||
                row_type === selected_type
            );
        })
        .map(row => {
            return (
                row.custom_make || ''
            ).trim();
        })
        .filter(Boolean);

    /*
     Remove duplicates and sort alphabetically
    */
    return [...new Set(makes)].sort(
        (a, b) => a.localeCompare(b)
    );
}


/*
 Returns Areas available in the Items table.

 Scoped to the currently selected Type and/or
 Make, same pattern as get_available_makes.
*/
function get_available_areas(frm) {
    const grid = frm.fields_dict.items?.grid;

    if (!grid) return [];

    const wrapper =
        grid.wrapper.find(
            '.custom-bulk-update-filter'
        );

    const selected_type =
        wrapper.find('.type-filter').val() || '';

    const selected_make =
        frm.__bulk_make_control
            ?.get_value() || '';

    const areas = (frm.doc.items || [])
        .filter(row => {
            const row_type =
                (row.custom_type || '').trim();

            const row_make =
                (row.custom_make || '').trim();

            const type_matches =
                !selected_type ||
                row_type === selected_type;

            const make_matches =
                !selected_make ||
                row_make === selected_make;

            return type_matches && make_matches;
        })
        .map(row => {
            return (
                row.custom_area || ''
            ).trim();
        })
        .filter(Boolean);

    /*
     Remove duplicates and sort alphabetically
    */
    return [...new Set(areas)].sort(
        (a, b) => a.localeCompare(b)
    );
}


/*
 Clears selected Make when it is not available
 under the currently selected Type.
*/
async function validate_selected_make(frm) {
    const make_control =
        frm.__bulk_make_control;

    if (!make_control) return;

    const selected_make =
        make_control.get_value() || '';

    if (!selected_make) return;

    const available_makes =
        get_available_makes(frm);

    if (
        !available_makes.includes(selected_make)
    ) {
        await make_control.set_value('');
    }
}


/*
 Clears selected Area when it is not available
 under the currently selected Type/Make.
*/
async function validate_selected_area(frm) {
    const area_control =
        frm.__bulk_area_control;

    if (!area_control) return;

    const selected_area =
        area_control.get_value() || '';

    if (!selected_area) return;

    const available_areas =
        get_available_areas(frm);

    if (
        !available_areas.includes(selected_area)
    ) {
        await area_control.set_value('');
    }
}


function get_selected_filters(frm) {
    const grid = frm.fields_dict.items?.grid;

    if (!grid) {
        return {
            selected_type: '',
            selected_make: '',
            selected_area: ''
        };
    }

    const wrapper =
        grid.wrapper.find(
            '.custom-bulk-update-filter'
        );

    return {
        selected_type:
            wrapper
                .find('.type-filter')
                .val() || '',

        selected_make:
            frm.__bulk_make_control
                ?.get_value() || '',

        selected_area:
            frm.__bulk_area_control
                ?.get_value() || ''
    };
}


function row_matches_filters(
    row,
    selected_type,
    selected_make,
    selected_area
) {
    const row_type =
        (row.custom_type || '').trim();

    const row_make =
        (row.custom_make || '').trim();

    const row_area =
        (row.custom_area || '').trim();

    const type_matches =
        !selected_type ||
        row_type === selected_type;

    const make_matches =
        !selected_make ||
        row_make === selected_make;

    const area_matches =
        !selected_area ||
        row_area === selected_area;

    /*
     When multiple filters are selected,
     all of them must match.
    */
    return type_matches && make_matches && area_matches;
}


function apply_row_filter(frm) {
    const grid = frm.fields_dict.items?.grid;

    if (!grid) return;

    const {
        selected_type,
        selected_make,
        selected_area
    } = get_selected_filters(frm);

    grid.grid_rows.forEach(grid_row => {
        const show_row =
            row_matches_filters(
                grid_row.doc,
                selected_type,
                selected_make,
                selected_area
            );

        grid_row.wrapper.toggle(show_row);
    });
}


async function apply_bulk_values(frm) {
    const grid = frm.fields_dict.items?.grid;

    if (!grid) return;

    const wrapper =
        grid.wrapper.find(
            '.custom-bulk-update-filter'
        );

    const {
        selected_type,
        selected_make,
        selected_area
    } = get_selected_filters(frm);

    /*
     Prevent accidental update of every row.
    */
    if (!selected_type && !selected_make && !selected_area) {
        frappe.msgprint(
            'Please select at least one Type, Make or Area before applying values.'
        );

        return;
    }

    const packing_value =
        wrapper
            .find('.bulk-packing-percent')
            .val();

    const misc_value =
        wrapper
            .find('.bulk-misc-amount')
            .val();

    const margin_value =
        wrapper
            .find('.bulk-margin-percent')
            .val();

    if (
        packing_value === '' &&
        misc_value === '' &&
        margin_value === ''
    ) {
        frappe.msgprint(
            'Please enter at least one value.'
        );

        return;
    }

    const matching_rows =
        (frm.doc.items || []).filter(row => {
            return row_matches_filters(
                row,
                selected_type,
                selected_make,
                selected_area
            );
        });

    if (!matching_rows.length) {
        frappe.msgprint(
            'No rows match the selected Type, Make and Area.'
        );

        return;
    }

    const values = {};

    if (packing_value !== '') {
        // SxLxD % (fieldname custom_packing_percent)
        values.custom_packing_percent = flt(packing_value);
    }

    if (misc_value !== '') {
        values.custom_misc_amount = flt(misc_value);
    }

    if (margin_value !== '') {
        values.custom_margin_percent = flt(margin_value);
    }

    /*
     PERFORMANCE: previously each value was set separately and
     each change fired the "Quote Rating + Discount" handler,
     which recalculated the row AND re-rendered the whole items
     grid - up to 3 full grid renders per row. Now the values
     are set in bulk mode and each changed row is recalculated
     exactly once, with a single grid refresh at the end.
     Rows whose values did not change are not recalculated
     (same as before).
    */
    const can_recalculate =
        typeof qr_run_bulk === 'function' &&
        typeof calculate_rate === 'function';

    const run =
        can_recalculate
            ? qr_run_bulk
            : (_frm, fn) => fn();

    await run(frm, async () => {
        for (const row of matching_rows) {
            const changed = Object.keys(values).some(
                fieldname => row[fieldname] !== values[fieldname]
            );

            for (const [fieldname, value] of Object.entries(values)) {
                await frappe.model.set_value(
                    row.doctype,
                    row.name,
                    fieldname,
                    value
                );
            }

            if (changed && can_recalculate) {
                await calculate_rate(
                    frm,
                    row.doctype,
                    row.name,
                    false
                );
            }
        }
    });

    if (typeof calculate_total_discount === 'function') {
        calculate_total_discount(frm);
    }

    frm.refresh_field('items');

    setTimeout(() => {
        apply_row_filter(frm);
    }, 150);

    const filter_parts = [];

    if (selected_type) {
        filter_parts.push(`Type ${selected_type}`);
    }

    if (selected_make) {
        filter_parts.push(`Make ${selected_make}`);
    }

    if (selected_area) {
        filter_parts.push(`Area ${selected_area}`);
    }

    const filter_message = filter_parts.join(' and ');

    frappe.show_alert({
        message:
            `${matching_rows.length} row(s) matching ${filter_message} updated`,
        indicator: 'green'
    });
}


function clear_bulk_inputs(frm) {
    const grid = frm.fields_dict.items?.grid;

    if (!grid) return;

    const wrapper =
        grid.wrapper.find(
            '.custom-bulk-update-filter'
        );

    wrapper
        .find('.bulk-packing-percent')
        .val('');

    wrapper
        .find('.bulk-misc-amount')
        .val('');

    wrapper
        .find('.bulk-margin-percent')
        .val('');
}