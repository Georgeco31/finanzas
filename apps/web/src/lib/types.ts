export type User={id:string;email:string};
export type Message={role:string;content:string};
export type Conversation={session_id:string;agent_id:string;name:string;messages:Message[]};
export type RunState='pending'|'active'|'uncertain'|'cancelling'|'completed'|'failed'|'cancelled'|'paused'|'unrecoverable';
export type Run={run_id:string;session_id:string;state:RunState;content:string;error:string|null;verified:boolean;events_complete:boolean;journal_expired:boolean};
export type PublicEvent={type:'status'|'content'|'tool'|'snapshot'|'completed'|'failed'|'cancelled'|'error';run_id:string;session_id:string;event_id:number;state?:string;activity?:string;delta?:string;content?:string;message?:string;code?:string;events_complete?:boolean};
export const CONVERSATIONS='/api/agents/finanzas-ai/conversations';
export const terminal=(state:string)=>['completed','failed','cancelled'].includes(state);
