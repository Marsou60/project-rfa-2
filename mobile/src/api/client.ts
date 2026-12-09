import axios from 'axios';
import { Platform } from 'react-native';
import { AUTH_TOKEN_KEY, AUTH_USER_KEY, clearStoredSession } from '../auth/session';
import { storageDelete, storageGet, storageSet } from '../utils/storage';

const TOKEN_KEY = AUTH_TOKEN_KEY;
const USER_KEY = AUTH_USER_KEY;

export type UserRole = 'ADMIN' | 'COMMERCIAL' | 'ADHERENT' | string;

export type AuthUser = {
  id?: number | string;
  username?: string;
  display_name?: string;
  role?: UserRole;
  linked_code_union?: string | null;
  linked_groupe?: string | null;
  [key: string]: unknown;
};

const PRODUCTION_API = 'https://project-rfa-2-production.up.railway.app';

function getApiRoot(): string {
  const base = (process.env.EXPO_PUBLIC_API_URL || '').replace(/\/$/, '');
  if (base) return `${base}/api`;
  if (Platform.OS === 'web') return `${PRODUCTION_API}/api`;
  throw new Error(
    'EXPO_PUBLIC_API_URL manquant. Copie mobile/.env.example vers mobile/.env et renseigne l’URL Railway.',
  );
}

export const api = axios.create({
  timeout: 30000,
  headers: { 'Content-Type': 'application/json' },
});

api.interceptors.request.use(async (config) => {
  config.baseURL = getApiRoot();
  const token = await storageGet(TOKEN_KEY);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

export async function login(username: string, password: string) {
  const { data } = await api.post('/auth/login', { username, password }, {
    headers: { 'X-Rfa-Client': 'mobile' },
  });
  // Backend LoginResponse: flat fields + `token` (not access_token / nested user)
  const token = data.token || data.access_token;
  if (!token) {
    throw new Error('Réponse login sans token');
  }
  await storageSet(TOKEN_KEY, token);
  const user: AuthUser = data.user || {
    id: data.user_id,
    username: data.username,
    role: data.role,
    linked_code_union: data.linked_code_union,
    linked_groupe: data.linked_groupe,
    display_name: data.display_name,
    avatar_url: data.avatar_url,
    network_full_access: data.network_full_access,
    commercial_scope: data.commercial_scope,
  };
  await storageSet(USER_KEY, JSON.stringify(user));
  return { token, user };
}

export async function getMe(token?: string): Promise<AuthUser> {
  const headers = token ? { Authorization: `Bearer ${token}` } : undefined;
  const { data } = await api.get('/auth/me', { headers });
  return data as AuthUser;
}

export async function loadStoredSession(): Promise<{ token: string; user: AuthUser } | null> {
  const token = await storageGet(TOKEN_KEY);
  const raw = await storageGet(USER_KEY);
  if (!token || !raw) return null;
  try {
    return { token, user: JSON.parse(raw) as AuthUser };
  } catch {
    return null;
  }
}

export async function logout() {
  await clearStoredSession(storageDelete);
}

export function isUnionRole(role?: string | null): boolean {
  const r = (role || '').toUpperCase();
  return r === 'ADMIN' || r === 'COMMERCIAL';
}

export function isAdherentRole(role?: string | null): boolean {
  return (role || '').toUpperCase() === 'ADHERENT';
}

export type OpeningAdPayload = {
  id: number;
  title: string;
  body?: string;
  benefits?: string[];
  image_url?: string | null;
  cta_label?: string | null;
  cta_url?: string | null;
  countdown_seconds?: number;
  position?: number;
};

export async function getOpeningAdToday(): Promise<{
  show: boolean;
  reason?: string | null;
  /** Première pub : seul champ lu par les anciennes versions. */
  announcement: OpeningAdPayload | null;
  /** Toutes les pubs actives de la personne, dans l'ordre du carrousel. */
  announcements?: OpeningAdPayload[];
}> {
  const { data } = await api.get('/opening-announcements/today');
  return data;
}

export async function dismissOpeningAd(announcementId: number) {
  const { data } = await api.post('/opening-announcements/today/dismiss', {
    announcement_id: announcementId,
    channel: 'mobile',
  });
  return data;
}

export async function seenOpeningAd(announcementId: number) {
  const { data } = await api.post('/opening-announcements/today/seen', {
    announcement_id: announcementId,
    channel: 'mobile',
  });
  return data;
}

export async function moveOpeningAd(
  id: number,
  direction: 'up' | 'down',
): Promise<{ schema_ready: boolean; items: OpeningAdAdmin[] }> {
  const { data } = await api.post(`/opening-announcements/${id}/move`, { direction });
  return {
    schema_ready: data?.schema_ready !== false,
    items: (data?.items || []) as OpeningAdAdmin[],
  };
}

export async function clickOpeningAdCta(announcementId: number) {
  const { data } = await api.post('/opening-announcements/today/cta', {
    announcement_id: announcementId,
    channel: 'mobile',
  });
  return data;
}

export function mediaUrl(path?: string | null): string | null {
  if (!path) return null;
  if (path.startsWith('http://') || path.startsWith('https://')) return path;
  if (path.startsWith('/api/')) return `${getApiRoot().replace(/\/api$/, '')}${path}`;
  return path;
}

export type OpeningAdAdmin = OpeningAdPayload & {
  audience: 'union' | 'adherents' | 'all' | string;
  is_active: boolean;
};

export type OpeningAdStatRow = {
  id: number;
  username?: string;
  display_name?: string | null;
  role?: string | null;
  viewed_on?: string;
  channel?: string;
  dismissed?: boolean;
  cta_clicked?: boolean;
};

export async function listOpeningAds(): Promise<{ schema_ready: boolean; items: OpeningAdAdmin[] }> {
  const { data } = await api.get('/opening-announcements');
  return {
    schema_ready: data?.schema_ready !== false,
    items: (data?.items || []) as OpeningAdAdmin[],
  };
}

export async function createOpeningAd(payload: Record<string, unknown>): Promise<OpeningAdAdmin> {
  const { data } = await api.post('/opening-announcements', payload);
  return data as OpeningAdAdmin;
}

export async function updateOpeningAd(id: number, payload: Record<string, unknown>): Promise<OpeningAdAdmin> {
  const { data } = await api.put(`/opening-announcements/${id}`, payload);
  return data as OpeningAdAdmin;
}

export async function deleteOpeningAd(id: number) {
  const { data } = await api.delete(`/opening-announcements/${id}`);
  return data;
}

export async function getOpeningAdStats(id: number): Promise<{
  views: number;
  cta_clicks: number;
  rows: OpeningAdStatRow[];
}> {
  const { data } = await api.get(`/opening-announcements/${id}/stats`);
  return {
    views: Number(data?.views) || 0,
    cta_clicks: Number(data?.cta_clicks) || 0,
    rows: (data?.rows || []) as OpeningAdStatRow[],
  };
}

export async function uploadOpeningImage(file: {
  uri?: string;
  name: string;
  type: string;
  file?: Blob;
}): Promise<{ url: string }> {
  const form = new FormData();
  if (file.file) form.append('file', file.file);
  else form.append('file', { uri: file.uri, name: file.name, type: file.type } as never);
  const { data } = await api.post('/uploads/opening', form, {
    headers: { 'Content-Type': 'multipart/form-data' },
    timeout: 120000,
  });
  return data as { url: string };
}
