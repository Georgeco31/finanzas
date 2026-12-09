'use client';
import {memo,useState,isValidElement,type ReactNode} from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import {Copy,Check} from 'lucide-react';
export function CopyButton({text,label='Copiar mensaje'}:{text:string;label?:string}){
 const [copied,setCopied]=useState(false);const [failed,setFailed]=useState(false);
 async function copy(){try{await navigator.clipboard.writeText(text);setCopied(true);setTimeout(()=>setCopied(false),1800);}catch{setFailed(true);}}
 return <><button className="copy-button" onClick={copy} aria-label={copied?'Mensaje copiado':label} title={copied?'Copiado':label}>{copied?<Check size={15}/>:<Copy size={15}/>}<span>{copied?'Copiado':'Copiar'}</span></button>{failed&&<span className="copy-failure" role="status">Selecciona el texto para copiarlo.</span>}</>;
}
function CodeBlock({children}:{children?:ReactNode}){
 const text=isValidElement<{children?:ReactNode}>(children)?String(children.props.children||''):'';
 return <figure className="code-block"><figcaption><span>Código</span><CopyButton text={text} label="Copiar código"/></figcaption><pre>{children}</pre></figure>;
}
export const Markdown=memo(function Markdown({content}:{content:string}){
 return <div className="markdown"><ReactMarkdown skipHtml remarkPlugins={[remarkGfm,remarkMath]} rehypePlugins={[[rehypeKatex,{trust:false,throwOnError:false,strict:'warn',maxSize:20,maxExpand:1000}]]} components={{
  a:({href,children})=>{const safe=href&&(/^(https?:\/\/|\/[^/]|#)/i.test(href));return safe?<a href={href} target="_blank" rel="noopener noreferrer" referrerPolicy="no-referrer">{children}</a>:<span>{children}</span>;},
  img:({alt})=><span>{alt||'Imagen'}</span>,
  pre:({children})=><CodeBlock>{children}</CodeBlock>,
  table:({children})=><div className="table-scroll" role="region" aria-label="Tabla financiera, desplazable horizontalmente" tabIndex={0}><table>{children}</table></div>,
 }}>{content}</ReactMarkdown></div>;
});
