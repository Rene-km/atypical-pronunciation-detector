import { API_URL, apiFetch } from '@/lib/api'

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

function blobToBase64(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onerror = reject
    reader.onload = () => resolve(String(reader.result).split(',')[1].replace(/\s+/g, ''))
    reader.readAsDataURL(blob)
  })
}

type PresignedUpload = { url: string; fields: Record<string, string>; key: string }

/**
 * Submit a recorded WAV. When the API is backed by S3 the audio goes straight
 * to the bucket with a presigned POST (it never passes through the API);
 * otherwise (local development) it is sent as base64 in the JSON body.
 */
export async function submitRecording(phraseId: number, wav: Blob): Promise<{ id: number }> {
  const presign = await fetch(`${API_URL}/answers/upload-url/`, { method: 'POST', credentials: 'include' })
  if (presign.status === 501) {
    return answerPost(phraseId, await blobToBase64(wav))
  }
  if (!presign.ok) throw new Error(`Could not start upload (${presign.status})`)

  const { url, fields, key } = (await presign.json()) as PresignedUpload
  const form = new FormData()
  Object.entries(fields).forEach(([name, value]) => form.append(name, value))
  form.append('file', wav) // S3 requires the file to be the last field

  const upload = await fetch(url, { method: 'POST', body: form })
  if (!upload.ok) throw new Error(`Upload failed (${upload.status})`)

  return apiFetch<{ id: number }>('/answers/', {
    method: 'POST',
    body: JSON.stringify({ question: phraseId, audio_key: key }),
  })
}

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
