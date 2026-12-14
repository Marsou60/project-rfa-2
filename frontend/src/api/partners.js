import { api } from './client'

export const NOTE_TYPES = [
  { id: 'rendez-vous', label: 'Rendez-vous' },
  { id: 'appel', label: 'Appel' },
  { id: 'negociation', label: 'Négociation' },
  { id: 'litige', label: 'Litige' },
  { id: 'info', label: 'Info' },
]

export const getPartnerNotesAccess = async () => {
  const response = await api.get('/partners/access')
  return response.data
}

export const listPartners = async () => {
  const response = await api.get('/partners')
  return response.data
}

export const getPartner = async (key) => {
  const response = await api.get(`/partners/${encodeURIComponent(key)}`)
  return response.data
}

export const createPartner = async (payload) => {
  const response = await api.post('/partners', payload)
  return response.data
}

export const searchPartnerNotes = async (params) => {
  const response = await api.get('/partners/notes', { params })
  return response.data
}

export const listPartnerFollowUps = async () => {
  const response = await api.get('/partners/follow-ups')
  return response.data
}

export const createPartnerNote = async (key, payload) => {
  const response = await api.post(`/partners/${encodeURIComponent(key)}/notes`, payload)
  return response.data
}

export const updatePartnerNote = async (noteId, payload) => {
  const response = await api.patch(`/partners/notes/${noteId}`, payload)
  return response.data
}

export const deletePartnerNote = async (noteId) => {
  const response = await api.delete(`/partners/notes/${noteId}`)
  return response.data
}

export const uploadPartnerNoteAttachment = async (noteId, file) => {
  const formData = new FormData()
  formData.append('file', file)
  const response = await api.post(`/partners/notes/${noteId}/attachment`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
  return response.data
}
