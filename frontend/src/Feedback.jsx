import {Tools} from "./Extras"
import {useState} from 'react'
import {post} from './api'
export default function Feedback({id,m,refresh,warn}){
  const [open,toggle]=useState(false)
  const [copied,mark]=useState(false)
  const [local,set]=useState(null)
  const values=local?.snapshot===m ? local.items : m.reactions||[]
  async function react(emoji){
    toggle(false)
    try{
      const data=await post('/chats/'+id+'/react/',{message:m.id,emoji})
      set({snapshot:m,items:data.reactions});refresh()
    }catch(e){warn(e.message)}
  }
  return <footer className="feedback">
    <Tools id={id} m={m} warn={warn}/>
    <button type="button" aria-expanded={open} aria-label="Оставить реакцию" onClick={()=>toggle(!open)}>{values.length?Array.from(new Set(values)).map(x=>x+(values.filter(v=>v===x).length>1?values.filter(v=>v===x).length:'')).join(' '):'♡ +'}</button>
    {open?['👍','❤️','🙏','👎'].map(x=><button type="button" key={x} onClick={()=>react(x)}>{x}</button>):m.text&&<button type="button" onClick={async()=>{try{await navigator.clipboard.writeText(m.text);mark(true);setTimeout(()=>mark(false),1800)}catch{warn('Выделите текст для копирования')}}}>{copied?'Скопировано':'Копировать'}</button>}
  </footer>
}
