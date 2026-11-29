import frappe

no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		path = frappe.request.path if frappe.request else "/boards"
		frappe.local.flags.redirect_location = "/login?redirect-to=" + path
		raise frappe.Redirect
	context.no_cache = 1
	context.csrf_token = frappe.sessions.get_csrf_token()
