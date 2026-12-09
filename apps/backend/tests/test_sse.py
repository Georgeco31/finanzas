import pytest
from apps.backend.sse import SSEParser,SSEError

WIRE='\ufeff:comment\r\nevent: RunContent\r\nid: 7\r\ndata: {"text":"🌎 á"}\r\ndata: continuation\r\n\r\nevent: Unknown\ndata: {}\n\n'.encode()
@pytest.mark.parametrize('size',list(range(1,19)))
def test_network_fragmentation_and_unicode(size):
    parser=SSEParser();events=[]
    for start in range(0,len(WIRE),size): events+=parser.feed(WIRE[start:start+size])
    parser.finish()
    assert [(x.event,x.data,x.id) for x in events]==[('RunContent','{"text":"🌎 á"}\ncontinuation','7'),('Unknown','{}','7')]

def test_multiple_frames_comments_and_empty_data():
    p=SSEParser()
    assert p.feed(b': ping\n\ndata:\n\nid: bad\x00id\nevent: a\ndata: 1\n\n')[0].data==''
    p.finish()

@pytest.mark.parametrize('wire',[b'data: unfinished',b'data: partial\n',b'data: \xff\n\n',b'data: \xf0\x9f'])
def test_malformed_or_disconnected(wire):
    with pytest.raises(SSEError):
        parser=SSEParser();parser.feed(wire);parser.finish()

def test_memory_limit():
    with pytest.raises(SSEError): SSEParser(20).feed(b'data: '+b'x'*21)
