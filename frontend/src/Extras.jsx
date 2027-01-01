import {useState} from 'react'
import {post} from './api'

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