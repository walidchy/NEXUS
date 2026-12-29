import type { Message, Plan, Step } from '@/lib/types'

export const step = (id: string, more: Partial<Step> = {}): Step => ({
  id, tool: 'service.start', title: `Step ${id}`, needs: [], risk: 'low', scope_label: 'PostgreSQL', params: {}, fingerprint: `print-${id}`, decision: 'ask', reason: '',
  rememberable: true, spreads: '', within: '', allowed: false, state: 'pending', attempts: 0, summary: '', error: null, hint: null, evidence: [], undoable: false, started_at: null, finished_at: null, ...more,
})

export const plan = (steps: Step[], more: Partial<Plan> = {}): Plan => ({
  id: 'plan_1', conversation: 'chat_1', request: 'prepare Sentinel AI', language: 'en', origin: { channel: 'typed', by: 'grammar', automation: null },
  state: 'running', steps, unclear: [], reply: '', created_at: '2026-12-24T20:00:00Z', finished_at: null, ...more,
})

export const message = (id: string, more: Partial<Message> = {}): Message => ({
  id, conversation: 'chat_1', role: 'nexus', text: 'Done.', language: 'en', channel: 'typed', data: {}, created_at: '2026-12-24T20:00:00Z', ...more,
})
