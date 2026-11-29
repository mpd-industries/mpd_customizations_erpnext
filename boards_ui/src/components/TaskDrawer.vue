<script setup>
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { marked } from 'marked'
import DOMPurify from 'dompurify'
import { call } from '../api.js'
import UserPicker from './UserPicker.vue'

// Jira-style task view: context + comments on the left, fields on the right.
// Every field saves on change; the board is told via `updated`.
const props = defineProps({ name: String, columns: Array })
const emit = defineEmits(['close', 'updated', 'open'])

const t = ref(null)
const error = ref('')
const saving = ref('')
const editingDesc = ref(false)
const descDraft = ref('')
const subject = ref('')
const comment = ref('')
const posting = ref(false)
const showSystem = ref(false)

const today = new Date().toLocaleDateString('en-CA')
const late = computed(() => t.value?.exp_end_date && t.value.status !== 'Completed' && t.value.exp_end_date < today)

const safe = (html) => DOMPurify.sanitize(html, { ADD_ATTR: ['target'] })
const descriptionHtml = computed(() => {
  if (!t.value) return ''
  if (t.value.md_description) return safe(marked.parse(t.value.md_description, { breaks: true }))
  return safe(t.value.html_description || '')
})

const activity = computed(() =>
  (t.value?.comments || []).filter((c) => showSystem.value || c.comment_type === 'Comment'),
)
const systemCount = computed(() => (t.value?.comments || []).filter((c) => c.comment_type !== 'Comment').length)

function nameOf(u) {
  return t.value?.user_names?.[u] || u
}

function initials(u) {
  return nameOf(u)
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0].toUpperCase())
    .join('')
}

function when(d) {
  const date = new Date(String(d).replace(' ', 'T'))
  return date.toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit', hour12: true })
}

function fmtDate(d) {
  return d ? new Date(d).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : ''
}

function systemText(c) {
  const text = (c.content || '').replace(/<[^>]+>/g, '')
  return `${nameOf(c.owner)} ${text.charAt(0).toLowerCase()}${text.slice(1)}`
}

async function load() {
  try {
    t.value = await call('get_task_detail', { task: props.name })
    subject.value = t.value.subject
    error.value = ''
  } catch (e) {
    error.value = e.message
  }
}

// Apply a server call that returns the task row (or full detail) and refresh.
async function apply(label, fn) {
  saving.value = label
  error.value = ''
  try {
    const row = await fn()
    if (row && row.comments) t.value = row
    else await load()
    emit('updated', strip(t.value), t.value.user_names)
  } catch (e) {
    error.value = e.message
  } finally {
    saving.value = ''
  }
}

function strip(d) {
  const { name, subject, status, priority, exp_end_date, assigned_to, parent_task, project, modified } = d
  return { name, subject, status, priority, exp_end_date, assigned_to, parent_task, project, modified }
}

const setStatus = (status) => apply('status', () => call('set_task_status', { task: props.name, status }))
const setDue = (date) => apply('due', () => call('update_task', { task: props.name, exp_end_date: date }))
const setPriority = (priority) => apply('priority', () => call('update_task', { task: props.name, priority }))
function saveSubject() {
  const s = subject.value.trim()
  if (s && s !== t.value.subject) apply('subject', () => call('update_task', { task: props.name, subject: s }))
}
function addAssignee(u) {
  t.value.user_names[u.name] = u.full_name || u.name
  apply('assign', () => call('set_task_assignees', { task: props.name, users: [...t.value.assigned_to, u.name] }))
}
function removeAssignee(u) {
  apply('assign', () => call('set_task_assignees', { task: props.name, users: t.value.assigned_to.filter((x) => x !== u) }))
}
function startEditDesc() {
  descDraft.value = t.value.md_description || (t.value.html_description || '').replace(/<[^>]+>/g, '')
  editingDesc.value = true
}
async function saveDesc() {
  await apply('description', () => call('set_task_description', { task: props.name, md_description: descDraft.value }))
  if (!error.value) editingDesc.value = false
}
async function postComment() {
  if (!comment.value.trim()) return
  posting.value = true
  try {
    t.value = await call('add_task_comment', { task: props.name, content: comment.value })
    comment.value = ''
  } catch (e) {
    error.value = e.message
  } finally {
    posting.value = false
  }
}

function onKey(e) {
  if (e.key === 'Escape' && !editingDesc.value) emit('close')
}
onMounted(() => {
  load()
  window.addEventListener('keydown', onKey)
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKey))

const statusTone = {
  Overdue: 'bg-red-100 text-red-800',
  Open: 'bg-gray-100 text-gray-800',
  Working: 'bg-blue-100 text-blue-800',
  'Pending Review': 'bg-purple-100 text-purple-800',
  Completed: 'bg-green-100 text-green-800',
}
</script>

<template>
  <div class="fixed inset-0 z-50 flex justify-end bg-black/20" @click.self="emit('close')">
    <div class="flex h-full w-full max-w-4xl flex-col bg-white shadow-2xl">
      <!-- Header -->
      <div class="flex items-center gap-2 border-b border-gray-200 px-6 py-3 text-sm">
        <span v-if="t?.project_name" class="text-gray-500">{{ t.project_name }}</span>
        <span v-if="t?.parent_task" class="text-gray-400">
          /
          <button class="hover:text-gray-800 hover:underline" @click="emit('open', t.parent_task)">{{ t.parent_subject || t.parent_task }}</button>
        </span>
        <span class="text-gray-400">/ {{ name }}</span>
        <span v-if="saving" class="ml-2 text-xs text-gray-400">Saving…</span>
        <span class="flex-1"></span>
        <a :href="`/desk/task/${name}`" target="_blank" class="rounded px-2 py-1 text-xs text-gray-500 hover:bg-gray-100">Open in desk ↗</a>
        <button class="rounded p-1 text-gray-400 hover:bg-gray-100 hover:text-gray-700" title="Close (Esc)" @click="emit('close')">✕</button>
      </div>

      <p v-if="error" class="bg-red-50 px-6 py-2 text-sm text-red-700">{{ error }}</p>
      <div v-if="!t" class="p-6 text-sm text-gray-500">{{ error ? '' : 'Loading…' }}</div>

      <div v-else class="flex min-h-0 flex-1">
        <!-- Main: context + conversation -->
        <div class="min-w-0 flex-1 overflow-y-auto px-6 py-5">
          <textarea
            v-model="subject"
            rows="1"
            :readonly="!t.can_write"
            class="w-full resize-none border-0 p-0 text-xl font-semibold text-gray-900 focus:outline-none focus:ring-0"
            @blur="saveSubject"
            @keydown.enter.prevent="$event.target.blur()"
          ></textarea>

          <section class="mt-5">
            <div class="mb-2 flex items-center justify-between">
              <h3 class="text-xs font-medium uppercase tracking-wide text-gray-500">Description</h3>
              <button v-if="t.can_write && !editingDesc" class="text-xs text-gray-500 hover:text-gray-900" @click="startEditDesc">Edit</button>
            </div>
            <div v-if="editingDesc">
              <textarea
                v-model="descDraft"
                rows="12"
                class="w-full rounded-lg border border-gray-300 p-3 font-mono text-sm focus:border-gray-500 focus:outline-none"
                placeholder="Markdown supported: ## Objective, - [ ] checklist, **bold**…"
              ></textarea>
              <div class="mt-2 flex gap-2">
                <button class="rounded-full bg-gray-900 px-4 py-1.5 text-sm text-white hover:bg-gray-700" @click="saveDesc">Save</button>
                <button class="rounded-full px-4 py-1.5 text-sm text-gray-600 hover:bg-gray-100" @click="editingDesc = false">Cancel</button>
              </div>
            </div>
            <div v-else-if="descriptionHtml" class="task-prose text-sm text-gray-800" v-html="descriptionHtml"></div>
            <p v-else class="text-sm text-gray-400">No description.</p>
          </section>

          <section v-if="t.subtasks.length" class="mt-6">
            <h3 class="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">
              Subtasks ({{ t.subtasks.filter((s) => s.status === 'Completed').length }}/{{ t.subtasks.length }})
            </h3>
            <ul class="divide-y divide-gray-100 rounded-lg border border-gray-200">
              <li v-for="s in t.subtasks" :key="s.name">
                <button class="flex w-full items-center gap-3 px-3 py-2 text-left text-sm hover:bg-gray-50" @click="emit('open', s.name)">
                  <span class="rounded px-1.5 py-0.5 text-[11px]" :class="statusTone[s.status] || 'bg-gray-100 text-gray-600'">{{ s.status }}</span>
                  <span class="min-w-0 flex-1 truncate" :class="s.status === 'Completed' ? 'text-gray-400 line-through' : 'text-gray-900'">{{ s.subject }}</span>
                  <span v-for="u in s.assigned_to.slice(0, 2)" :key="u" :title="nameOf(u)" class="flex h-5 w-5 items-center justify-center rounded-full bg-gray-200 text-[9px] font-medium text-gray-700">{{ initials(u) }}</span>
                </button>
              </li>
            </ul>
          </section>

          <section v-if="t.files.length" class="mt-6">
            <h3 class="mb-2 text-xs font-medium uppercase tracking-wide text-gray-500">Files</h3>
            <div class="flex flex-wrap gap-2">
              <a v-for="f in t.files" :key="f.name" :href="f.file_url" target="_blank" class="rounded-lg border border-gray-200 px-3 py-1.5 text-sm text-gray-700 hover:border-gray-400">
                📎 {{ f.file_name }}
              </a>
            </div>
          </section>

          <section class="mt-8">
            <div class="mb-3 flex items-center justify-between">
              <h3 class="text-xs font-medium uppercase tracking-wide text-gray-500">Comments</h3>
              <label v-if="systemCount" class="flex items-center gap-1.5 text-xs text-gray-500">
                <input v-model="showSystem" type="checkbox" class="rounded" /> Show history ({{ systemCount }})
              </label>
            </div>

            <div class="flex gap-3">
              <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gray-900 text-xs font-medium text-white">+</span>
              <div class="flex-1">
                <textarea
                  v-model="comment"
                  rows="2"
                  placeholder="Add a comment…  (Ctrl+Enter to post)"
                  class="w-full rounded-lg border border-gray-200 px-3 py-2 text-sm focus:border-gray-400 focus:outline-none"
                  @keydown.ctrl.enter="postComment"
                  @keydown.meta.enter="postComment"
                ></textarea>
                <button
                  v-if="comment.trim()"
                  class="mt-1 rounded-full bg-gray-900 px-4 py-1.5 text-sm text-white hover:bg-gray-700 disabled:opacity-50"
                  :disabled="posting"
                  @click="postComment"
                >
                  {{ posting ? 'Posting…' : 'Comment' }}
                </button>
              </div>
            </div>

            <ul class="mt-4 space-y-4">
              <li v-for="c in [...activity].reverse()" :key="c.name" class="flex gap-3">
                <template v-if="c.comment_type === 'Comment'">
                  <span class="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gray-200 text-xs font-medium text-gray-700">{{ initials(c.owner) }}</span>
                  <div class="min-w-0 flex-1">
                    <div class="text-xs text-gray-500">
                      <span class="font-medium text-gray-800">{{ nameOf(c.owner) }}</span> · {{ when(c.creation) }}
                      <span v-if="(c.content || '').startsWith('[Meeting Update')" class="ml-1 rounded bg-amber-50 px-1.5 text-[10px] text-amber-700">from meeting</span>
                    </div>
                    <div class="task-prose mt-1 text-sm text-gray-800" v-html="safe(c.content || '')"></div>
                  </div>
                </template>
                <div v-else class="pl-11 text-xs text-gray-400">{{ systemText(c) }} · {{ when(c.creation) }}</div>
              </li>
              <li v-if="!activity.length" class="pl-11 text-sm text-gray-400">No comments yet.</li>
            </ul>
          </section>
        </div>

        <!-- Details -->
        <aside class="w-72 shrink-0 space-y-5 overflow-y-auto border-l border-gray-200 bg-gray-50/60 px-5 py-5 text-sm">
          <div>
            <div class="mb-1 text-xs font-medium text-gray-500">Status</div>
            <select
              :value="t.status"
              :disabled="!t.can_write"
              class="w-full rounded-lg border-0 px-3 py-2 text-sm font-medium"
              :class="statusTone[t.status] || 'bg-gray-100'"
              @change="setStatus($event.target.value)"
            >
              <option v-for="c in columns" :key="c" :value="c" :disabled="c === 'Overdue'">{{ c }}</option>
            </select>
          </div>

          <div>
            <div class="mb-1 text-xs font-medium text-gray-500">Assignees</div>
            <ul class="mb-2 space-y-1">
              <li v-for="u in t.assigned_to" :key="u" class="group flex items-center gap-2">
                <span class="flex h-6 w-6 items-center justify-center rounded-full bg-gray-200 text-[10px] font-medium text-gray-700">{{ initials(u) }}</span>
                <span class="flex-1 truncate text-gray-800">{{ nameOf(u) }}</span>
                <button v-if="t.can_write" class="text-gray-300 hover:text-red-600 group-hover:text-gray-500" title="Unassign" @click="removeAssignee(u)">×</button>
              </li>
              <li v-if="!t.assigned_to.length" class="text-gray-400">Unassigned</li>
            </ul>
            <UserPicker v-if="t.can_write" placeholder="Assign…" :exclude="t.assigned_to" @pick="addAssignee" />
            <p v-if="t.suggested_assignee && !t.assigned_to.includes(t.suggested_assignee)" class="mt-1.5 text-xs text-gray-500">
              AI suggested
              <button class="underline hover:text-gray-900" @click="addAssignee({ name: t.suggested_assignee, full_name: nameOf(t.suggested_assignee) })">
                {{ nameOf(t.suggested_assignee) }}
              </button>
            </p>
          </div>

          <div>
            <div class="mb-1 text-xs font-medium text-gray-500">Due date</div>
            <input
              type="date"
              :value="t.exp_end_date || ''"
              :disabled="!t.can_write"
              class="w-full rounded-lg border px-3 py-1.5 text-sm"
              :class="late ? 'border-red-300 bg-red-50 text-red-700' : 'border-gray-200 bg-white'"
              @change="setDue($event.target.value)"
            />
            <p v-if="late" class="mt-1 text-xs text-red-600">Late — set a new date to clear Overdue.</p>
          </div>

          <div>
            <div class="mb-1 text-xs font-medium text-gray-500">Priority</div>
            <select :value="t.priority" :disabled="!t.can_write" class="w-full rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-sm" @change="setPriority($event.target.value)">
              <option>Urgent</option><option>High</option><option>Medium</option><option>Low</option>
            </select>
          </div>

          <div class="space-y-1 border-t border-gray-200 pt-4 text-xs text-gray-500">
            <div>Created by <span class="text-gray-700">{{ nameOf(t.owner) }}</span></div>
            <div>{{ fmtDate(t.creation) }}</div>
            <div v-if="t.completed_on">Completed {{ fmtDate(t.completed_on) }}</div>
            <div v-if="t.meeting_updates">Updated in {{ t.meeting_updates }} meeting{{ t.meeting_updates === 1 ? '' : 's' }}</div>
          </div>
        </aside>
      </div>
    </div>
  </div>
</template>

<style>
.task-prose h1, .task-prose h2, .task-prose h3 { font-weight: 600; margin: 1em 0 0.4em; }
.task-prose h1 { font-size: 1.1rem; }
.task-prose h2 { font-size: 1rem; }
.task-prose h3 { font-size: 0.9rem; }
.task-prose p { margin: 0.4em 0; line-height: 1.6; }
.task-prose ul { list-style: disc; padding-left: 1.4em; margin: 0.4em 0; }
.task-prose ol { list-style: decimal; padding-left: 1.4em; margin: 0.4em 0; }
.task-prose li { margin: 0.15em 0; }
.task-prose a { color: #2563eb; text-decoration: underline; }
.task-prose code { background: #f3f4f6; padding: 0 0.3em; border-radius: 4px; font-size: 0.85em; }
.task-prose pre { background: #f3f4f6; padding: 0.75em; border-radius: 8px; overflow-x: auto; }
.task-prose table { border-collapse: collapse; margin: 0.5em 0; }
.task-prose td, .task-prose th { border: 1px solid #e5e7eb; padding: 0.3em 0.6em; }
.task-prose input[type='checkbox'] { margin-right: 0.4em; }
</style>
