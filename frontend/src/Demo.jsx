import {useEffect,useState} from "react"
const issues=[
 ["Вход","Не приходит код входа","Проверьте папку со спамом и повторите запрос."],
 ["Оплата","Платёж списан дважды","Проверим обе операции и сообщим результат."],
 ["Доставка","Где мой заказ?","Статус доступен в разделе заказов."],
 ["Возврат","Как вернуть покупку?","Откройте заказ и выберите оформление возврата."],
 ["Профиль","Как сменить почту?","Подтвердите новый адрес в настройках."]
]
const agents="Алишер Мадина Николай Малика Илья Ольга Азиз Лола Мария Тимур Руслан Лилия Максим Сабина Диана".split(" ")
function make(id,time){
  const spike=id>=800&&id<840
  const [category,q,a]=issues[spike?0:Math.floor(Math.random()*issues.length)]
  const stage=id>1000?0:id%7===0?1:id%11===0?0:2
  return {id,category,time,stage,agent:agents[(id*id+id*3+Math.floor(id/7))%15],
    customer:"Клиент "+(id%350+1),q,a,spike,stars:id%8===0?2:4+id%2,rule:id%9===0}
}
function seed(){
  const end=Date.now()
  return Array.from({length:1000},(_,i)=>make(i+1,end-(999-i)*2592000)).reverse()
}
export default function Demo(){
  const [rows,update]=useState([]),[active,run]=useState(false),[filter,pick]=useState(""),[page,go]=useState(0)
  useEffect(()=>{
    if(!active)return
    const timer=setInterval(()=>update(prev=>[make(prev[0].id+1,Date.now()),...prev.map((x,i)=>i<2?{...x,stage:Math.min(2,x.stage+1)}:x)].slice(0,1500)),4000)
    return ()=>clearInterval(timer)
  },[active])
  const selected=rows.filter(x=>!filter||filter===x.agent)
  return <div className="ops"><b>ДЕМО-РЕЖИМ · вымышленные данные</b>
    <button onClick={()=>{update(seed());run(true);go(0);pick("")}}>{rows.length?"Перезапустить":"Запустить демонстрацию"}</button>
    {rows.length>0&&<>
      <button onClick={()=>run(!active)}>{active?"Пауза":"Продолжить"}</button>
      <button onClick={()=>{run(false);update([])}}>Завершить</button>
      <p>{rows.length} обращений · 350 клиентов · 15 сотрудников</p>
      <p>Сбой входа: {rows.filter(x=>x.spike).length} обращений · Повышений приоритета: {rows.filter(x=>x.rule).length}</p>
      <select value={filter} onChange={e=>{pick(e.target.value);go(0)}}><option value="">Вся команда</option>{agents.map(x=><option key={x}>{x}</option>)}</select>
      <div>Решено: {selected.filter(x=>x.stage===2).length} из {selected.length}</div>
      <div><button disabled={!page} onClick={()=>go(page-1)}>Назад</button>{page+1}<button disabled={(page+1)*10>=selected.length} onClick={()=>go(page+1)}>Далее</button></div>
      {selected.slice(page*10,page*10+10).map(x=><section key={x.id}>
        <small>#{x.id} · {new Date(x.time).toLocaleString()} · {x.category}</small>
        <p>{x.customer}: {x.q}</p>{x.stage>0&&<p>{x.agent}: {x.a}</p>}
        <b>{["В очереди","В работе","Решено · ★ "+x.stars][x.stage]}</b>
      </section>)}
    </>}
  </div>
}
