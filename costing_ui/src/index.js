import { mountVueIsland } from "@framework/ui/island";

import App from "./App.vue";

// Desk mounts this on the Frappe UI page `costing` (/app/costing/...), passing the
// sub-route as `route` and the query string as `query`.
export const mount = (el, context) => mountVueIsland(el, { ...context, component: App });
