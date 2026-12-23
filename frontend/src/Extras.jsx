import {useEffect,useRef,useState} from 'react'
import {Mic,Square} from 'lucide-react'
import {post} from './api'

export function Voice({ready,warn,disabled}){
  const [state,set]=useState('')
  const recorder=useRef(null), alive=useRef(false), bars=useRef(null), levels=useRef([]), started=useRef(0), deadline=useRef(null)
  const [elapsed,setElapsed]=useState(0)
  useEffect(()=>{
    if(state!=="rec")return
    const begin=performance.now()
    const timer=setInterval(()=>setElapsed(Math.floor((performance.now()-begin)/1000)),200)
    const Audio=window.AudioContext || window.webkitAudioContext
    let frame, context, sampled=0
    try{
      if(Audio){
        context=new Audio()
        const source=context.createMediaStreamSource(recorder.current.stream)
        const analyser=context.createAnalyser()
        analyser.fftSize=256
        source.connect(analyser)
        const samples=new Uint8Array(analyser.frequencyBinCount)
        function draw(now=0){
          if(now-sampled>=65){
            sampled=now
            analyser.getByteTimeDomainData(samples)
            const energy=Math.sqrt(samples.reduce((sum,v)=>sum+((v-128)/128)**2,0)/samples.length)
            const level=Math.min(1,energy*4)
            levels.current.push(level)
            bars.current?.childNodes.forEach((bar,i)=>{
              const prior=levels.current.at(i-bar.parentNode.childNodes.length)??0
              bar.style.setProperty("--level",Math.max(.13,prior))
            })
          }
          frame=requestAnimationFrame(draw)
        }
        draw()
        context.resume().catch(()=>{})
      }
    }catch{/* Recording remains available without a visualizer. */}
    return ()=>{
      clearInterval(timer)
      cancelAnimationFrame(frame)
      if(context&&context.state!=="closed")context.close().catch(()=>{})
    }
  },[state])
  useEffect(()=>{alive.current=true;return ()=>{
    alive.current=false
    clearTimeout(deadline.current)
    const r=recorder.current
    if(r){r.onstop=null;r.stream.getTracks().forEach(t=>t.stop())}
  }},[])
  async function start(){
    if(state==='rec'){recorder.current.stop();return}
    if(!window.MediaRecorder||!navigator.mediaDevices)return warn('Браузер не поддерживает запись.')
    let stream
    try{
      set('wait')
      stream=await navigator.mediaDevices.getUserMedia({audio:true})
      if(!alive.current){stream.getTracks().forEach(t=>t.stop());return}
      const mimeType=['audio/webm','audio/mp4','audio/ogg'].find(x=>MediaRecorder.isTypeSupported(x))
      if(!mimeType)throw Error()
      const r=new MediaRecorder(stream,{mimeType,audioBitsPerSecond:48000})
      recorder.current=r
      const chunks=[]
      r.ondataavailable=e=>chunks.push(e.data)
      r.onstop=()=>{
        clearTimeout(deadline.current)
        stream.getTracks().forEach(t=>t.stop())
        if(!alive.current)return
        set('wait')
        const blob=new Blob(chunks,{type:mimeType})
        if(!blob.size||blob.size>1500000){set('');return warn('Повторите короткую запись до 1,5 МБ.')}
        const reader=new FileReader()
        reader.onerror=()=>{set('');warn('Ошибка записи')}
        reader.onload=()=>{
          if(!alive.current)return
          const samples=levels.current, rate=Math.max(1,samples.length/26)
          const wave=Array.from({length:Math.min(26,samples.length)},(_,i)=>Math.round(Math.max(...samples.slice(Math.floor(i*rate),Math.max(Math.floor(i*rate)+1,Math.floor((i+1)*rate))))*100))
          const seconds=Math.min(45,Math.max(1,Math.round((performance.now()-started.current)/1000)))
          ready({name:'voice.'+mimeType.split('/')[1],data:reader.result.split(',')[1],bars:wave,seconds});set('')
        }
        reader.readAsDataURL(blob)
      }
      levels.current=[];started.current=performance.now();r.start();setElapsed(0);set('rec')
      deadline.current=setTimeout(()=>{if(r.state==='recording')r.stop()},45000)
    }catch{stream?.getTracks().forEach(t=>t.stop());warn('Проверьте разрешение микрофона и поддержку записи.');set('')}
  }
  if(state==="rec")return <div className="voiceCapture">
    <span className="voiceDot" aria-hidden="true"/>
    <span className="voiceClock" aria-label="Прошло секунд">{ "0:"+String(elapsed).padStart(2,"0") }</span>
    <span className="voiceWave" ref={bars} aria-hidden="true">{Array.from({length:13},(_,i)=><i key={i}/>)}</span>
    <button className="voice" type="button" aria-label="Остановить запись" onClick={start}><Square size={16}/></button>
  </div>
  return <button type="button" className="voice" disabled={state==='wait'||(!state&&disabled)} aria-label={state==='rec'?'Остановить запись':'Голосовое сообщение'} onClick={start}>{state==='rec'?<Square color="#f54"/>:state?'…':<Mic size={18}/>}</button>
}
export function Preview({file,clear}){
  return <div className="record"><audio controls src={'data:audio/'+file.name.split('.')[1]+';base64,'+file.data}/><button type="button" onClick={clear}>Убрать</button></div>
}
export function Tools({id,m,warn}){
  const [result,set]=useState('')
  async function translate(e){
    const mode=e.target.value
    e.target.value=''
    set('…')
    try{set((await post('/chats/'+id+'/insight/',{mode,message:m.id})).text)}
    catch(err){set('');warn(err.message)}
  }
  return <>
    {!m.file?.startsWith("voice.")&&<select aria-label="Перевести сообщение" defaultValue="" onChange={translate}><option value="" disabled>Перевод</option><option value="ru">Русский</option><option value="uz">O‘zbek</option><option value="en">English</option></select>}
    {result&&<button className="translated" onClick={()=>set('')}>{result} ×</button>}
  </>
}
export function Rating({chat,refresh,warn}){
  return <div className="stars">Оцените помощь {Array.from({length:5},(_,i)=><button type="button" key={i} aria-label={'Оценка '+(i+1)} className={chat.rating>i?'lit':''} onClick={async()=>{
    try{await post('/chats/'+chat.id+'/rate/',{stars:i+1});refresh()}catch(e){warn(e.message)}
  }}>★</button>)}</div>
}
export function Brief({chat,lead,closed,warn}){
  const [text,set]=useState('')
  async function ask(mode){
    set('Подготовка…')
    try{set((await post('/chats/'+chat.id+'/insight/',{mode})).text)}catch(e){set('');warn(e.message)}
  }
  return <div className="brief">
    {chat.rating&&<p>Оценка клиента: ★ {chat.rating}/5</p>}
    <button disabled={text==='Подготовка…'} onClick={()=>ask('brief')}>✧ Резюме и тон клиента</button>
    {closed&&lead&&<button disabled={text==='Подготовка…'} onClick={()=>ask('solution')}>В черновики базы знаний</button>}
    {text&&<p>{text}</p>}
  </div>
}