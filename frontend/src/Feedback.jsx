import {Tools} from "./Extras"
import {useEffect,useRef,useState} from 'react'
import {post} from './api'

const EMOJI=['👍','❤️','🙏','👎']
const HOLD_MS=450, MOVE_PX=8

export default function Feedback({id,m,refresh,warn}){
  const [open,setOpen]=useState(false)
  const [side,setSide]=useState({mode:'up',end:false,top:0})
  const [copied,mark]=useState(false)
  const [local,set]=useState(null)
  const root=useRef(null), trigger=useRef(null), panel=useRef(null), pending=useRef(false), byKey=useRef(false)
  const fresh=local?.snapshot===m
  const items=fresh?local.items:m.reactions||[]
  const mine=fresh?local.mine:m.mine||''
  const counts=EMOJI.map(e=>[e,items.filter(x=>x===e).length]).filter(x=>x[1])

  async function react(emoji){
    if(pending.current)return
    pending.current=true
    setOpen(false)
    try{
      const data=await post('/chats/'+id+'/react/',{message:m.id,emoji})
      set({snapshot:m,items:data.reactions,mine:data.mine??''});refresh()
    }catch(e){warn(e.message)}
    finally{pending.current=false}
  }

  function show(viaKey,y){
    const host=root.current?.closest('.msgBody')
    if(host){
      const r=host.getBoundingClientRect()
      // Above the bubble when its top is visible, below when its bottom is, otherwise next to the finger / cursor.
      const mode=r.top>96?'up':r.bottom<window.innerHeight-70?'down':y!=null?'at':'down'
      setSide({mode,end:r.left+230>window.innerWidth-8,top:Math.max(0,(y??r.top)-r.top-62)})
    }
    byKey.current=Boolean(viaKey)
    setOpen(true)
  }

  // Touch: hold the bubble. Desktop: right click. Scrolling, moving and selecting text never open the panel.
  useEffect(()=>{
    const host=root.current?.closest('.msgBody')
    if(!host)return
    let timer,start=null
    const stop=()=>{clearTimeout(timer);start=null}
    const down=e=>{
      if(e.pointerType==='mouse'||e.target.closest('button,select,audio,a,input,textarea'))return
      start={x:e.clientX,y:e.clientY}
      clearTimeout(timer)
      timer=setTimeout(()=>{
        if(!start||String(window.getSelection?.()||'').trim())return
        const y=start.y;start=null;show(false,y);navigator.vibrate?.(8)
      },HOLD_MS)
    }
    const move=e=>{if(start&&Math.hypot(e.clientX-start.x,e.clientY-start.y)>MOVE_PX)stop()}
    const menu=e=>{
      if(e.target.closest('button,select,audio,a,input,textarea')||String(window.getSelection?.()||'').trim())return
      e.preventDefault();show(false,e.clientY)
    }
    host.addEventListener('pointerdown',down)
    host.addEventListener('pointermove',move)
    host.addEventListener('pointerup',stop)
    host.addEventListener('pointercancel',stop)
    host.addEventListener('contextmenu',menu)
    document.addEventListener('scroll',stop,true)
    return()=>{
      stop()
      host.removeEventListener('pointerdown',down);host.removeEventListener('pointermove',move)
      host.removeEventListener('pointerup',stop);host.removeEventListener('pointercancel',stop)
      host.removeEventListener('contextmenu',menu);document.removeEventListener('scroll',stop,true)
    }
  },[])

  useEffect(()=>{
    if(!open)return
    if(byKey.current)panel.current?.querySelector('button')?.focus()
    const outside=e=>{if(!panel.current?.contains(e.target)&&!trigger.current?.contains(e.target))setOpen(false)}
    const key=e=>{
      if(e.key==='Escape'){e.preventDefault();setOpen(false);trigger.current?.focus()}
      if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
        const all=[...panel.current.querySelectorAll('button')], at=all.indexOf(document.activeElement)
        if(at<0)return
        e.preventDefault();all[(at+(e.key==='ArrowRight'?1:all.length-1))%all.length].focus()
      }
    }
    document.addEventListener('pointerdown',outside,true)
    document.addEventListener('keydown',key)
    return()=>{document.removeEventListener('pointerdown',outside,true);document.removeEventListener('keydown',key)}
  },[open])

  return <>
    <footer className="feedback" ref={root}>
      <Tools id={id} m={m} warn={warn}/>
      {counts.length>0&&<span className="reactRow" role="group" aria-label="Реакции">
        {counts.map(([e,n])=><button type="button" key={e} className={"reactChip"+(mine===e?" mine":"")} aria-pressed={mine===e}
          aria-label={e+' '+n+(mine===e?', ваша реакция. Нажмите, чтобы убрать':'. Нажмите, чтобы поставить')} onClick={()=>react(e)}>{e}<b>{n}</b></button>)}
      </span>}
      {m.text&&<button type="button" className="copyBtn" onClick={async()=>{try{await navigator.clipboard.writeText(m.text);mark(true);setTimeout(()=>mark(false),1800)}catch{warn('Выделите текст для копирования')}}}>{copied?'Скопировано':'Копировать'}</button>}
    </footer>
    <button type="button" ref={trigger} className={"reactTrigger"+(side.end?" end":"")} aria-haspopup="true" aria-expanded={open} aria-label="Поставить реакцию"
      onClick={e=>open?setOpen(false):show(e.detail===0)}>☺</button>
    {open&&<div ref={panel} className={"reactPanel "+side.mode+(side.end?" end":"")} style={side.mode==="at"?{top:side.top}:undefined} role="toolbar" aria-label="Выберите реакцию">
      {EMOJI.map(e=><button type="button" key={e} aria-pressed={mine===e} className={mine===e?"mine":""} aria-label={e+(mine===e?' (убрать)':'')} onClick={()=>react(e)}>{e}</button>)}
    </div>}
  </>
}
