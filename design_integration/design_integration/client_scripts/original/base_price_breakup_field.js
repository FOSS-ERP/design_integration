frappe.ui.form.on('Quotation', {
    refresh(frm) {
        setup_base_price_capture(frm);
    },

    items_on_form_rendered(frm) {
        setup_base_price_capture(frm);
    }
});


frappe.ui.form.on('Quotation Item', {
    custom_base_price(frm, cdt, cdn) {
        save_base_price_expression(frm, cdt, cdn);
    }
});


function setup_base_price_capture(frm) {
    const grid = frm.fields_dict.items?.grid;

    if (!grid?.wrapper?.[0]) return;

    const wrapper = grid.wrapper[0];

    frm.__base_price_expression_cache =
        frm.__base_price_expression_cache || {};

    /*
     Avoid attaching this listener repeatedly.
    */
    if (wrapper.__base_price_capture_attached) {
        return;
    }

    wrapper.__base_price_capture_attached = true;

    /*
     Capture phase = true.
     This tries to read the expression before
     Frappe converts it into the final amount.
    */
    wrapper.addEventListener(
        'input',
        function (event) {
            const input = event.target;

            if (!(input instanceof HTMLInputElement)) {
                return;
            }

            const field_area =
                input.closest(
                    '[data-fieldname="custom_base_price"]'
                );

            if (!field_area) return;

            const expression =
                String(input.value || '').trim();

            if (!/[+\-*/()]/.test(expression)) {
                return;
            }

            const row_name =
                get_base_price_row_name(input);

            if (!row_name) return;

            frm.__base_price_expression_cache[row_name] =
                expression;

            console.log(
                'Base price expression captured:',
                row_name,
                expression
            );
        },
        true
    );
}


function save_base_price_expression(frm, cdt, cdn) {
    const expression =
        frm.__base_price_expression_cache?.[cdn];

    console.log(
        'Base price field changed:',
        cdn,
        expression
    );

    if (!expression) return;

    frappe.model.set_value(
        cdt,
        cdn,
        'custom_base_price_calculation',
        expression
    ).then(() => {
        delete frm
            .__base_price_expression_cache[cdn];

        frm.refresh_field('items');
    });
}


function get_base_price_row_name(input) {
    const grid_row =
        input.closest('.grid-row');

    if (grid_row) {
        const row_name =
            grid_row.getAttribute('data-name') ||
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
            expanded_row.getAttribute('data-name') ||
            expanded_row.dataset.name ||
            null
        );
    }

    return null;
}