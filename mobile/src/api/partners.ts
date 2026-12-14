import { api } from './client';

export type PartnerFigures = {
  ca?: number | null;
  ca_year?: number | null;
  ca_source?: string | null;
  rfa?: number | null;
  rfa_source?: string | null;
};

export type PartnerParty = {
  id: number;
  key: string;
  name: string;
  kind: 'supplier' | 'partner' | string;
  note_count?: number;
  open_follow_ups?: number;
  figures?: PartnerFigures | null;
};

export type PartnerNote = {
  id: number;
  party_key: string;
  party_name: string;
  noted_on?: string | null;
  author_user_id: number;
  author_name: string;
  note_type: string;
  note_type_label: string;
  body: string;
  attachment_url?: string | null;
  attachment_name?: string | null;
  follow_up_on?: string | null;
  follow_up_done?: boolean;
  follow_up_due?: boolean;
  code_unions?: string[];
};

export const NOTE_TYPES = [
  { id: 'rendez-vous', label: 'Rendez-vous' },
  { id: 'appel', label: 'Appel' },
  { id: 'negociation', label: 'Négociation' },
  { id: 'litige', label: 'Litige' },
  { id: 'info', label: 'Info' },
];

export async function getPartnerNotesAccess() {
  const { data } = await api.get('/partners/access');
  return data as { allowed: boolean; user_id?: number | null };
}

export async function listPartners() {
  const { data } = await api.get('/partners');
  return (data?.parties || []) as PartnerParty[];
}

export async function getPartner(key: string) {
  const { data } = await api.get(`/partners/${encodeURIComponent(key)}`);
  return data as PartnerParty & { notes?: PartnerNote[] };
}

export async function createPartner(name: string, kind: 'supplier' | 'partner') {
  const { data } = await api.post('/partners', { name, kind });
  return data as PartnerParty;
}

export async function searchPartnerNotes(codeUnion: string) {
  const { data } = await api.get('/partners/notes', { params: { code_union: codeUnion } });
  return (data?.notes || []) as PartnerNote[];
}

export async function listPartnerFollowUps() {
  const { data } = await api.get('/partners/follow-ups');
  return (data?.notes || []) as PartnerNote[];
}

export async function createPartnerNote(key: string, payload: Record<string, unknown>) {
  const { data } = await api.post(`/partners/${encodeURIComponent(key)}/notes`, payload);
  return data as PartnerNote;
}

export async function updatePartnerNote(noteId: number, payload: Record<string, unknown>) {
  const { data } = await api.patch(`/partners/notes/${noteId}`, payload);
  return data as PartnerNote;
}

export async function deletePartnerNote(noteId: number) {
  const { data } = await api.delete(`/partners/notes/${noteId}`);
  return data as { deleted: boolean };
}

export async function uploadPartnerNoteAttachment(
  noteId: number,
  file: { uri?: string; name: string; type: string; file?: Blob },
) {
  const form = new FormData();
  if (file.file) form.append('file', file.file);
  else form.append('file', { uri: file.uri, name: file.name, type: file.type } as never);
  const { data } = await api.post(`/partners/notes/${noteId}/attachment`, form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120000,
  });
  return data as PartnerNote;
}
