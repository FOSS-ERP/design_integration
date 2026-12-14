frappe.ui.form.on("Design Request Item Child", {
    so_detail: function(frm, cdt, cdn) {
        var row = locals[cdt][cdn];

        if (!row.so_detail) {
            frappe.model.set_value(
                cdt,
                cdn,
                "custom_customer_asked_dimensions",
                ""
            );
            return;
        }

        frappe.db.get_value(
            "Sales Order Item",
            row.so_detail,
            "custom_customer_asked_dimensions"
        ).then(function(r) {
            var dimension = "";

            if (
                r &&
                r.message &&
                r.message.custom_customer_asked_dimensions
            ) {
                dimension =
                    r.message.custom_customer_asked_dimensions;
            }

            frappe.model.set_value(
                cdt,
                cdn,
                "custom_customer_asked_dimensions",
                dimension
            );
        });
    }
});


