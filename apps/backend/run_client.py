"""Agno 3.1.8 Agents API. Form fields, native SSE and replay are deliberately explicit."""
import asyncio
import json
import httpx
from .agentos_client import AGENT_ID,AgentOSUnavailable,AgentOSMissing,token_for
from .sse import SSEParser,SSEError

class RunRemoteError(AgentOSUnavailable):
    def __init__(self,status=503): self.status=status

async def native_events(client,owner,sid,rid,*,message=None,last_event_index=-1):
    path=f'/agents/{AGENT_ID}/runs' if message is not None else f'/agents/{AGENT_ID}/runs/{rid}/resume'
    form={'session_id':sid}
    if message is not None:
        form.update(message=message,run_id=rid,stream='true',background='true')
    elif last_event_index>=0: form['last_event_index']=str(last_event_index)
    parser=SSEParser()
    try:
        async with asyncio.timeout(120):
            async with client.http.stream('POST',path,data=form,headers={'Authorization':'Bearer '+token_for(client.settings.signing_key,owner,run=True)}) as response:
                if response.status_code!=200: raise RunRemoteError(429 if response.status_code==429 else 503)
                if not response.headers.get('content-type','').startswith('text/event-stream'): raise RunRemoteError()
                async for chunk in response.aiter_bytes():
                    for frame in parser.feed(chunk):
                        try: data=json.loads(frame.data)
                        except (ValueError,RecursionError): raise RunRemoteError() from None
                        if not isinstance(data,dict): raise RunRemoteError()
                        yield frame.event,data
                parser.finish()
    except (httpx.HTTPError,TimeoutError,SSEError): raise RunRemoteError() from None

async def run_result(client,owner,sid,rid):
    result=await client._request('GET',f'/agents/{AGENT_ID}/runs/{rid}',owner,
        params={'session_id':sid},headers={'Authorization':'Bearer '+token_for(client.settings.signing_key,owner,run=True)})
    if (not isinstance(result,dict) or result.get('run_id')!=rid or result.get('session_id')!=sid
        or result.get('agent_id')!=AGENT_ID or result.get('user_id')!=owner): raise RunRemoteError()
    return result

async def cancel_remote(client,owner,sid,rid):
    try:
        async with asyncio.timeout(15):
            response=await client.http.post(f'/agents/{AGENT_ID}/runs/{rid}/cancel',params={'session_id':sid},
                headers={'Authorization':'Bearer '+token_for(client.settings.signing_key,owner,run=True)})
            if response.status_code!=200: raise RunRemoteError()
    except (httpx.HTTPError,TimeoutError): raise RunRemoteError() from None
