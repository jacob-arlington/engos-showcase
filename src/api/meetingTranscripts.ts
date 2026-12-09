import { apiRequest } from './client';

export interface MeetingSignal {id:string;kind:string;summary:string;quote:string;status:'proposed';start:number;end:number}
export interface MeetingTranscript {id:string;project_id:string;workspace_id:string;filename:string;status:'uploaded'|'queued'|'running'|'completed'|'failed';created_at:string;updated_at:string;characters:number;signal_count:number;error:string|null}
export interface MeetingDetail extends MeetingTranscript {signals:MeetingSignal[];links:{id:string;signal_id:string;requirement_id:string;title:string}[]}
export interface MeetingPage {project_id:string;workspace_id:string;transcripts:MeetingTranscript[];next_cursor:string|null;model_route:{ready:boolean;host:string|null;model:string;fingerprint:string}}

export async function meetingRequest<T extends {project_id:string;workspace_id:string}>(projectId:string,workspaceId:string,path='',init:RequestInit={}):Promise<T> {
  const value=await apiRequest<T>(`/projects/${encodeURIComponent(projectId)}/meeting-transcripts${path}`,init);
  if(value.project_id!==projectId||value.workspace_id!==workspaceId)throw new Error('Transcript response does not belong to the selected project.');
  return value;
}
export function meetingLink(projectId:string,path:string,init:RequestInit){
  return apiRequest(`/projects/${encodeURIComponent(projectId)}/meeting-transcripts${path}`,init);
}
