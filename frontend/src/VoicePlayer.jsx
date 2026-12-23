import {useRef,useState} from "react"
import {Check,CheckCheck,Languages,Pause,Play} from "lucide-react"
import {api,post} from "./api"

const stamp=s=>Math.floor(s/60)+":"+String(Math.floor(s%60)).padStart(2,"0")
const plain=Array.from({length:25},()=>19)

export default function VoicePlayer({id,m,warn,at,mine}){
  const audio=useRef(null)
  const [busy,load]=useState(false),[playing,play]=useState(false),[loaded,markLoaded]=useState(false)
  const [cursor,advance]=useState(0),[duration,length]=useState(m.voice?.seconds||0)
  const [opened,show]=useState(false),[progress,work]=useState(false),[text,write]=useState("")
  const bars=m.voice?.bars?.length?m.voice.bars:plain
  async function toggle(){
    const el=audio.current
    if(busy)return
    if(!el.paused){el.pause();return}
    load(true)
    try{
      if(!el.getAttribute("src")){
        const f=await api("/chats/"+id+"/download/?comment="+m.id)
        el.src="data:audio/"+f.name.split(".").at(-1)+";base64,"+f.data
        markLoaded(true)
      }
      await el.play()
    }catch(e){warn(e.name==="NotAllowedError"?"Нажмите «Воспроизвести» ещё раз.":e.message)}
    finally{load(false)}
  }
  async function transcribe(){
    if(progress)return
    if(opened){show(false);return}
    if(text){show(true);return}
    work(true)
    try{
      const result=await post("/chats/"+id+"/transcribe/",{message:m.id})
      write(result.text);show(true)
    }catch(e){warn(e.message)}
    finally{work(false)}
  }
  return <div className="voiceBubble">
    <audio ref={audio} preload="none" onPlay={()=>play(true)} onPause={()=>play(false)} onEnded={()=>{play(false);advance(0);if(audio.current)audio.current.currentTime=0}}
      onTimeUpdate={e=>advance(e.currentTarget.currentTime)} onDurationChange={e=>{if(Number.isFinite(e.currentTarget.duration))length(e.currentTarget.duration)}}/>
    <div className="voiceBubbleRow">
      <button className="voicePlay" type="button" disabled={busy} onClick={toggle} aria-label={playing?"Пауза":"Воспроизвести голосовое"}>{playing?<Pause size={18}/>:<Play size={18}/>}</button>
      <div className="voiceTrack">
        <div className="voiceShape" aria-hidden="true">{bars.map((h,i)=><i key={i} style={{height:(3+h*.2)+"px"}} className={duration&&i/bars.length<cursor/duration?"heard":""}/>)}</div>
        <input type="range" aria-label="Позиция голосового" min="0" max={duration||1} step=".1" value={Math.min(cursor,duration||1)} disabled={!loaded||!duration} onChange={e=>{audio.current.currentTime=+e.target.value;advance(+e.target.value)}}/>
        <div className="voiceFooter"><span>{busy?"…":duration?stamp(cursor||duration):"—:—"}</span><time>{at}{mine&&(m.read?<CheckCheck size={13}/>:<Check size={13}/>)}</time></div>
      </div>
      <button type="button" className="voiceDecode" disabled={progress} aria-expanded={opened} title="Расшифровать" aria-label="Расшифровать" onClick={transcribe}>{progress?"…":<Languages size={17}/>}</button>
    </div>
    {opened&&<p className="voiceTranscript">{text}</p>}
  </div>
}
