"""Speed up the site's Client Scripts without changing what they do.

Replaces the code of a few Client Script records (they live in the database,
not in this app) with optimised versions kept in
design_integration/client_scripts/, and disables two duplicate scripts.

Safety:
- A script is only touched if its current code is EXACTLY the code this
  optimisation was written against (design_integration/client_scripts/original/).
  If someone edited it since, it is left alone and a message is printed.
- Saving the Client Script keeps the old code in its Version history, and the
  originals are also kept in client_scripts/original/ for rollback.
"""

import os

import frappe

SCRIPT_DIR = ("design_integration", "design_integration", "client_scripts")

# Client Script name -> file name (same name in client_scripts/ and client_scripts/original/)
REPLACE = {
    "Quote Rating + Discount": "quote_rating_discount.js",
    "Filters on item table in Quotation": "filters_on_item_table_in_quotation.js",
    "Update Design Request status when status changes in Design request Item": "update_design_request_status.js",
}

# Client Script name -> (original file, script that must have been updated first)
DISABLE = {
    # Duplicate of the base-price expression capture inside "Quote Rating + Discount"
    # (same function names + a second custom_base_price handler).
    "Base price breakup field": ("base_price_breakup_field.js", "Quote Rating + Discount"),
    # Registered on "Design Request Item" but handles "Design Request Item Child" rows,
    # duplicating the "dimension" script: every SO Detail change was fetched twice.
    "dimension item": ("dimension_item.js", None),
}


def execute():
    updated = set()

    for name, filename in REPLACE.items():
        status = _replace_script(name, filename)
        if status in ("updated", "already"):
            updated.add(name)
        _log(f"{name}: {status}")

    for name, (filename, requires) in DISABLE.items():
        if requires and requires not in updated:
            _log(f"{name}: kept enabled because '{requires}' was not updated")
            continue
        _log(f"{name}: {_disable_script(name, filename)}")


def _replace_script(name, filename):
    if not frappe.db.exists("Client Script", name):
        return "not found, skipped"

    doc = frappe.get_doc("Client Script", name)
    current = _normalise(doc.script)
    new_code = _read(filename)

    if current == _normalise(new_code):
        return "already"
    if current != _normalise(_read(os.path.join("original", filename))):
        return "skipped (code was changed after the backup this was written for)"

    doc.script = new_code
    doc.save(ignore_permissions=True)
    return "updated"


def _disable_script(name, filename):
    if not frappe.db.exists("Client Script", name):
        return "not found, skipped"

    doc = frappe.get_doc("Client Script", name)
    if not doc.enabled:
        return "already disabled"
    if _normalise(doc.script) != _normalise(_read(os.path.join("original", filename))):
        return "skipped (code was changed after the backup this was written for)"

    doc.enabled = 0
    doc.save(ignore_permissions=True)
    return "disabled"


def _read(relative_path):
    path = frappe.get_app_path(*SCRIPT_DIR, relative_path)
    with open(path, encoding="utf-8") as f:
        return f.read()


def _normalise(code):
    return (code or "").replace("\r\n", "\n").strip()


def _log(message):
    message = f"[design_integration] optimise_client_scripts - {message}"
    print(message)
    frappe.logger("design_integration").info(message)
