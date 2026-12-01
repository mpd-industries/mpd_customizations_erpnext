const __ = (s, args) => (window.__ ? window.__(s, args) : s);
export { __ };

const inr = new Intl.NumberFormat("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const qtyFmt = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 2 });
const qtyFine = new Intl.NumberFormat("en-IN", { maximumFractionDigits: 4 });

export function money(v, { blank = "—" } = {}) {
	if (v === null || v === undefined || v === "" || Number.isNaN(Number(v))) return blank;
	return `₹${inr.format(Number(v))}`;
}

export function perKg(v) {
	return v === null || v === undefined ? "—" : `${money(v)}/kg`;
}

export function qty(v, uom = "") {
	if (v === null || v === undefined) return "—";
	return `${qtyFmt.format(Number(v))}${uom ? ` ${uom}` : ""}`;
}

export function fine(v) {
	return v === null || v === undefined ? "—" : qtyFine.format(Number(v));
}

export function pct(v, { sign = false, digits = 1 } = {}) {
	if (v === null || v === undefined || Number.isNaN(Number(v))) return "—";
	const n = Number(v);
	const s = `${Math.abs(n).toFixed(digits)}%`;
	if (!sign) return `${n < 0 ? "−" : ""}${s}`;
	return n > 0 ? `+${s}` : n < 0 ? `−${s}` : s;
}

export function delta(now, before) {
	if (!before || now === null || now === undefined) return null;
	return ((now - before) / before) * 100;
}

export function date(v) {
	if (!v) return "—";
	const d = new Date(String(v).replace(" ", "T"));
	if (Number.isNaN(d.getTime())) return v;
	return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}

export function ago(v) {
	if (!v) return "";
	const d = new Date(String(v).replace(" ", "T"));
	const days = Math.round((Date.now() - d.getTime()) / 86400000);
	if (days <= 0) return __("today");
	if (days === 1) return __("yesterday");
	if (days < 30) return __("{0} days ago", [days]);
	const months = Math.round(days / 30);
	if (months < 12) return months === 1 ? __("a month ago") : __("{0} months ago", [months]);
	return __("over a year ago");
}

export function daysUntil(v) {
	if (!v) return null;
	return Math.round((new Date(v).getTime() - Date.now()) / 86400000);
}
