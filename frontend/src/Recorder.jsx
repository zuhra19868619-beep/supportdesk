import {useState} from "react"
import {Voice,Preview} from "./Extras"
import {post} from "./api"

export default function Recorder({id,direct,done,warn,disabled}){
  const [file,set]=useState(null)
  const [text,write]=useState("")
  const [busy,lock]=useState(false)
  async function send(){
    if(busy||disabled)return
    lock(true)
    try{
      const path=id?"/chats/"+id+"/send/":"/chats/"
      const result=await post(path,{file,text:text.trim()||"Голосовое сообщение",direct:!!direct})
      set(null)
      done(result)
    }catch(e){warn(e.message)}
    finally{lock(false)}
  }
  return <>
    <Voice warn={warn} disabled={busy||disabled||Boolean(file)} ready={clip=>{set(clip);write('')}}/>
    {file&&<div className="clip" role="dialog" aria-label="Проверить запись">
      <b>Голосовое сообщение</b>
      <Preview file={file} clear={()=>{if(!busy)set(null)}}/>
      <textarea aria-label="Подпись к голосовому" placeholder="Добавьте подпись (необязательно)" maxLength={3000} value={text} onChange={e=>write(e.target.value)} onKeyDown={e=>e.stopPropagation()}/>
      <button type="button" disabled={busy||disabled} onClick={send}>Отправить запись</button>
    </div>}
  </>
}
