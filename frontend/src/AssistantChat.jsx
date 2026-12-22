import {useEffect,useRef,useState} from "react"
import {ArrowLeft,ArrowUp} from "lucide-react"
import {api,post} from "./api"

export default function AssistantChat({back}){
  const [chat,setChat]=useState(null),[draft,type]=useState(""),[busy,lock]=useState(false),[error,warn]=useState("")
  const [pending,setPending]=useState("")
  const feed=useRef(null)
  useEffect(()=>{
    let active=true
    api("/control/?view=assistant").then(data=>{if(active)setChat(data)}).catch(e=>{if(active)warn(e.message)})
    return ()=>{active=false}
  },[])
  useEffect(()=>{if(feed.current)feed.current.scrollTop=feed.current.scrollHeight},[chat,pending])
  async function send(e){
    e.preventDefault()
    const value=draft.trim()
    if(!chat||!value||busy)return
    lock(true);warn("");type("");setPending(value)
    try{setChat(await post("/control/",{op:"ask",id:chat.id,value}))}
    catch(e){type(d=>d||value);warn(e.message)}
    finally{lock(false);setPending("")}
  }
  return <section className="assistantChat" aria-label="ИИ-помощник менеджера">
    <header><button type="button" aria-label="К обращениям" onClick={back}><ArrowLeft size={19}/></button><h1>ИИ-помощник менеджера</h1></header>
    <div className="assistantFeed" ref={feed} role="log" aria-label="Переписка с помощником">
      {!chat&&!error&&<p>Загружаю переписку…</p>}
      {chat&&!chat.entries.length&&!pending&&<div className="assistantHello"><h2>Что хотите узнать?</h2><p>Спросите об обращениях, клиентах или работе команды.</p></div>}
      {chat?.entries.map((x,i)=><div className="assistantTurn" key={i}><p className="assistantMe">{x.question}</p><p>{x.answer}</p></div>)}
      {pending&&<div className="assistantTurn"><p className="assistantMe">{pending}</p><p role="status">Смотрю данные…</p></div>}
      {error&&<p role="alert">{error}</p>}
    </div>
    <form onSubmit={send}>
      <input name="question" aria-label="Вопрос помощнику" placeholder="Напишите сообщение…" value={draft} maxLength={300} onChange={e=>type(e.target.value)}/>
      <button type="submit" aria-label="Отправить вопрос" disabled={!chat||busy||!draft.trim()}><ArrowUp size={19}/></button>
    </form>
  </section>
}
