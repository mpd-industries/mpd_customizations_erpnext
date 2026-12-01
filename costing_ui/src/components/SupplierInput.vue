<script setup>
// A supplier picker: free typing with matches from desk's link search.
import { ref } from "vue";

const model = defineModel({ type: String, default: "" });
defineProps({ inputClass: { type: String, default: "" } });

const options = ref([]);
const id = `suppliers-${Math.random().toString(36).slice(2)}`;
let timer = null;

function search(txt) {
	clearTimeout(timer);
	timer = setTimeout(async () => {
		const res = await window.frappe.xcall("frappe.desk.search.search_link", {
			doctype: "Supplier",
			txt: txt || "",
			page_length: 10,
		});
		options.value = res || [];
	}, 200);
}
</script>

<template>
	<input
		v-model="model"
		:list="id"
		:class="inputClass"
		autocomplete="off"
		@focus="search(model)"
		@input="search($event.target.value)"
	/>
	<datalist :id="id">
		<option v-for="o in options" :key="o.value" :value="o.value">{{ o.description || o.label || "" }}</option>
	</datalist>
</template>
