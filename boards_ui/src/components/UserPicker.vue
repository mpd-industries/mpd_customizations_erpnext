<script setup>
import { ref } from 'vue'
import { call } from '../api.js'

defineProps({ placeholder: { type: String, default: 'Add someone…' }, exclude: { type: Array, default: () => [] } })
const emit = defineEmits(['pick'])

const q = ref('')
const results = ref([])
let timer = null

function search() {
  clearTimeout(timer)
  timer = setTimeout(async () => {
    results.value = q.value.trim() ? await call('search_users', { txt: q.value.trim() }) : []
  }, 200)
}

function pick(u) {
  q.value = ''
  results.value = []
  emit('pick', u)
}
</script>

<template>
  <div class="relative">
    <input
      v-model="q"
      :placeholder="placeholder"
      class="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm focus:border-gray-400 focus:outline-none"
      @input="search"
      @keydown.esc="results = []"
    />
    <div v-if="results.length" class="absolute z-20 mt-1 w-full rounded-lg border border-gray-200 bg-white shadow">
      <button
        v-for="u in results.filter((r) => !exclude.includes(r.name))"
        :key="u.name"
        class="block w-full px-3 py-2 text-left text-sm hover:bg-gray-50"
        @click="pick(u)"
      >
        {{ u.full_name || u.name }} <span class="text-gray-400">{{ u.name }}</span>
      </button>
    </div>
  </div>
</template>
