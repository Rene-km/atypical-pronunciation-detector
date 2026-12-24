import { apiFetch } from '@/lib/api'

export type PhraseResponse = {
  phrases: {
    id: number
    phrase: string
    module: number // 1 = easy, 2 = medium, 3 = hard
    audio: string
    completed: boolean
  }[]
  score_easy: number
  score_medium: number
  score_hard: number
}

export const answerPost = (id: number, audio: string) =>
  apiFetch<{ id: number }>('/answers/', {
    method: 'POST',
    body: JSON.stringify({ question: id, audio_base64: audio }),
  })

export type AnswerResult = {
  status: 'pending' | 'processing' | 'done' | 'failed'
  learner_transcript?: string
  overall_score?: number
  extra_words?: string[]
  comparison_results?: { native_word: string; learner_word: string; similarity: number }[]
  error?: string
}

export const getAnswer = (id: number) => apiFetch<AnswerResult>(`/answers/${id}/`)

export const updateProgress = (id: number) =>
  apiFetch('/update_progress/', {
    method: 'POST',
    body: JSON.stringify({ phrase_id: id }),
  })

export const getPhrases = () => apiFetch<PhraseResponse>('/get_progress/')

export const getPhrase = (id: number) =>
  apiFetch<{ id: number; phrase: string; module: number; audio: string }>(`/phrases/${id}/`)

export const getUser = () => apiFetch<{ id: number; name: string; email: string }>('/user/')
