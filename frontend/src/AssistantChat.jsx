import {lazy,Suspense,useEffect,useRef,useState} from "react"
import {Minus,Send,Sparkles,Volume2,VolumeX} from "lucide-react"
import {api,post} from "./api"
import CopilotShell from "./CopilotShell"

const Mascot=lazy(()=>import("./CopilotMascot"))
function greet(message){
  if(!("speechSynthesis" in window)||!("SpeechSynthesisUtterance" in window))return
  const voice=new SpeechSynthesisUtterance(message)
  voice.lang="ru-RU";voice.rate=.94;voice.pitch=1.1
  window.speechSynthesis.speak(voice)
}

export default function AssistantChat({back,onOpen,onRefresh,onNavigate,currentTicket,grip}){
  const [chat,setChat]=useState(null),[draft,type]=useState(""),[busy,lock]=useState(false),[error,warn]=useState("")
  const [pending,setPending]=useState(""),[outbox,prepare]=useState(null),[outcome,report]=useState("")
  const sending=useRef(false)
  const [roaming,wander]=useState(false)
  const [mood,pose]=useState("hello"),[sound,enableSound]=useState(()=>localStorage.getItem("supportdesk-copilot-sound")==="on")
  const feed=useRef(null), timeout=useRef(null)
  const soundRef=useRef(sound)
  useEffect(()=>{
    if(soundRef.current)greet("Привет!")
    return ()=>clearTimeout(timeout.current)
  },[])
  function toggleSound(){
    soundRef.current=!sound
    enableSound(!sound)
    localStorage.setItem("supportdesk-copilot-sound",sound?"off":"on")
    if(!sound)greet("Привет!")
    else if("speechSynthesis" in window)window.speechSynthesis.cancel()
  }
  function minimize(){
    if(mood==="bye")return
    pose("bye")
    if(soundRef.current)greet("Пока!")
    clearTimeout(timeout.current)
    timeout.current=setTimeout(back,matchMedia("(prefers-reduced-motion: reduce)").matches?0:440)
  }
  useEffect(()=>{
    let active=true
    api("/control/?view=assistant").then(data=>{if(active)setChat(data)}).catch(e=>{if(active)warn(e.message)})
    return ()=>{active=false}
  },[])
  useEffect(()=>{if(feed.current)feed.current.scrollTop=feed.current.scrollHeight},[chat,pending,outbox,outcome])
  async function send(e){
    e.preventDefault()
    const value=draft.trim()
    if(!chat||!value||busy||mood==="bye")return
    lock(true);warn("");type("");setPending(value);pose("thinking");report("");prepare(null)
    try{
      const result=await post("/control/",{op:"ask",id:chat.id,value,ticket:currentTicket||null})
      setChat(result)
      pose("success")
      if(["prepare_send","prepare_change"].includes(result.effect?.type)){
        const plan=result.effect
        const target=plan.pick?null:plan.targets[0]
        prepare({...plan,target})
        if(target)onOpen(target.id)
      }
      if(result.effect?.type==="mascot_motion")wander(result.effect.mode==="roam")
      if(result.effect?.type==="prepare_prompt")onNavigate("aiSettings",{prompt:result.effect.text})
      if(result.effect?.type==="open_section"){
        try{
          const ok=await onNavigate(result.effect.section,{value:result.effect.value})
          if(ok===false)report("Действие не выполнено. Подробности в открытом редакторе.")
        }catch(err){warn(err.message)}
      }
      if(result.effect?.type==="open_ticket")onOpen(result.effect.id)
      if(result.effect?.type==="auto_replies")onRefresh()
    }
    catch(e){type(d=>d||value);warn(e.message);pose("idle")}
    finally{lock(false);setPending("")}
  }
  async function deliver(){
    if(sending.current||busy||!outbox?.target)return
    const {target,text}=outbox
    sending.current=true
    lock(true);warn("")
    try{
      if(outbox.type==="prepare_change"){
        await post("/desk/"+target.id+"/change/",{field:outbox.field,value:outbox.value})
        report("Обращение обновлено: "+target.label)
      }else{
        await post("/chats/"+target.id+"/send/",{text})
        report("Отправлено в "+target.label)
      }
      prepare(null);onOpen(target.id);onRefresh();pose("success")
    }catch(e){warn(e.message)}
    finally{sending.current=false;lock(false)}
  }
  return <section className={"assistantChat"+(mood==="bye"?" copilotBye":"")} aria-label="ИИ-помощник менеджера">
    <CopilotShell/>
    <Suspense fallback={<div className="copilotMascot" aria-hidden="true"><span className="copilotFace"><i/><i/><b/></span></div>}><Mascot mood={mood} roaming={roaming}/></Suspense>
    <header {...grip} tabIndex={0} aria-label="Переместить помощника" title="Перетащите за заголовок или используйте стрелки"><span className="copilotMark"><Sparkles size={20}/></span><div className="copilotTitle"><h1>SupportDesk Copilot</h1>
      <small className={busy?"copilotWorking":""}>{busy?"Обдумываю ответ…":roaming?"На прогулке":"Готов к работе"}</small></div>
      <button type="button" aria-pressed={sound} aria-label={sound?"Выключить звук помощника":"Включить звук помощника"} onClick={toggleSound}>{sound?<Volume2 size={16}/>:<VolumeX size={16}/>}</button>
      <button type="button" aria-label="Свернуть помощника" onClick={minimize}><Minus size={18}/></button>
    </header>
    <div className="assistantFeed" ref={feed} role="log" aria-label="Переписка с помощником">
      {!chat&&!error&&<p>Загружаю переписку…</p>}
      {chat&&!chat.entries.length&&!pending&&<div className="assistantHello"><h2>Что хотите узнать?</h2><p>Спросите об обращениях, клиентах или работе команды.</p></div>}
      {chat?.entries.map((x,i)=><div className="assistantTurn" key={i}><p className="assistantMe">{x.question}</p><p className="copilotReply">{x.answer}</p>
        {x.sources?.length>0&&<div className="assistantSources" aria-label="Источники ответа">
          {x.sources.filter(t=>t.type==="ticket").map(t=><button className="assistantTarget" key={"t"+t.id} type="button" onClick={()=>onOpen(t.id)}>Открыть обращение {t.label||"#"+t.id}</button>)}
          {x.sources.some(t=>t.type==="message")&&<small>Сообщения-источники: №{x.sources.filter(t=>t.type==="message").map(t=>t.id).join(", №")}</small>}
        </div>}
        {i===chat.entries.length-1&&x.targets?.map(t=><button className="assistantTarget" key={t.id} onClick={()=>onOpen(t.id)}>{t.label}</button>)}
      </div>)}
      {pending&&<div className="assistantTurn"><p className="assistantMe">{pending}</p><p className="copilotReply copilotTyping" role="status">Обдумываю ответ <i/><i/><i/></p></div>}
      {outbox&&<section className="copilotConfirm" aria-label={outbox.type==="prepare_change"?"Предпросмотр изменения":"Предпросмотр отправки"}>
        {outbox.target?<><b>{outbox.type==="prepare_change"?"Обращение":"Получатель"}: {outbox.target.label}</b>
          {outbox.label&&<b>Действие: {outbox.label}</b>}
          {outbox.text&&<p>{outbox.text}</p>}
          {outbox.type==="prepare_change"&&outbox.field!=="status"&&<p>{outbox.value}</p>}
          <button type="button" disabled={busy} onClick={deliver}>{outbox.type==="prepare_change"?"Подтвердить изменение":"Подтвердить и отправить"}</button></>:
          <><b>Выберите чат</b>
            {outbox.targets.map(target=><button className="assistantTarget" key={target.id} type="button" onClick={()=>{prepare({...outbox,target});onOpen(target.id)}}>{target.label}</button>)}
            {outbox.label&&<p>{outbox.label}</p>}
            {outbox.text&&<p>{outbox.text}</p>}</>}
        <button className="copilotCancel" type="button" disabled={busy} onClick={()=>{prepare(null);report("Действие отменено.")}}>Отмена</button>
      </section>}
      {outcome&&<p className="copilotNotice" role="status">{outcome}</p>}
      {error&&<p role="alert">{error}</p>}
    </div>
    <form onSubmit={send}>
      <input name="question" aria-label="Вопрос помощнику" placeholder="Напишите сообщение…" disabled={!chat} value={draft} maxLength={300} onChange={e=>type(e.target.value)}/>
      <button type="submit" aria-label="Отправить вопрос" disabled={!chat||busy||!draft.trim()}><Send size={17}/></button>
    </form>
  </section>
}
