"""Incremental SSE framing, strict UTF-8 and bounded per-message memory."""
import codecs
from dataclasses import dataclass

class SSEError(ValueError): pass

@dataclass(frozen=True)
class SSEMessage:
    event: str
    data: str
    id: str | None

class SSEParser:
    def __init__(self,max_bytes=65536):
        self.decoder=codecs.getincrementaldecoder('utf-8')('strict')
        self.limit=max_bytes; self.line=''; self.data=[]; self.event=''; self.last_id=None
        self.size=0; self.cr=False; self.first=True
    def _line(self):
        line=self.line; self.line=''
        if not line:
            result=SSEMessage(self.event or 'message','\n'.join(self.data),self.last_id) if self.data else None
            self.data=[]; self.event=''; self.size=0
            return result
        if line.startswith(':'): return None
        field,sep,value=line.partition(':')
        if sep and value.startswith(' '): value=value[1:]
        if field=='data': self.data.append(value)
        elif field=='event': self.event=value
        elif field=='id' and '\0' not in value: self.last_id=value
        return None
    def feed(self,chunk):
        if len(chunk)>262144: raise SSEError('Network chunk exceeds limit')
        try: text=self.decoder.decode(chunk)
        except UnicodeDecodeError: raise SSEError('Invalid UTF-8') from None
        result=[]
        for char in text:
            if self.first:
                self.first=False
                if char=='\ufeff': continue
            if self.cr:
                self.cr=False
                if char=='\n': continue
            if char in '\r\n':
                frame=self._line()
                if frame: result.append(frame)
                self.cr=char=='\r'
            else:
                self.size+=len(char.encode('utf-8'))
                if self.size>self.limit: raise SSEError('SSE frame exceeds limit')
                self.line+=char
        return result
    def finish(self):
        try: tail=self.decoder.decode(b'',final=True)
        except UnicodeDecodeError: raise SSEError('Truncated UTF-8') from None
        if tail or self.line or self.data: raise SSEError('Truncated SSE frame')
