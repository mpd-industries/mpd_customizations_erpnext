// Desk entry for the Projects board (/boards). The dock opens desk routes, so
// this page embeds the Vue app, like Drive does. The iframe must be allowed to
// use the microphone for meeting recording.
frappe.pages["boards"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Projects"),
		single_column: true,
		hide_sidebar: true,
	});
	page.page_head.hide();
	const main = page.main.get(0);
	main.style.padding = "0";
	main.style.height = "calc(100vh - 48px)";
	main.style.overflow = "hidden";
	main.innerHTML =
		'<iframe src="/boards?embed=1" title="Projects" allow="microphone; screen-wake-lock" ' +
		'style="width:100%;height:100%;border:0;display:block;background:#fff"></iframe>';
};
