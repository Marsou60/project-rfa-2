import { api } from './client';
import { RegionAssignments } from '../map/regions';
import { DepartmentAssignments } from '../map/departments';
import { AdherentMapResponse } from '../map/types';

export async function getAdherentMap(): Promise<AdherentMapResponse> {
  const { data } = await api.get('/map/adherents');
  return data as AdherentMapResponse;
}

export async function getRegionAssignmentPayload(): Promise<unknown> {
  const { data } = await api.get('/map/region-assignments');
  return data;
}

export async function putRegionAssignmentPayload(paint: {
  assignments: RegionAssignments;
  departments: DepartmentAssignments;
}): Promise<unknown> {
  const { data } = await api.put('/map/region-assignments', paint);
  return data;
}
