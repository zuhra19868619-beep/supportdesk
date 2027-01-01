import Recorder from "./Recorder"
import { useState, useRef, useEffect, useLayoutEffect } from 'react'
import {api, post, signedIn, remember, remembered, leave} from './api'
import {Icon, Bot} from './Visual'
import Auth from './Auth'
import Knowledge from './Knowledge'
import './App.css'
import './Client.css'
import Manager from './Manager'
import {Rating} from "./Extras"
import Feedback from './Feedback'
import {download} from './download'
import VoicePlayer from "./VoicePlayer"

const done = chat => ['closed','resolved'].includes(chat?.status)
const time = at => new Date(at).toLocaleTimeString('ru', {hour:'2-digit',minute:'2-digit'})
const day = at => new Date(at).toLocaleDateString('ru',{day:'numeric',month:'short'})
const modes = {queue:'Менеджеру',ai:'ИИ',done:'Архив',all:'Все'}
function merge(a,b) {
  const map = new Map([...a,...b].map(m=>[m.id,m]))
  return [...map.values()].sort((x,y)=>x.id-y.id)
}
function Action({name,label,...props}) {
  return <button className="square" title={label} aria-label={label} {...props}><Icon name={name}/></button>
}

export default function App() {
  const [theme,themeSet] = useState(localStorage.getItem('supportdesk-theme') === 'dark' ? 'dark':'light')
  const [me,profile] = useState(null)
  const [menu,drawer] = useState(false)
  const [id,activate] = useState(remembered)
  const [chat,show] = useState(null)
  const [direct,contact] = useState(false)
  const [page,paginate] = useState(1)
  const [mode,filter] = useState('queue')
  const [search,find] = useState('')
  const [query,apply] = useState('')
  const [list,update] = useState({results:[],count:0})
  const [drafts,write] = useState({})
  const [busy,lock] = useState(false)
  const [error,warn] = useState('')
  const [offline,failed] = useState(false)
  const [refresh,bump] = useState(0)
  const [help,hint] = useState(false)
  const input = useRef(null)
  const feed = useRef(null)
  const stick = useRef(true)
  const manager = me?.role === 'manager'
  const key = id || (direct ? 'direct':'new')
  const text = drafts[key] || ''
  const [lookup,searchChat]=useState({id:null,q:''})
  const within=lookup.id===id?lookup.q:''
  const messages = chat?.messages || []
  const last = messages.at(-1)
  const human = chat ? !chat.ai : direct
  const closed = done(chat)
  const pending = chat?.ai && last?.role === 'user' && !closed
  const [now,setNow] = useState(Date.now)
  const refreshNow = () => bump(n=>n+1)

  useEffect(()=>{
    const escape=e=>{if(e.key==='Escape' && !document.querySelector('dialog[open]')){drawer(false)}}
    const storage=e=>{if(e.key==='refresh') location.reload()}
    window.addEventListener('keydown',escape)
    window.addEventListener('storage',storage)
    return ()=>{window.removeEventListener('keydown',escape);window.removeEventListener('storage',storage)}
  },[])
  useEffect(()=>{
    const timer=setTimeout(()=>apply(search),250)
    return ()=>clearTimeout(timer)
  },[search])
  useEffect(()=>{
    if(me || !signedIn) return
    let current=true
    api('/me/').then(data=>{if(current)profile(data)}).catch(e=>{if(current)warn(e.message)})
    return ()=>{current=false}
  },[me,refresh])

  useEffect(()=>{
    if(!me || manager) return
    let alive=true, timer
    async function poll() {
      try {
        const params=new URLSearchParams({page,mode:manager ? mode:'all',q:query})
        const data=await api('/chats/?'+params)
        if(alive){update(data);setNow(Date.now());failed(false)}
      } catch(e) {
        if(alive && e.status===404 && page>1) paginate(1)
        else if(alive) failed(true)
      } finally { if(alive)timer=setTimeout(poll,document.hidden ? 18000 : 5200) }
    }
    poll()
    return ()=>{alive=false;clearTimeout(timer)}
  },[me,manager,page,mode,query,refresh])

  useEffect(()=>{
    if(!id || !me || manager) return
    let alive=true,timer
    async function poll() {
      try {
        const data=await api('/chats/'+id+'/')
        if(!alive)return
        show(old=>{
          if(!old || old.id!==id) return data
          return {...data, messages:merge(old.messages,data.messages),
            more:old.messages.length ? old.more && data.more : data.more}
        })
        failed(false)
      } catch(e) {
        if(!alive)return
        if(e.status===404){activate(0);remember(0);show(null)}
        else failed(true)
      } finally { if(alive)timer=setTimeout(poll,document.hidden ? 15000:2300) }
    }
    poll()
    return ()=>{alive=false;clearTimeout(timer)}
  },[id,me,manager,refresh])

  const streamVisible = Boolean(me && (id ? chat : !manager))
  useLayoutEffect(()=>{
    const el=feed.current
    if(!el) return
    const observer=new ResizeObserver(()=>{
      if(stick.current) el.scrollTop=el.scrollHeight
    })
    observer.observe(el)
    return ()=>observer.disconnect()
  },[id,streamVisible])

  useLayoutEffect(()=>{
    if(feed.current && stick.current) feed.current.scrollTop=feed.current.scrollHeight
  },[id,last?.id,help])
  useLayoutEffect(()=>{
    if(input.current){
      input.current.style.height='auto'
      input.current.style.height=Math.min(input.current.scrollHeight,128)+'px'
    }
  },[text,closed,id,me])

  function select(next=0,toManager=false) {
    if(busy)return
    drawer(false);warn('');hint(false)
    if(next!==id)show(null)
    stick.current=true
    remember(next);activate(next);contact(toManager)
    if(!next) {find('');paginate(1)}
    if(window.innerWidth>760) input.current?.focus()
  }
  function changeMode(value) {
    paginate(1);filter(value);find('')
  }
  async function route(value) {
    if(busy)return
    drawer(false)
    if(!id) return select(0,true)
    if(!manager && human && !closed){input.current?.focus();return}
    lock(true);warn('')
    try {
      const data=await post('/chats/'+id+'/route/',{mode:value})
      show(old=>({...old,...data}))
      if(manager)changeMode(value==='ai'?'ai':done(data)?'done':'queue')
      stick.current=true
      refreshNow()
    } catch(e){warn(e.message)}
    finally{lock(false)}
  }
  async function send(event) {
    event.preventDefault()
    if(!text.trim() || busy || closed || (id&&!chat))return
    lock(true);warn('');stick.current=true
    try {
      if(!id){
        const data=await post('/chats/',{text:text.trim(),direct})
        remember(data.id);activate(data.id);show(data)
        paginate(1);find('')
      } else {
        const item=await post('/chats/'+id+'/send/',{text:text.trim()})
        show(old=>({...old,messages:merge(old.messages,[item]),...(manager?{ai:false,status:'in_progress'}:{})}))
        if(manager && mode==='ai')changeMode('queue')
      }
      write(old=>({...old,[key]:''}));refreshNow()
    } catch(e){warn(e.message)}
    finally{lock(false)}
  }
  async function older(){
    const node=feed.current, height=node.scrollHeight
    lock(true)
    try{
      const data=await api('/chats/'+id+'/?before='+messages[0].id)
      show(old=>({...old,more:data.more,messages:merge(data.messages,old.messages)}))
      requestAnimationFrame(()=>{node.scrollTop+=node.scrollHeight-height})
    }catch(e){warn(e.message)}
    finally{lock(false)}
  }

  if(!signedIn) return <Auth theme={theme}/>
  if(!me) return <div className={'desk entry '+theme}><section className="auth">
    {error ? <><p role="alert">{error}</p>
      <button className="text" onClick={()=>{warn('');refreshNow()}}>Повторить</button>
      <button className="text" onClick={leave}>Выйти</button></> : 'Открываем аккаунт…'}
  </section></div>

  if(manager) return <Manager me={me}/>

  const agentButton = <button className="outline" disabled={busy} onClick={()=>route('manager')}><Icon name="agent"/>Связаться с менеджером</button>
  const newButton = <button className="primary" disabled={busy} onClick={()=>select()}><Icon name="plus"/>Новый чат</button>

  return <div className={'desk client '+theme}>
    {menu && <button aria-label="Закрыть меню" className="shade" onClick={()=>drawer(false)}/>}
    <aside className={menu?'open':''}>
      <div className="brand"><i><Icon name="chat" size={24}/></i>Support<span>Desk</span>
        <Action name="close" label="Скрыть" onClick={()=>drawer(false)}/></div>
      {manager ? <>
        <Knowledge request={api}/>
        <div className="modes">{Object.entries(modes).map(([value,name])=><button key={value}
          aria-pressed={value===mode} onClick={()=>changeMode(value)}>{name}</button>)}</div>
      </> : <>{newButton}{agentButton}</>}
      <div className="section">{manager ? 'Обращения':'Мои чаты'} <span>{list.count}</span></div>
      {(manager || list.count>4 || search || query) && <label className="search"><Icon name="search" size={17}/><input type="search" placeholder="Найти чат" aria-label="Найти чат" value={search} onChange={e=>{find(e.target.value);paginate(1)}}/></label>}
      <div className="history">
        {!list.results.length && <div className="empty">{query?'Ничего не найдено':manager?'В этом разделе пока нет чатов':'Здесь появятся ваши чаты после первого сообщения.'}</div>}
        {list.results.map(c=><button key={c.id} disabled={busy} className={'row '+(id===c.id?'selected':'')} onClick={()=>select(c.id)}>
          <div><b>{c.title}</b><time>{day(c.at)===day(now) ? time(c.at):day(c.at)}</time></div>
          <span>{c.last}</span>
          <small className={manager && c.waiting?'attention':''}>#{c.id} · {done(c)?'Завершён':c.ai?'ИИ':manager&&c.waiting?'Ждёт ответа':'Менеджер'}{manager && ' · '+c.owner}</small>
        </button>)}
      </div>
      {(list.next || list.previous) && <div className="pages">
        <Action name="back" label="Предыдущая" disabled={!list.previous} onClick={()=>paginate(page-1)}/>
        {page}<Action name="arrow" label="Следующая" disabled={!list.next} onClick={()=>paginate(page+1)}/></div>}
      <footer>
        <div className="account">
          <span>{me.username}</span><Action name="exit" label="Выйти" onClick={leave}/>
          <Action name={theme==='light'?'night':'day'} label="Сменить тему" onClick={()=>{
            const next=theme==='dark'?'light':'dark'
            localStorage.setItem('supportdesk-theme',next);themeSet(next)
          }}/>
        </div>
      </footer>
    </aside>

    <main>
      <header className="top">
        <Action name="menu" label="Меню чатов" onClick={()=>drawer(true)}/>
        <div className="portrait">{manager || human ? <Icon name={manager?'user':'agent'}/> : <Bot/>}</div>
        <div className="subject">
          <strong>{manager ? chat ? chat.owner+' · #'+id:'Панель менеджера' : human?'Поддержка':'SupportDesk'}</strong>
          <small>{manager&&!id?'Обращения клиентов':closed?'Чат завершён':!human?'ИИ-помощник':!chat?'Новый чат с менеджером':chat.status==='in_progress'?'Менеджер подключён':'Ожидаем менеджера'}</small>
        </div>
        {!manager && <>
          {(!human || closed) && <button className="handoff" disabled={busy} onClick={()=>route('manager')}><Icon name="agent" size={17}/>Менеджер</button>}
          <Action name="plus" label="Начать новый чат" disabled={busy} onClick={()=>select()}/>
        </>}
        {manager && chat && <select aria-label="Управление чатом" disabled={busy} value="" onChange={e=>route(e.target.value)}>
          <option value="" disabled>Действия</option>
          <option value="manager">{closed?'Открыть снова':'Взять в работу'}</option>
          {!closed && <option value="ai">Передать ИИ</option>}
          {!closed && <option value="resolved">Решено</option>}
          {!closed && <option value="closed">Закрыть</option>}
        </select>}
      </header>
      {chat&&<details className="lookup" key={id}><summary>Поиск в чате · №{id}</summary>
        <input aria-label="Поиск в загруженных сообщениях" placeholder="Поиск в загруженных сообщениях" value={within} onChange={e=>searchChat({id,q:e.target.value})}/>
        {within&&<small>Найдено: {messages.filter(x=>x.text.toLowerCase().includes(within.toLowerCase())).length}</small>}
      </details>}
      {(error || offline) && <div className="notice" role="alert">{error || 'Нет связи. Пробуем снова…'}<button onClick={()=>{warn('');refreshNow()}}>Повторить загрузку</button></div>}
      {(id && !chat) ? <div className="middle">Загрузка чата…</div> : manager&&!id ?
        <div className="middle"><Icon name="chat" size={36}/><h2>Обращения клиентов</h2>
          <p>Откройте диалог, чтобы увидеть историю и ответить.</p>
          <button className="primary" onClick={()=>{if(list.results[0])select(list.results[0].id);else {changeMode('all');drawer(true)}}}>{list.results.length?'Открыть первое обращение':'Все обращения'}</button>
        </div> : <>
        <section className="stream" ref={feed} onScroll={e=>{
          const el=e.currentTarget;stick.current=el.scrollHeight-el.clientHeight-el.scrollTop<110
        }}>
          {!id ? <div className="welcome">
            <div className="art"><span>✦</span>{direct?<Icon name="agent" size={56}/>:<Bot big/>}<span>✦</span></div>
            <div className="greeting">Здравствуйте, {me.username}!</div>
            <h1>{direct?'Напишите менеджеру':'Чем помочь?'}</h1>
            <p>{direct?'Ваше первое сообщение попадёт в очередь менеджера. Ответ появится здесь.':'Я ИИ-помощник SupportDesk. Подскажу решение или подключу специалиста прямо здесь.'}</p>
            {!direct&&<div className="quick">{['Проверить заказ','Вопрос об оплате','Оформить возврат'].map((label,i)=><button key={label} onClick={()=>{
              write(old=>({...old,[key]:['Как узнать статус моего заказа?','Подскажите, как оплатить заказ?','Как оформить возврат товара?'][i]}));input.current?.focus()
            }}><Icon name={['search','spark','back'][i]}/>{label}</button>)}</div>}
            <div className="prompts">
              {direct?<button onClick={()=>select()}><Icon name="spark" size={17}/>Вернуться к ИИ</button>:<>
                <button onClick={()=>hint(!help)}><Icon name="chat" size={17}/>Как работает чат?</button>
                <button onClick={()=>route('manager')}><Icon name="agent" size={17}/>Позвать менеджера</button>
              </>}
            </div>
            {help&&!direct&&<p>Один вопрос — один чат. Кнопка «+» откроет новый. Если нужна помощь человека, передайте менеджеру текущую переписку.</p>}
          </div> : <div className="thread" role="log" aria-label="Сообщения">
            {chat.more && <button className="text" disabled={busy} onClick={older}>Загрузить предыдущие</button>}
            {!chat.more && chat.description && chat.description!==messages[0]?.text && <div className="original"><b>{chat.title}</b><p>{chat.description}</p></div>}
            {messages.map((m,i)=>{
              if(within&&!m.text.toLowerCase().includes(within.toLowerCase()))return null
              const mine=m.role===(manager?'manager':'user')
              return <div key={m.id}>
                {(!i||day(messages[i-1].at)!==day(m.at))&&<div className="stamp">{day(m.at)}</div>}
                {m.role==='system'?<div className="stamp">{m.text} · {time(m.at)}</div>:
                  <article className={mine?'mine':''}>
                    {!mine&&<i>{m.role==='ai'?<Bot/>:<Icon name={m.role==='manager'?'agent':'user'} size={17}/>}</i>}
                    <div className="bubble msgBody">
                      {!mine&&<b>{m.role==='ai'?'ИИ-помощник':m.role==='manager'?'Менеджер':chat.owner}</b>}
                      {(!m.voice||m.text!=="Голосовое сообщение")&&<div>{m.text}</div>}
                      {m.voice&&<VoicePlayer id={id} m={m} warn={warn} at={time(m.at)} mine={m.role==="user"}/>}
                      <Feedback id={id} m={m} refresh={refreshNow} warn={warn}/>
                      {m.file&&!m.voice&&<button className="text" onClick={()=>download(id,m.id).catch(e=>warn(e.message))}>Скачать · {m.file}</button>}
                      {!m.voice&&<time>{time(m.at)}</time>}
                    </div>
                  </article>}
              </div>
            })}
            {pending&&<div className="typing">{now-new Date(last.at).getTime()<35000?'ИИ ищет ответ в базе знаний…':'Ответ задерживается. Можно обратиться к менеджеру.'}</div>}
          </div>}
        </section>
        <div className="bottom">
          {chat&&!closed&&<div className="journey"><span>✓ Вопрос принят</span><span>{human?(chat.status==='in_progress'?'Менеджер в чате':'Менеджер приглашён'):'ИИ-помощник'}</span><span>№{id}</span></div>}
          {chat&&(closed||chat.rating_requested)&&<Rating chat={chat} refresh={refreshNow} warn={warn}/>}
          {closed ? <div className="end">{agentButton}{newButton}</div> :
          <form className="compose" onSubmit={send}>
            <textarea ref={input} aria-label="Сообщение" maxLength={3000} rows={1} placeholder={manager?'Ответить клиенту…':human?'Напишите менеджеру…':'Напишите сообщение…'}
              value={text} readOnly={busy} onChange={e=>write({...drafts,[key]:e.target.value})}
              onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing&&window.matchMedia('(pointer:fine)').matches){e.preventDefault();e.currentTarget.form.requestSubmit()}}}/>
            {text.trim()?<button className="send" aria-label="Отправить" disabled={busy||!text.trim()}>{busy?'…':<Icon name="up" size={23}/>}</button>
              :<Recorder key={key} id={id} direct={direct} warn={warn} disabled={busy} done={result=>{
                if(!id){remember(result.id);activate(result.id);show(result);paginate(1)}
                stick.current=true;refreshNow()
              }}/>}
          </form>}
          {!closed&&<small>{manager?(chat.ai?'Ваш ответ отключит ИИ в этом чате.':'Сообщение получит клиент.') : 'Не отправляйте пароли и коды подтверждения.'}</small>}
        </div>
      </>}
    </main>
  </div>
}
