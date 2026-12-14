"""One-time backfill:
1. EQ Code (custom_model) that is blank on Design Request rows / Design Request
   Items but filled on the linked Sales Order Item is copied over. Existing
   values are never overwritten.
2. Fill the new Sales Order Item "Delivery Status" column for all orders.
3. Design Requests made against a Sales Order that was later cancelled and
   amended are moved to the submitted amendment.
"""

import frappe

from design_integration.design_integration.custom_field import create_custom_fields_on_migrate
from design_integration.design_integration.delivery_status import (
    relink_design_requests_to_amendment,
    update_sales_order_delivery_status,
)


def execute():
    # the column is normally created after migrate; make sure it exists now
    create_custom_fields_on_migrate()
    frappe.clear_cache(doctype="Sales Order Item")

    # Design Requests still pointing at cancelled (amended) Sales Orders -> live amendment
    moved = unmatched = 0
    for sales_order in frappe.get_all(
        "Sales Order", filters={"docstatus": 1, "amended_from": ["is", "set"]}, pluck="name"
    ):
        result = relink_design_requests_to_amendment(sales_order)
        moved += result["rows"]
        unmatched += result["unmatched"]
    print(
        f"[design_integration] backfill - moved {moved} Design Request row(s) to amended Sales Orders"
        f" ({unmatched} could not be matched, see Error Log)"
    )

    children = frappe.db.sql(
        """
        SELECT c.name, c.design_request_item, soi.custom_model
        FROM `tabDesign Request Item Child` c
        INNER JOIN `tabSales Order Item` soi ON soi.name = c.so_detail
        WHERE c.parenttype = 'Design Request'
          AND IFNULL(soi.custom_model, '') != ''
        """,
        as_dict=True,
    )

    child_count = item_count = 0
    for row in children:
        if not frappe.db.get_value("Design Request Item Child", row.name, "custom_model"):
            frappe.db.set_value("Design Request Item Child", row.name, "custom_model", row.custom_model, update_modified=False)
            child_count += 1
        if row.design_request_item and frappe.db.exists("Design Request Item", row.design_request_item):
            if not frappe.db.get_value("Design Request Item", row.design_request_item, "custom_model"):
                frappe.db.set_value("Design Request Item", row.design_request_item, "custom_model", row.custom_model, update_modified=False)
                item_count += 1

    sales_orders = frappe.get_all("Sales Order", filters={"docstatus": ["<", 2]}, pluck="name")
    update_sales_order_delivery_status(sales_orders)

    print(
        f"[design_integration] backfill_eq_code_and_delivery_status - EQ Code filled on {child_count} "
        f"Design Request row(s) and {item_count} Design Request Item(s); "
        f"Delivery Status set on {len(sales_orders)} Sales Order(s)"
    )
