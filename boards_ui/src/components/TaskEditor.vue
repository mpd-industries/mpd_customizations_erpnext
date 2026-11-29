<script setup>
import { computed, ref } from 'vue'
import { call } from '../api.js'
import UserPicker from './UserPicker.vue'

const props = defineProps({
  task: Object, // null when creating
  project: String, // required when creating
  columns: Array,
  userNames: Object,
  projectNames: { type: Object, default: () => ({}) },
  defaultAssignees: { type: Array, default: () => [] },
})
const emit = defineEmits(['close', 'saved'])

const creating = computed(() => !props.task)
const subject = ref(props.task?.subject || '')
const due = ref(props.task?.exp_end_date || '')
const priority = ref(props.task?.priority || 'Medium')
const status = ref(props.task?.status || 'Open')
const assignees = ref([...(props.task?.assigned_to || props.defaultAssignees)])
const names = ref({ ...props.userNames })
const busy = ref(false)
const error = ref('')

const today = new Date().toLocaleDateString('en-CA') // local YYYY-MM-DD
const late = computed(() => due.value && due.value < today && status.value !== 'Completed')

function addUser(u) {
  names.value[u.name] = u.full_name || u.name
  if (!assignees.value.includes(u.name)) assignees.value.push(u.name)
}

function removeUser(u) {
  assignees.value = assignees.value.filter((x) => x !== u)
}

function same(a, b) {
  return a.length === b.length && a.every((x) => b.includes(x))
}

async function save() {
  error.value = ''
  busy.value = true
  try {
    let row
    if (creating.value) {
      if (!subject.value.trim()) throw new Error('Write what needs to be done.')
      row = await call('create_task', {
        project: props.project,
        subject: subject.value,
        assignees: assignees.value,
        exp_end_date: due.value || null,
        priority: priority.value,
      })
    } else {
      const t = props.task
      row = t
      if (due.value !== (t.exp_end_date || '') || priority.value !== t.priority || subject.value !== t.subject) {
        row = await call('update_task', { task: t.name, exp_end_date: due.value, priority: priority.value, subject: subject.value })
      }
      if (status.value !== row.status && !(status.value === 'Overdue')) {
        row = await call('set_task_status', { task: t.name, status: status.value })
      }
      if (!same(assignees.value, t.assigned_to)) {
        row = await call('set_task_assignees', { task: t.name, users: assignees.value })
      }
    }
    emit('saved', row, names.value)
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="fixed inset-0 z-50 flex items-start justify-center bg-black/30 p-4 pt-[10vh]" @click.self="emit('close')">
    <form class="w-full max-w-lg rounded-xl bg-white shadow-xl" @submit.prevent="save">
      <div class="flex items-center gap-2 border-b border-gray-100 px-5 py-3">
        <span class="text-sm font-medium text-gray-700">{{ creating ? 'New task' : task.name }}</span>
        <span v-if="!creating && projectNames[task.project]" class="text-xs text-gray-400">· {{ projectNames[task.project] }}</span>
        <span class="flex-1"></span>
        <a v-if="!creating" :href="`/desk/task/${task.name}`" target="_blank" class="text-xs text-gray-400 hover:text-gray-700">open in desk ↗</a>
      </div>

      <div class="space-y-4 px-5 py-4">
        <textarea
          v-model="subject"
          rows="2"
          :autofocus="creating"
          placeholder="What needs to be done?"
          class="w-full resize-none rounded-lg border border-gray-200 px-3 py-2 text-sm focus:border-gray-400 focus:outline-none"
        ></textarea>

        <div>
          <div class="mb-1.5 text-xs font-medium text-gray-500">Assigned to</div>
          <div class="mb-2 flex flex-wrap gap-2">
            <span
              v-for="u in assignees"
              :key="u"
              class="flex items-center gap-1 rounded-full bg-gray-100 py-1 pl-3 pr-2 text-sm text-gray-800"
            >
              {{ names[u] || u }}
              <button type="button" class="text-gray-400 hover:text-gray-700" @click="removeUser(u)">×</button>
            </span>
            <span v-if="!assignees.length" class="text-sm text-gray-400">Nobody yet</span>
          </div>
          <UserPicker placeholder="Assign someone…" :exclude="assignees" @pick="addUser" />
        </div>

        <div class="grid grid-cols-3 gap-3">
          <label class="text-xs font-medium text-gray-500">
            Due
            <input
              v-model="due"
              type="date"
              class="mt-1 w-full rounded-lg border px-2 py-1.5 text-sm text-gray-800"
              :class="late ? 'border-red-300 bg-red-50' : 'border-gray-200'"
            />
          </label>
          <label class="text-xs font-medium text-gray-500">
            Priority
            <select v-model="priority" class="mt-1 w-full rounded-lg border border-gray-200 px-2 py-1.5 text-sm text-gray-800">
              <option>Urgent</option><option>High</option><option>Medium</option><option>Low</option>
            </select>
          </label>
          <label v-if="!creating" class="text-xs font-medium text-gray-500">
            Status
            <select v-model="status" class="mt-1 w-full rounded-lg border border-gray-200 px-2 py-1.5 text-sm text-gray-800">
              <option v-for="c in columns" :key="c" :disabled="c === 'Overdue'">{{ c }}</option>
            </select>
          </label>
        </div>
        <p v-if="late" class="text-xs text-red-600">This date has passed — pick a new one so the task stops showing as overdue.</p>
        <p v-if="error" class="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{{ error }}</p>
      </div>

      <div class="flex justify-end gap-2 border-t border-gray-100 px-5 py-3">
        <button type="button" class="rounded-full px-4 py-2 text-sm text-gray-600 hover:bg-gray-100" @click="emit('close')">Cancel</button>
        <button type="submit" class="rounded-full bg-gray-900 px-5 py-2 text-sm font-medium text-white hover:bg-gray-700 disabled:opacity-50" :disabled="busy">
          {{ busy ? 'Saving…' : creating ? 'Create task' : 'Save' }}
        </button>
      </div>
    </form>
  </div>
</template>
