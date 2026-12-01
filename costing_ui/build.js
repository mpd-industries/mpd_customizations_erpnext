// Builds the Costing Workbench island (`/app/costing`). See README.md.
import { buildIslands } from "@framework/ui/vite/island";

await buildIslands({
	app: "mpd_customizations",
	root: import.meta.dirname,
	subdir: "costing",
	entries: {
		"mpd_customizations.costing": "src/index.js",
	},
	production: process.argv.includes("--production"),
	watch: process.argv.includes("--watch"),
});
