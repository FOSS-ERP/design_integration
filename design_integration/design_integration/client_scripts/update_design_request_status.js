frappe.ui.form.on("Design Request Item", {
    design_status(frm) {
        sync_to_parent(frm);
    },
    approval_status(frm) {
        sync_to_parent(frm);
    }
});

/*
 PERFORMANCE: this used to download the ENTIRE Design Request
 (frappe.client.get, every row and child table) just to find one
 row, and then always re-saved the whole Design Request - even when
 the row already had these values.

 Now it fetches only the matching row (same match: first row of
 that Design Request with this item_code, by row order) and only
 saves when the status actually differs.
*/
function sync_to_parent(frm) {
    if (!frm.doc.design_request || !frm.doc.item_code) return;

    frappe.call({
        method: "frappe.client.get_list",
        args: {
            doctype: "Design Request Item Child",
            parent: "Design Request",
            filters: {
                parent: frm.doc.design_request,
                parenttype: "Design Request",
                parentfield: "items",
                item_code: frm.doc.item_code
            },
            fields: ["name", "design_status", "approval_status"],
            order_by: "idx asc",
            limit_page_length: 1
        },
        callback: function(r) {
            const matching_row = (r.message || [])[0];
            if (!matching_row) return;

            const design_status = frm.doc.design_status;
            const approval_status = frm.doc.approval_status;

            if (
                (matching_row.design_status || null) === (design_status || null) &&
                (matching_row.approval_status || null) === (approval_status || null)
            ) {
                return;
            }

            frappe.call({
                method: "frappe.client.set_value",
                args: {
                    doctype: "Design Request Item Child",
                    name: matching_row.name,
                    fieldname: {
                        design_status: design_status,
                        approval_status: approval_status
                    }
                },
                callback: function(r) {
                    if (r.message) {
                        frappe.show_alert({
                            message: __("Design Request updated successfully"),
                            indicator: "green"
                        }, 3);
                    }
                }
            });
        }
    });
}
