<script setup>
import { computed, ref } from 'vue'
import { call } from '../api.js'
import UserPicker from './UserPicker.vue'

const props = defineProps({
  columns: Array,
  tasks: Array,
  userNames: Object,
  projectNames: { type: Object, default: () => ({}) },
  showProject: Boolean,
  canAdd: Boolean,
})
const emit = defineEmits(['open', 'updated', 'add', 'error'])

const dragging = ref(null)
const dropCol = ref(null)
const reschedule = ref(null) // { task, status, date }
const assigning = ref(null) // task name whose assignee popover is open
const popPos = ref({ top: 0, left: 0 })

// Columns scroll, so the popover is teleported to <body> and placed from the
// clicked avatars' screen position (flipping up near the bottom edge).
function toggleAssign(t, event) {
  if (assigning.value === t.name) {
    assigning.value = null
    return
  }
  const r = event.currentTarget.getBoundingClientRect()
  const width = 256
  const below = window.innerHeight - r.bottom > 280
  popPos.value = {
    left: Math.max(8, Math.min(r.right - width, window.innerWidth - width - 8)),
    ...(below ? { top: r.bottom + 4 } : { bottom: window.innerHeight - r.top + 4 }),
  }
  assigning.value = t.name
}
const assigningTask = computed(() => props.tasks.find((t) => t.name === assigning.value) || null)
const savingAssign = ref(false)

async function setAssignees(task, users, names = {}) {
  savingAssign.value = true
  try {
    const row = await call('set_task_assignees', { task: task.name, users })
    emit('updated', row, names)
  } catch (e) {
    emit('error', e.message)
  } finally {
    savingAssign.value = false
  }
}

function addAssignee(task, u) {
  setAssignees(task, [...task.assigned_to, u.name], { [u.name]: u.full_name || u.name })
}

function removeAssignee(task, u) {
  setAssignees(task, task.assigned_to.filter((x) => x !== u))
}

const today = new Date().toLocaleDateString('en-CA')
const isLate = (t) => t.exp_end_date && t.status !== 'Completed' && t.exp_end_date < today

const grouped = computed(() =>
  props.columns.map((status) => ({ status, tasks: props.tasks.filter((t) => t.status === status) })),
)

const priorityDot = { Urgent: 'bg-red-500', High: 'bg-orange-400', Medium: 'bg-blue-400', Low: 'bg-gray-300' }
const colTone = {
  Overdue: 'bg-red-50',
  Completed: 'bg-green-50/60',
}

function initials(user) {
  const name = props.userNames?.[user] || user
  return name
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0].toUpperCase())
    .join('')
}

function fmtDate(d) {
  return d ? new Date(d).toLocaleDateString('en-IN', { day: '2-digit', month: 'short' }) : ''
}

function daysLate(t) {
  return Math.round((new Date(today) - new Date(t.exp_end_date)) / 86400000)
}

async function move(task, status, dueDate = null) {
  const previous = task.status
  task.status = status // optimistic
  try {
    const row = await call('set_task_status', { task: task.name, status, due_date: dueDate })
    emit('updated', row)
  } catch (e) {
    task.status = previous
    emit('error', e.message)
  }
}

function onDrop(status) {
  const task = dragging.value
  dragging.value = null
  dropCol.value = null
  if (!task || task.status === status || status === 'Overdue') return
  // Moving a late task back into play without a new date would just bounce
  // it back to Overdue at the next daily run, so ask for one.
  if (status !== 'Completed' && isLate(task)) {
    const next = new Date()
    next.setDate(next.getDate() + 3)
    reschedule.value = { task, status, date: next.toLocaleDateString('en-CA') }
    return
  }
  move(task, status)
}

function confirmReschedule() {
  const { task, status, date } = reschedule.value
  reschedule.value = null
  move(task, status, date)
}
</script>

<template>
  <div class="flex min-w-0 flex-1 gap-4 overflow-x-auto p-6">
    <section
      v-for="col in grouped"
      :key="col.status"
      class="flex w-72 shrink-0 flex-col rounded-xl transition"
      :class="[colTone[col.status] || 'bg-gray-100', dropCol === col.status ? 'ring-2 ring-gray-400' : '']"
      @dragover.prevent="col.status !== 'Overdue' && (dropCol = col.status)"
      @dragleave="dropCol === col.status && (dropCol = null)"
      @drop.prevent="onDrop(col.status)"
    >
      <div class="flex items-center justify-between px-3 py-2.5">
        <span class="text-sm font-medium" :class="col.status === 'Overdue' ? 'text-red-700' : 'text-gray-700'">
          {{ col.status }}
        </span>
        <span class="flex items-center gap-2">
          <span class="text-xs text-gray-500">{{ col.tasks.length }}</span>
          <button
            v-if="canAdd && col.status === 'Open'"
            class="rounded px-1.5 text-base leading-none text-gray-500 hover:bg-white hover:text-gray-900"
            title="Add task"
            @click="emit('add')"
          >
            +
          </button>
        </span>
      </div>
      <p v-if="col.status === 'Overdue' && !col.tasks.length" class="px-3 pb-3 text-xs text-gray-400">Nothing overdue 🎉</p>
      <div class="flex min-h-[4rem] flex-1 flex-col gap-2 overflow-y-auto px-2 pb-2">
        <div
          v-for="t in col.tasks"
          :key="t.name"
          role="button"
          tabindex="0"
          draggable="true"
          class="relative cursor-grab rounded-lg border bg-white p-3 text-left text-sm shadow-sm hover:border-gray-400 focus:outline-none focus:ring-2 focus:ring-gray-300 active:cursor-grabbing"
          :class="[isLate(t) ? 'border-red-200' : 'border-gray-200', dragging?.name === t.name ? 'opacity-40' : '']"
          @click="emit('open', t)"
          @keydown.enter.self="emit('open', t)"
          @dragstart="dragging = t"
          @dragend="dragging = null"
        >
          <div v-if="showProject && projectNames[t.project]" class="mb-1 truncate text-[11px] text-gray-400">
            {{ projectNames[t.project] }}
          </div>
          <div class="text-gray-900">{{ t.subject }}</div>
          <div class="mt-2 flex items-center gap-2 text-xs text-gray-500">
            <span class="h-2 w-2 shrink-0 rounded-full" :class="priorityDot[t.priority] || 'bg-gray-300'" :title="t.priority"></span>
            <span v-if="t.exp_end_date" :class="isLate(t) ? 'font-medium text-red-600' : ''">
              {{ fmtDate(t.exp_end_date) }}<template v-if="isLate(t)"> · {{ daysLate(t) }}d late</template>
            </span>
            <span class="flex-1"></span>
            <!-- Click the avatars to change who it's assigned to, right here on the card -->
            <span
              role="button"
              class="flex items-center -space-x-1 rounded-full p-0.5 hover:bg-gray-100"
              title="Change assignees"
              @click.stop="toggleAssign(t, $event)"
            >
              <span
                v-for="u in t.assigned_to.slice(0, 3)"
                :key="u"
                :title="userNames[u] || u"
                class="flex h-6 w-6 items-center justify-center rounded-full bg-gray-200 text-[10px] font-medium text-gray-700 ring-2 ring-white"
              >
                {{ initials(u) }}
              </span>
              <span v-if="t.assigned_to.length > 3" class="flex h-6 w-6 items-center justify-center rounded-full bg-gray-100 text-[10px] text-gray-600 ring-2 ring-white">
                +{{ t.assigned_to.length - 3 }}
              </span>
              <span v-if="!t.assigned_to.length" class="rounded-full border border-dashed border-gray-300 px-2 py-0.5 text-[10px] text-gray-400">
                + assign
              </span>
            </span>
          </div>

        </div>
      </div>
    </section>

    <Teleport to="body">
      <div v-if="assigningTask" class="fixed inset-0 z-[60]" @click="assigning = null">
        <div
          class="fixed w-64 rounded-lg border border-gray-200 bg-white p-3 shadow-lg"
          :style="{ left: popPos.left + 'px', top: popPos.top != null ? popPos.top + 'px' : 'auto', bottom: popPos.bottom != null ? popPos.bottom + 'px' : 'auto' }"
          @click.stop
        >
          <div class="mb-1 truncate text-xs text-gray-400">{{ assigningTask.subject }}</div>
          <div class="mb-2 flex items-center justify-between text-xs font-medium text-gray-500">
            Assigned to
            <span v-if="savingAssign" class="font-normal text-gray-400">Saving…</span>
            <button v-else class="text-gray-400 hover:text-gray-700" @click="assigning = null">Done</button>
          </div>
          <ul class="mb-2 space-y-1">
            <li v-for="u in assigningTask.assigned_to" :key="u" class="flex items-center gap-2 text-sm">
              <span class="flex h-5 w-5 items-center justify-center rounded-full bg-gray-200 text-[9px] font-medium text-gray-700">{{ initials(u) }}</span>
              <span class="flex-1 truncate text-gray-800">{{ userNames[u] || u }}</span>
              <button class="text-gray-400 hover:text-red-600" title="Unassign" @click="removeAssignee(assigningTask, u)">×</button>
            </li>
            <li v-if="!assigningTask.assigned_to.length" class="text-sm text-gray-400">Nobody yet</li>
          </ul>
          <UserPicker placeholder="Assign someone…" :exclude="assigningTask.assigned_to" @pick="(u) => addAssignee(assigningTask, u)" />
        </div>
      </div>
    </Teleport>

    <div v-if="reschedule" class="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4" @click.self="reschedule = null">
      <form class="w-full max-w-sm rounded-xl bg-white p-5 shadow-xl" @submit.prevent="confirmReschedule">
        <div class="text-sm font-medium text-gray-900">New due date</div>
        <p class="mt-1 text-sm text-gray-600">
          “{{ reschedule.task.subject }}” was due {{ fmtDate(reschedule.task.exp_end_date) }}. When should it be done now?
        </p>
        <input v-model="reschedule.date" type="date" required :min="today" class="mt-3 w-full rounded-lg border border-gray-200 px-3 py-2 text-sm" />
        <div class="mt-4 flex justify-end gap-2">
          <button type="button" class="rounded-full px-4 py-2 text-sm text-gray-600 hover:bg-gray-100" @click="reschedule = null">Cancel</button>
          <button class="rounded-full bg-gray-900 px-5 py-2 text-sm font-medium text-white hover:bg-gray-700">Move to {{ reschedule.status }}</button>
        </div>
      </form>
    </div>
  </div>
</template>
