"""Row-wise "Delivery Status" on Sales Order items, and EQ Code / description
flow from Sales Order items into Design Requests and Design Request Items.

Delivery Status of a Sales Order item (custom_delivery_status):
    Delivered          delivered qty >= ordered qty
    Partly Delivered   something delivered, not all
    Design: <stage>    nothing delivered yet, and a Design Request Item exists
                       for the row (e.g. "Design: Nesting", "Design: SO Updated")
    Not Delivered      nothing delivered and no design item

It is recalculated when a Delivery Note / stock-updating Sales Invoice is
submitted or cancelled, when a Design Request Item changes stage, and when a
Design Request is created. Failures here are logged and never block the
document being saved/submitted.
"""

import frappe
from frappe.utils import cint, flt

FIELD = "custom_delivery_status"

DELIVERED = "Delivered"
PARTLY_DELIVERED = "Partly Delivered"
NOT_DELIVERED = "Not Delivered"
DESIGN_PREFIX = "Design: "

# Order of the design stages (used when one SO row has several design items).
DESIGN_STAGE_ORDER = [
    "Pending",
    "Approval Drawing",
    "Send for Approval",
    "Design",
    "Modelling",
    "Production Drawing",
    "SKU Generation",
    "BOM",
    "Nesting",
    "SO Updated",
    "Completed",
    "Cancelled",
]


# ---------------------------------------------------------------------------
# Delivery status calculation
# ---------------------------------------------------------------------------


def get_delivery_status(qty, delivered_qty, design_statuses=None):
    qty = flt(qty)
    delivered_qty = flt(delivered_qty)

    if qty > 0 and delivered_qty >= qty:
        return DELIVERED
    if delivered_qty > 0:
        return PARTLY_DELIVERED

    design_statuses = [s for s in (design_statuses or []) if s]
    if design_statuses:
        unique = sorted(
            set(design_statuses),
            key=lambda s: DESIGN_STAGE_ORDER.index(s) if s in DESIGN_STAGE_ORDER else len(DESIGN_STAGE_ORDER),
        )
        return DESIGN_PREFIX + " / ".join(unique)

    return NOT_DELIVERED


def get_design_statuses_for_so_items(so_items, sales_order=None):
    """Return {so_item_name: [design_status, ...]} for the given SO item rows.

    Rows are matched to Design Request rows through so_detail. If the Sales
    Order is an amendment, Design Requests made against the cancelled original
    still point at the original rows, so those are matched by row number and
    item code as well.
    """
    names = [row.name for row in so_items if row.get("name")]
    result = {name: [] for name in names}
    if not names:
        return result

    # so_detail values to look for, and which SO row each belongs to
    lookup = {name: name for name in names}
    for old_name, new_name in _get_amended_row_map(so_items, sales_order).items():
        lookup.setdefault(old_name, new_name)

    children = frappe.get_all(
        "Design Request Item Child",
        filters={"so_detail": ["in", list(lookup)], "parenttype": "Design Request"},
        fields=["so_detail", "design_status", "design_request_item"],
    )
    if not children:
        return result

    dri_names = [c.design_request_item for c in children if c.get("design_request_item")]
    dri_status = {}
    if dri_names:
        for dri in frappe.get_all(
            "Design Request Item",
            filters={"name": ["in", dri_names]},
            fields=["name", "design_status"],
        ):
            dri_status[dri.name] = dri.design_status

    for child in children:
        target = lookup.get(child.so_detail)
        if not target:
            continue
        if child.get("design_request_item") and child.design_request_item in dri_status:
            status = dri_status[child.design_request_item]
        elif child.get("design_request_item"):
            # linked design item was deleted
            continue
        else:
            status = child.design_status
        result[target].append(status)

    return result


def _get_amended_row_map(so_items, sales_order):
    """Map rows of the cancelled original(s) of an amended Sales Order to the
    rows of this order.

    Amendments often reorder rows and change items, so a row only matches when
    the item is the same AND, if both rows have an EQ Code, the EQ Code is the
    same. In order of preference:
      1. same EQ Code + same item (EQ Code unique in the new order)
      2. same row number + same item
      3. the only row with that item in the new order
    Rows whose item changed are NOT matched (the design was made for the old
    item), so they are reported instead of being silently re-linked.
    """
    if not sales_order:
        return {}

    eq_field = frappe.get_meta("Sales Order Item").has_field("custom_model")
    fields = ["name", "idx", "item_code"] + (["custom_model"] if eq_field else [])

    new_rows = frappe.get_all(
        "Sales Order Item",
        filters={"parent": sales_order, "parenttype": "Sales Order"},
        fields=fields,
    ) if eq_field else so_items

    by_eq_item, eq_count, by_idx_item, by_item = {}, {}, {}, {}
    for row in new_rows:
        eq = (row.get("custom_model") or "").strip()
        if eq:
            eq_count[eq] = eq_count.get(eq, 0) + 1
            by_eq_item[(eq, row.item_code)] = row
        by_idx_item[(cint(row.idx), row.item_code)] = row
        by_item.setdefault(row.item_code, []).append(row)

    def compatible(old_eq, new_row):
        new_eq = (new_row.get("custom_model") or "").strip()
        return not (old_eq and new_eq and old_eq != new_eq)

    mapping = {}
    for ancestor in _get_amendment_ancestors(sales_order):
        for old in frappe.get_all(
            "Sales Order Item",
            filters={"parent": ancestor, "parenttype": "Sales Order"},
            fields=fields,
        ):
            old_eq = (old.get("custom_model") or "").strip()
            new_row = None
            if old_eq and eq_count.get(old_eq) == 1:
                new_row = by_eq_item.get((old_eq, old.item_code))
            if not new_row:
                candidate = by_idx_item.get((cint(old.idx), old.item_code))
                if candidate and compatible(old_eq, candidate):
                    new_row = candidate
            if not new_row and len(by_item.get(old.item_code, [])) == 1:
                candidate = by_item[old.item_code][0]
                if compatible(old_eq, candidate):
                    new_row = candidate
            if new_row:
                mapping[old.name] = new_row.name

    return mapping


def _get_amendment_ancestors(sales_order):
    ancestors = []
    amended_from = frappe.db.get_value("Sales Order", sales_order, "amended_from")
    while amended_from and amended_from not in ancestors:
        ancestors.append(amended_from)
        amended_from = frappe.db.get_value("Sales Order", amended_from, "amended_from")
    return ancestors


def update_sales_order_delivery_status(sales_orders):
    """Recalculate and store Delivery Status for every row of these Sales Orders."""
    if isinstance(sales_orders, str):
        sales_orders = [sales_orders]

    for sales_order in {so for so in (sales_orders or []) if so}:
        if not frappe.db.exists("Sales Order", sales_order):
            continue
        if not frappe.get_meta("Sales Order Item").has_field(FIELD):
            return

        rows = frappe.get_all(
            "Sales Order Item",
            filters={"parent": sales_order, "parenttype": "Sales Order"},
            fields=["name", "idx", "item_code", "qty", "delivered_qty", FIELD],
        )
        design = get_design_statuses_for_so_items(rows, sales_order)

        for row in rows:
            status = get_delivery_status(row.qty, row.delivered_qty, design.get(row.name))
            if row.get(FIELD) != status:
                frappe.db.set_value("Sales Order Item", row.name, FIELD, status, update_modified=False)


def _safely(fn, *args):
    try:
        fn(*args)
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Design Integration: Delivery Status update failed")


# ---------------------------------------------------------------------------
# doc_events
# ---------------------------------------------------------------------------


def sales_order_validate(doc, method=None):
    """Fill the column on the form itself (draft / new orders)."""
    if not doc.meta.get_field("items") or not frappe.get_meta("Sales Order Item").has_field(FIELD):
        return
    try:
        rows = [row for row in doc.items if row.get("creation")] if not doc.is_new() else []
        design = get_design_statuses_for_so_items(rows, doc.name) if rows else {}
        for row in doc.items:
            row.set(FIELD, get_delivery_status(row.qty, row.delivered_qty, design.get(row.name)))
    except Exception:
        frappe.log_error(frappe.get_traceback(), "Design Integration: Delivery Status update failed")


def delivery_note_changed(doc, method=None):
    """Delivery Note submit / cancel."""
    sales_orders = {row.get("against_sales_order") for row in doc.get("items", [])}
    _safely(update_sales_order_delivery_status, list(sales_orders))


def sales_invoice_changed(doc, method=None):
    """Sales Invoice submit / cancel - only delivers when Update Stock is ticked."""
    if not cint(doc.get("update_stock")):
        return
    sales_orders = {row.get("sales_order") for row in doc.get("items", [])}
    _safely(update_sales_order_delivery_status, list(sales_orders))


def design_request_item_changed(doc, method=None):
    """Design Request Item saved / deleted: refresh its Sales Order."""
    _safely(_update_for_design_request_item, doc)


def _update_for_design_request_item(doc):
    sales_orders = set()
    for child in frappe.get_all(
        "Design Request Item Child",
        filters={"design_request_item": doc.name, "parenttype": "Design Request"},
        fields=["so_detail", "parent"],
    ):
        if child.so_detail:
            so = frappe.db.get_value("Sales Order Item", child.so_detail, "parent")
            sales_orders.add(_get_live_sales_order(so))
        else:
            sales_orders.add(frappe.db.get_value("Design Request", child.parent, "sales_order"))

    if doc.get("custom_sales_order"):
        sales_orders.add(_get_live_sales_order(doc.custom_sales_order))
    if doc.get("design_request"):
        sales_orders.add(_get_live_sales_order(frappe.db.get_value("Design Request", doc.design_request, "sales_order")))

    update_sales_order_delivery_status([so for so in sales_orders if so])


def design_request_changed(doc, method=None):
    _safely(update_sales_order_delivery_status, [_get_live_sales_order(doc.get("sales_order"))])


def _get_live_sales_order(sales_order):
    """If the order was cancelled and amended, return the latest amendment."""
    seen = set()
    while sales_order and sales_order not in seen:
        seen.add(sales_order)
        if frappe.db.get_value("Sales Order", sales_order, "docstatus") != 2:
            return sales_order
        amendment = frappe.db.get_value("Sales Order", {"amended_from": sales_order}, "name")
        if not amendment:
            return sales_order
        sales_order = amendment
    return sales_order


# ---------------------------------------------------------------------------
# EQ Code / description flow: Sales Order Item -> Design Request (Item)
# ---------------------------------------------------------------------------

SO_FIELDS = ["name", "description", "custom_model", "custom_customer_asked_dimensions"]


def design_request_fill_from_sales_order(doc, method=None):
    """Design Request validate: rows with a Sales Order Item get its EQ Code
    (if blank) and, for newly added rows, its description."""
    rows = [row for row in doc.get("items", []) if row.get("so_detail")]
    if not rows:
        return

    so_items = {
        r.name: r
        for r in frappe.get_all(
            "Sales Order Item",
            filters={"name": ["in", list({row.so_detail for row in rows})]},
            fields=_existing_fields("Sales Order Item", SO_FIELDS),
        )
    }
    for row in rows:
        so_item = so_items.get(row.so_detail)
        if not so_item:
            continue
        if not row.get("custom_model") and so_item.get("custom_model"):
            row.custom_model = so_item.custom_model
        # new rows (not saved yet) take the Sales Order line's description
        if not row.get("creation") and so_item.get("description"):
            row.description = so_item.description


def design_request_item_fill_from_sales_order(doc, method=None):
    """Design Request Item validate: fill a blank EQ Code from its Sales Order Item."""
    if doc.get("custom_model"):
        return

    so_item = _get_sales_order_item_for_design_item(doc)
    if so_item and so_item.get("custom_model"):
        doc.custom_model = so_item.custom_model


def _get_sales_order_item_for_design_item(doc):
    so_detail = None
    if not doc.is_new():
        so_detail = frappe.db.get_value(
            "Design Request Item Child",
            {"design_request_item": doc.name, "parenttype": "Design Request"},
            "so_detail",
        )

    if not so_detail and doc.get("custom_sales_order") and doc.get("item_code"):
        matches = frappe.get_all(
            "Sales Order Item",
            filters={"parent": doc.custom_sales_order, "item_code": doc.item_code},
            pluck="name",
        )
        if len(matches) == 1:
            so_detail = matches[0]

    if not so_detail:
        return None

    return frappe.db.get_value(
        "Sales Order Item", so_detail, _existing_fields("Sales Order Item", SO_FIELDS), as_dict=True
    )


def _existing_fields(doctype, fields):
    meta = frappe.get_meta(doctype)
    return [f for f in fields if f == "name" or meta.has_field(f)]


# ---------------------------------------------------------------------------
# Amended Sales Orders: move Design Request links to the new order
# ---------------------------------------------------------------------------


def sales_order_on_submit(doc, method=None):
    """When an amended Sales Order is submitted, Design Requests made against
    the cancelled original are moved to it, so "SO Updated" writes the new item
    into the live order (it used to fail with "Sales Order ... is cancelled")
    and remaining design qty is counted against the right order."""
    if doc.get("amended_from"):
        _safely(relink_design_requests_to_amendment, doc.name)
    _safely(update_sales_order_delivery_status, [doc.name])


def relink_design_requests_to_amendment(sales_order):
    ancestors = _get_amendment_ancestors(sales_order)
    if not ancestors:
        return {"rows": 0, "unmatched": 0}

    so_items = frappe.get_all(
        "Sales Order Item",
        filters={"parent": sales_order, "parenttype": "Sales Order"},
        fields=["name", "idx", "item_code"],
    )
    row_map = _get_amended_row_map(so_items, sales_order)

    old_rows = frappe.get_all(
        "Sales Order Item",
        filters={"parent": ["in", ancestors], "parenttype": "Sales Order"},
        pluck="name",
    )
    moved = unmatched = 0
    if old_rows:
        for child in frappe.get_all(
            "Design Request Item Child",
            filters={"so_detail": ["in", old_rows], "parenttype": "Design Request"},
            fields=["name", "so_detail"],
        ):
            new_row = row_map.get(child.so_detail)
            if new_row:
                frappe.db.set_value("Design Request Item Child", child.name, "so_detail", new_row, update_modified=False)
                moved += 1
            else:
                unmatched += 1

    for name in frappe.get_all("Design Request", filters={"sales_order": ["in", ancestors]}, pluck="name"):
        frappe.db.set_value("Design Request", name, "sales_order", sales_order, update_modified=False)

    if frappe.get_meta("Design Request Item").has_field("custom_sales_order"):
        for name in frappe.get_all("Design Request Item", filters={"custom_sales_order": ["in", ancestors]}, pluck="name"):
            frappe.db.set_value("Design Request Item", name, "custom_sales_order", sales_order, update_modified=False)

    if unmatched:
        frappe.log_error(
            f"{unmatched} Design Request row(s) of {', '.join(ancestors)} could not be matched to a row of "
            f"amended Sales Order {sales_order} (item or EQ Code changed in the amendment) and still point to the "
            f"cancelled order. Please check these Design Requests.",
            "Design Integration: Sales Order amendment relink",
        )
    return {"rows": moved, "unmatched": unmatched}
