/** Incremental SSE framing. Presentation and network reconnection live elsewhere. */
export type Frame={id:string;event:string;data:string};
export class SSEParser{
 private decoder=new TextDecoder('utf-8',{fatal:true});private line='';private data:string[]=[];private name='';private id='';private cr=false;private size=0;private first=true;
 constructor(private emit:(frame:Frame)=>void,private limit=1000000){}
 private endLine(){
  const value=this.line;this.line='';
  if(!value){if(this.data.length)this.emit({id:this.id,event:this.name||'message',data:this.data.join('\n')});this.data=[];this.name='';this.size=0;return;}
  if(value.startsWith(':'))return;
  const split=value.indexOf(':');const key=split<0?value:value.slice(0,split);let text=split<0?'':value.slice(split+1);if(text.startsWith(' '))text=text.slice(1);
  if(key==='data')this.data.push(text);else if(key==='event')this.name=text;else if(key==='id'&&!text.includes('\0'))this.id=text;
 }
 feed(chunk:Uint8Array){
  if(chunk.length>1048576)throw new Error('SSE chunk limit');
  for(const char of this.decoder.decode(chunk,{stream:true})){
   if(this.first){this.first=false;if(char==='\ufeff')continue;}
   if(this.cr){this.cr=false;if(char==='\n')continue;}
   if(char==='\r'||char==='\n'){this.endLine();this.cr=char==='\r';}
   else{this.line+=char;this.size+=(char.codePointAt(0)!<128?1:char.codePointAt(0)!<2048?2:char.codePointAt(0)!<65536?3:4);if(this.size>this.limit)throw new Error('SSE frame limit');}
  }
 }
 finish(){this.decoder.decode();if(this.line||this.data.length)throw new Error('Truncated SSE frame');}
}
