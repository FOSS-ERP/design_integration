"""Close the guest "zoho_login" Server Script (record name "zoho_oauth").

Why:
- It was callable by anyone without logging in (allow_guest), had the Zoho
  client secret written in plain text, and was written to create a System User
  for ANY Zoho account that logged in through it.
- It is not how Zoho login works on this site: the login button uses the
  "zoho" Social Login Key (zoho_auth app, sign-ups set to Deny), which is not
  touched here.
- It could not run anyway: Server Scripts run in a sandbox where "import" and
  frappe.local.login_manager are not available, and no user was ever created
  by it.

What this does: disables the script and replaces its code with a note, so the
secret is no longer stored in it. Only applied if the code is exactly the
version found in the backup; otherwise it is left alone and a message is
printed.
"""

import hashlib

import frappe

NAME = "zoho_oauth"
ORIGINAL_SHA256 = "5e93bae7a4e628644f068c8de022ca6f4fef6789021671b06c52b573fe446c3d"
REPLACEMENT = (
    "# Disabled by design_integration patch v1_1.secure_zoho_login_server_script.\n"
    "# Zoho login on this site uses the 'zoho' Social Login Key (zoho_auth app).\n"
    "# This guest endpoint stored the client secret in plain text and could create\n"
    "# System Users for any Zoho account, so it was removed.\n"
    "frappe.throw('This endpoint is disabled. Please use the Login with Zoho button.')\n"
)


def execute():
    if not frappe.db.exists("Server Script", NAME):
        return _log("not found, skipped")

    doc = frappe.get_doc("Server Script", NAME)
    current = (doc.script or "").replace("\r\n", "\n").strip()

    if current == REPLACEMENT.strip():
        return _log("already secured")
    if hashlib.sha256(current.encode()).hexdigest() != ORIGINAL_SHA256:
        return _log("skipped (code was changed after the backup this was written for) - please review it manually")

    doc.script = REPLACEMENT
    doc.disabled = 1
    doc.save(ignore_permissions=True)
    _log("disabled and client secret removed from the script")


def _log(message):
    message = f"[design_integration] secure_zoho_login_server_script - {message}"
    print(message)
    frappe.logger("design_integration").info(message)
