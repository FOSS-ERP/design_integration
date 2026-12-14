frappe.ui.form.on("Design Request Item", {
    design_status(frm) {
        sync_to_parent(frm);
    },
    approval_status(frm) {
        sync_to_parent(frm);
    }
});

function sync_to_parent(frm) {
    if (!frm.doc.design_request || !frm.doc.item_code) return;
    frappe.call({
        method: "frappe.client.get",
        args: {
            doctype: "Design Request",
            name: frm.doc.design_request
        },
        callback: function(r) {
            if (!r.message) return;

            let design_request = r.message;
            let matching_row = design_request.items.find(
                item => item.item_code === frm.doc.item_code
            );

            if (!matching_row) return;
            frappe.call({
                method: "frappe.client.set_value",
                args: {
                    doctype: "Design Request Item Child",
                    name: matching_row.name,
                    fieldname: {
                        design_status: frm.doc.design_status,
                        approval_status: frm.doc.approval_status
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