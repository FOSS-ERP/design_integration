from __future__ import unicode_literals

# -*- coding: utf-8 -*-
# Copyright (c) 2025, AxelGear and contributors
# For license information, please see license.txt

# App configuration
app_name = "design_integration"
app_title = "Design Integration"
app_publisher = "Axelgear"
app_description = "Design Integration"
app_email = "rejithr1995@gmail.com"
app_license = "mit"


# Include JS files
app_include_js = [
	"/assets/design_integration/js/design_integration.js",
	"/assets/design_integration/js/design_tasks_page.js",
	# design_request_item_form.js removed from here: the file is empty and was
	# an extra request on every page load.
]

doctype_js = {
    "Project": "public/js/project.js",
    "Purchase Order": "public/js/purchase_order.js",
    "Purchase Receipt": "public/js/purchase_receipt.js",
    "Production Plan": "public/js/production_plan.js",
    "Stock Entry": "public/js/stock_entry.js",
}

# Include CSS files
app_include_css = [
    "assets/design_integration/css/design.css"
]

## after migrate
after_migrate = "design_integration.design_integration.custom_field.create_custom_fields_on_migrate"

# DocType Events
doc_events = {
	"Item": {
		"autoname": "design_integration.design_integration.doctype.design_request_item.design_request_item.preserve_generated_item_code",
	},
	"Purchase Order": {
		"validate": "design_integration.design_integration.subcontracting.sync_subcontract_raw_material_details",
	},
	"Purchase Receipt": {
		"validate": "design_integration.design_integration.subcontracting.sync_subcontract_raw_material_details",
	},
	"Subcontracting Receipt": {
		"validate": "design_integration.design_integration.subcontracting.remove_subcontracting_receipt_scrap_value",
	},
	# Row-wise Delivery Status on Sales Order items + EQ Code flow to Design Requests
	"Sales Order": {
		"validate": "design_integration.design_integration.delivery_status.sales_order_validate",
		"on_submit": "design_integration.design_integration.delivery_status.sales_order_on_submit",
	},
	"Delivery Note": {
		"on_submit": "design_integration.design_integration.delivery_status.delivery_note_changed",
		"on_cancel": "design_integration.design_integration.delivery_status.delivery_note_changed",
	},
	"Sales Invoice": {
		"on_submit": "design_integration.design_integration.delivery_status.sales_invoice_changed",
		"on_cancel": "design_integration.design_integration.delivery_status.sales_invoice_changed",
	},
	"Design Request": {
		"validate": "design_integration.design_integration.delivery_status.design_request_fill_from_sales_order",
		"on_update": "design_integration.design_integration.delivery_status.design_request_changed",
	},
	"Design Request Item": {
		"validate": "design_integration.design_integration.delivery_status.design_request_item_fill_from_sales_order",
		"on_update": "design_integration.design_integration.delivery_status.design_request_item_changed",
		"after_delete": "design_integration.design_integration.delivery_status.design_request_item_changed",
	},
	# "Sales Order": {
	# 	"on_submit": "design_integration.design_integration.doctype.design_request.design_request.on_sales_order_submit"
	# }
}

# Scheduler Events
scheduler_events = {
	"daily": [
		"design_integration.design_integration.doctype.design_request.design_request.check_overdue_items"
	]
}

# Fixtures
fixtures = [
	{
		"doctype": "Custom Field",
		"filters": [["module", "=", "Design Integration"]]
	},
    {
        "dt": "Print Format",
        "filters": [
            ["name", "=", "Design Request Item"]
        ]
    },
	{
        "doctype": "Dashboard",
        "filters": {
            "name": ["in", ["Design Request Dashboard"]]
        }
    },
	{
        "doctype": "Workspace",
        "filters": {
            "name": ["in", ["Design"]]
        }
    },
	{
        "doctype": "Dashboard Chart",
        "filters": {
            "name": ["in", ["Design Request Task By Status"]]
        }
    },
		{
        "doctype": "Number Card",
        "filters": {
            "name": ["in", ["Design Request Created –Last Month","Design Request Items Created – This Month"]]
        }
    }

]

# Permissions
permissions = [
	{
		"doctype": "Design Request",
		"role": "Design Manager",
		"permlevel": 0,
		"select": 1,
		"read": 1,
		"write": 1,
		"create": 1,
		"delete": 1,
		"submit": 1,
		"cancel": 1,
		"amend": 1,
		"print": 1,
		"email": 1,
		"report": 1,
		"import": 1,
		"export": 1,
		"share": 1,
		"set_user_permissions": 1
	},
	{
		"doctype": "Design Request",
		"role": "Design User",
		"permlevel": 0,
		"select": 1,
		"read": 1,
		"write": 1,
		"create": 1,
		"delete": 0,
		"submit": 0,
		"cancel": 0,
		"amend": 0,
		"print": 1,
		"email": 1,
		"report": 1,
		"import": 0,
		"export": 1,
		"share": 0,
		"set_user_permissions": 0
	},
	{
		"doctype": "Design Request",
		"role": "Project Manager",
		"permlevel": 0,
		"select": 1,
		"read": 1,
		"write": 1,
		"create": 1,
		"delete": 0,
		"submit": 0,
		"cancel": 0,
		"amend": 0,
		"print": 1,
		"email": 1,
		"report": 1,
		"import": 0,
		"export": 1,
		"share": 0,
		"set_user_permissions": 0
	},
	{
		"doctype": "Design Request",
		"role": "Project User",
		"permlevel": 0,
		"select": 1,
		"read": 1,
		"write": 0,
		"create": 0,
		"delete": 0,
		"submit": 0,
		"cancel": 0,
		"amend": 0,
		"print": 1,
		"email": 0,
		"report": 1,
		"import": 0,
		"export": 0,
		"share": 0,
		"set_user_permissions": 0
	},
	{
		"doctype": "Design Request Item",
		"role": "Design Manager",
		"permlevel": 0,
		"select": 1,
		"read": 1,
		"write": 1,
		"create": 1,
		"delete": 1,
		"submit": 1,
		"cancel": 1,
		"amend": 1,
		"print": 1,
		"email": 1,
		"report": 1,
		"import": 1,
		"export": 1,
		"share": 1,
		"set_user_permissions": 1
	},
	{
		"doctype": "Design Request Item",
		"role": "Design User",
		"permlevel": 0,
		"select": 1,
		"read": 1,
		"write": 1,
		"create": 1,
		"delete": 0,
		"submit": 0,
		"cancel": 0,
		"amend": 0,
		"print": 1,
		"email": 1,
		"report": 1,
		"import": 0,
		"export": 1,
		"share": 0,
		"set_user_permissions": 0
	},
	{
		"doctype": "Design Request Item",
		"role": "Project Manager",
		"permlevel": 0,
		"select": 1,
		"read": 1,
		"write": 1,
		"create": 1,
		"delete": 0,
		"submit": 0,
		"cancel": 0,
		"amend": 0,
		"print": 1,
		"email": 1,
		"report": 1,
		"import": 0,
		"export": 1,
		"share": 0,
		"set_user_permissions": 0
	},
	{
		"doctype": "Design Request Item",
		"role": "Project User",
		"permlevel": 0,
		"select": 1,
		"read": 1,
		"write": 0,
		"create": 0,
		"delete": 0,
		"submit": 0,
		"cancel": 0,
		"amend": 0,
		"print": 1,
		"email": 0,
		"report": 1,
		"import": 0,
		"export": 0,
		"share": 0,
		"set_user_permissions": 0
	}
]

# Add to apps screen
add_to_apps_screen = [
	{
		"name": "design_integration",
		"logo": "/assets/design_integration/images/design_integration.png",
		"title": "Design Integration",
		"route": "/app/design",
	}
]
