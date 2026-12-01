import { reactive } from "vue";

// Every server call goes through desk's `frappe.xcall`, which carries the CSRF token
// and shows server errors the way the rest of desk does.
const BASE = "mpd_customizations.costing.api.workbench";

export function call(method, args = {}) {
	return window.frappe.xcall(`${BASE}.${method}`, args);
}

/** Loads `method` into a reactive `{ data, loading, error, reload, set }`. */

export function useResource(method, args = () => ({}), { immediate = true } = {}) {
	const state = reactive({ data: null, loading: false, error: null, reload, set });
	let seq = 0;
	async function reload() {
		const mine = ++seq;
		state.loading = true;
		state.error = null;
		try {
			const data = await call(method, args());
			if (mine === seq) state.data = data;
		} catch (e) {
			if (mine === seq) state.error = e?.message || String(e);
		} finally {
			if (mine === seq) state.loading = false;
		}
		return state.data;
	}
	function set(data) {
		seq++;
		state.data = data;
		state.loading = false;
	}
	if (immediate) reload();
	return state;
}

/** Routes inside the workbench page: go("rm", item) → /app/costing/rm/<item>. */
export function go(...parts) {
	window.frappe.set_route("costing", ...parts.filter((p) => p != null && p !== ""));
}

export function goNew(query = {}) {
	window.frappe.route_options = null;
	const qs = new URLSearchParams(Object.entries(query).filter(([, v]) => v)).toString();
	window.frappe.set_route(`/app/costing/new${qs ? `?${qs}` : ""}`);
}

export function openDoc(doctype, name) {
	window.frappe.set_route("Form", doctype, name);
}
