import {useEffect,useRef,useState} from "react"
import {Mic,ArrowUp,Trash2,RotateCw} from "lucide-react"
import {post} from "./api"
import {createVoiceGesture} from "./voiceGesture"
import {getStream,release,record} from "./voiceRecord"

const MESSAGES={
  short:"Удерживайте кнопку, чтобы записать голосовое.",
  denied:"Нет доступа к микрофону. Разрешите его в настройках браузера.",
  empty:"Запись не получилась. Попробуйте ещё раз.",
}
const clock=s=>Math.floor(s/60)+":"+String(s%60).padStart(2,"0")

// Hold the microphone to record, release to send. Swipe left cancels, swipe up locks. Enter/Space starts and stops.
export default function Recorder({id,direct,done,warn,disabled}){
  const [view,setView]=useState({phase:"idle",locked:false,armed:"",error:""})
  const [secs,setSecs]=useState(0)
  const gesture=useRef(null), live=useRef(null), bars=useRef(null)
  const latest=useRef({})
  useEffect(()=>{latest.current={id,direct,done,warn,disabled}})

  useEffect(()=>{
    let last=""
    const g=createVoiceGesture({
      getStream,release,
      record:stream=>{live.current=record(stream);return live.current},
      now:()=>performance.now(),
      setTimeout:(fn,ms)=>setTimeout(fn,ms),clearTimeout:t=>clearTimeout(t),
      online:()=>navigator.onLine!==false,
      uid:()=>(crypto.randomUUID?crypto.randomUUID():String(Date.now())+Math.random().toString(36).slice(2)).replaceAll("-","").slice(0,32),
      send:(file,key)=>{
        const {id}=latest.current
        return post(id?"/chats/"+id+"/send/":"/chats/",{file,text:"Голосовое сообщение",direct:!!latest.current.direct,key})
      },
      done:result=>latest.current.done(result),
    },s=>{
      setView(s)
      if(s.phase==="starting"){setSecs(0);latest.current.warn("")}
      const tag=s.phase==="idle"?s.error:""
      if(tag&&tag!==last&&MESSAGES[tag])latest.current.warn(MESSAGES[tag])
      last=tag
    })
    gesture.current=g
    const stop=()=>g.cancel()
    const hidden=()=>{if(document.hidden)g.cancel()}
    window.addEventListener("blur",stop)
    document.addEventListener("visibilitychange",hidden)
    return ()=>{
      window.removeEventListener("blur",stop)
      document.removeEventListener("visibilitychange",hidden)
      g.dispose();gesture.current=null;live.current=null
    }
  },[])

  const recording=view.phase==="recording"
  useEffect(()=>{
    if(!recording)return
    const begin=performance.now()
    const timer=setInterval(()=>setSecs(Math.floor((performance.now()-begin)/1000)),250)
    let frame
    const history=[]
    const tick=()=>{
      history.push(live.current?.level?.()??0)
      const nodes=bars.current?.childNodes
      if(nodes)nodes.forEach((bar,i)=>bar.style.setProperty("--level",Math.max(.13,history.at(i-nodes.length)??0)))
      frame=setTimeout(tick,70)
    }
    tick()
    const key=e=>{if(e.key==="Escape"){e.preventDefault();gesture.current?.cancel()}}
    document.addEventListener("keydown",key)
    return ()=>{clearInterval(timer);clearTimeout(frame);document.removeEventListener("keydown",key)}
  },[recording])

  const g=()=>gesture.current
  const phase=view.phase
  const busy=phase==="sending"||phase==="processing"
  const overlay=phase!=="idle"
  let label="Голосовое сообщение. Удерживайте, чтобы записать, или нажмите Enter."
  if(recording&&view.locked)label="Отправить голосовое сообщение"
  else if(recording)label="Идёт запись. Отпустите, чтобы отправить."
  return <>
    {overlay&&<div className={"voiceOverlay "+phase+(view.armed?" armed":"")} role="status" aria-live="polite">
      {phase==="starting"&&<><span className="voiceDot" aria-hidden="true"/><span>Микрофон…</span></>}
      {phase==="recording"&&<>
        <span className="voiceDot" aria-hidden="true"/>
        <span className="voiceClock">{clock(secs)}</span>
        <span className="voiceWave" ref={bars} aria-hidden="true">{Array.from({length:13},(_,i)=><i key={i}/>)}</span>
        {view.locked
          ?<button type="button" className="voiceCancel" aria-label="Отменить запись" onClick={()=>g()?.cancel()}><Trash2 size={18}/><span>Отмена</span></button>
          :<span className="voiceHint">{view.armed?"Отпустите, чтобы отменить":"‹ Отмена · ↑ Закрепить"}</span>}
      </>}
      {busy&&<><span className="voiceDot spin" aria-hidden="true"/><span>Отправка…</span></>}
      {phase==="failed"&&<>
        <span className="voiceFail">{view.error==="offline"?"Нет сети. Запись сохранена.":"Не отправлено. Запись сохранена."}</span>
        <button type="button" className="voiceRetry" onClick={()=>g()?.retry()}><RotateCw size={16}/>Повторить</button>
        <button type="button" className="voiceCancel" aria-label="Удалить запись" onClick={()=>g()?.discard()}><Trash2 size={16}/></button>
      </>}
    </div>}
    <button type="button" className={"voice voiceMic"+(recording?" live":"")} aria-label={label} disabled={busy||phase==="failed"||(phase==="idle"&&Boolean(disabled))}
      onPointerDown={e=>{
        if((e.pointerType==="mouse"&&e.button!==0)||latest.current.disabled)return
        e.preventDefault()
        if(recording&&view.locked){g()?.send();return}
        try{e.currentTarget.setPointerCapture(e.pointerId)}catch{/* capture is optional */}
        g()?.down(e.pointerId,e.clientX,e.clientY)
      }}
      onPointerMove={e=>g()?.move(e.pointerId,e.clientX,e.clientY)}
      onPointerUp={e=>g()?.up(e.pointerId)}
      onPointerCancel={()=>g()?.cancel()}
      onContextMenu={e=>e.preventDefault()}
      onClick={e=>{
        if(e.detail!==0)return // pointer clicks are handled by pointer events; keyboard clicks have detail 0
        if(recording&&view.locked)g()?.send();else g()?.toggleKey()
      }}>
      {recording&&view.locked?<ArrowUp size={20}/>:<Mic size={20}/>}
    </button>
  </>
}
