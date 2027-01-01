import AssistantChat from "./AssistantChat"
import StaffSecurityPanel from "./StaffSecurityPanel"
import useCopilotPosition from "./useCopilotPosition"
import DraftTools from "./DraftTools"; import Recorder from "./Recorder"
import {useCallback, useEffect, useRef, useState} from 'react'
import {
  Search, Bell, ChevronDown, MessageSquare, Inbox, Users, Layers, Copy, BookOpen, ChartColumn,
  Sparkles, Play, Check, Clock, SlidersHorizontal, ArrowDownUp, Info, Ellipsis, Send, Smile,
  Paperclip, ChevronLeft, ChevronRight, Menu, X, Tag, ListChecks, UserRound, UserRoundPlus,
  CircleDot, Calendar, RefreshCw, StickyNote, Zap, Bookmark, LogOut, Plus, Pencil, Trash2,
  CheckCheck, Folder, ArrowLeft, Headphones, Filter
} from 'lucide-react'
import {api,post,leave,remember,remembered} from './api'
import {Brief} from "./Extras"
import Feedback from './Feedback'
import {download} from './download'
import VoicePlayer from "./VoicePlayer"
import Knowledge from './Knowledge'
import './Manager.css'

const states={new:'Новая',in_progress:'В работе',resolved:'Решено',closed:'Закрыто'}
import {Tone,Badge} from "./Advice"
import {warning,draftTone} from "./warning"
import Control from "./Control"
import Tokens from "./Tokens"
import AgentLog from "./AgentLog"
import {Clients,Quality,Lab,Studio} from "./Suite"
import Demo from "./Demo"
const pages={workforce:"Смены и распределение",grants:"Права аналитика",reviews:"Проверки диалогов",demo:"Демо-режим",rules:"Автоматизации",quality:"Контроль качества",versions:"Версии и черновики",incidents:"Инциденты",monitor:"Мониторинг",usage:"Использование ИИ",tokens:"Расход токенов",agentlog:"Журнал ИИ-агента",clients:"Клиенты и память ИИ",aiquality:"Контроль качества ИИ",lab:"Лаборатория ИИ",studio:"Студия агентов",audit:"Журнал действий"}
const sections={...pages,securityJournal:'Журнал безопасности',staffSecurity:'Почта сотрудников',aiSettings:'Настройки ИИ',create:'Создать менеджера',team:'Команда',categories:'Категории',templates:'Шаблоны ответов',reports:'ИИ-помощник менеджера',stats:'Аналитика',tasks:'Задачи',filter:'Фильтры',assign:'Передать обращение',task:'Создать задачу',tag:'Добавить тег',profile:'Профиль',more:'Действия'}
const initial={mine:0,unread:0,status:'',category:'',agent:'',q:'',old:0,page:1}
const day=v=>new Date(v).toLocaleDateString('ru',{day:'numeric',month:'short'})
const time=v=>new Date(v).toLocaleTimeString('ru',{hour:'2-digit',minute:'2-digit'})
const stamp=v=>day(v)+' · '+time(v)
const duration=s=>s==null?'—':s<60?s+' с':(s>=3600?Math.floor(s/3600)+' ч ':'')+Math.floor(s%3600/60)+' мин'
const hour=()=>new Date().getHours()
function Button({icon:Icon,label,...props}){
  return <button type="button" className="mx-icon" title={label} aria-label={label} {...props}><Icon/></button>
}
function Avatar({name}){
  return <span className="mx-avatar">{name?.slice(0,1).toUpperCase()||'?'}</span>
}
function Trend({series}){
  const data=series.filter(x=>x!=null)
  if(!data.length)return null
  const max=Math.max(...data,1)
  const points=series.map((n,i)=>i*16+','+(29-(n||0)*24/max)).join(' ')
  return <svg className="mx-trend" viewBox="0 0 96 34" preserveAspectRatio="none"><polyline points={points} fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round"/></svg>
}
function Metrics({stats:s,act}){
  if(!s)return <div className="mx-metrics"/>
  const cards=[
    ['new',MessageSquare,s.counts.new,'Новых','+'+s.new.at(-1)+' сегодня'],
    ['in_progress',Play,s.counts.in_progress,'В работе','Из новых за неделю: '+s.in_progress.reduce((a,b)=>a+b,0)],
    ['resolved',Check,s.counts.resolved,'Решено','+'+s.resolved.reduce((a,b)=>a+b,0)+' за неделю'],
    ['response',Clock,duration(s.average),'Среднее время ответа','Первый ответ команды'],
  ]
  return <div className="mx-metrics">{cards.map(([k,Icon,n,title,note])=>
    <button key={k} onClick={()=>act(k)} className={'mx-card '+k} title={note}>
      <i><Icon/></i><span><strong>{n}</strong>{title}<small>{note}</small></span><Trend series={s[k]}/>
    </button>)}</div>
}
function useData(url,revision,delay,onError){
  const [result,set]=useState({})
  useEffect(()=>{
    let live=true,timer
    if(!url)return
    async function fetchData(){
      try{
        const data=await api(url)
        if(live)set({url,data})
      }catch(err){if(live)onError(err.message,err.status)}
      finally{if(live)timer=setTimeout(fetchData,document.hidden?30000:delay)}
    }
    fetchData()
    return ()=>{live=false;clearTimeout(timer)}
  },[url,revision,delay,onError])
  return url && result.url===url?result.data:null
}

export default function Manager({me}){
  const [filter,set]=useState(initial)
  const [query,search]=useState('')
  const [rev,refresh]=useState(0)
  const [error,warn]=useState('')
  const [selected,pick]=useState(()=>me.chief?remembered():0)
  const [panel,open]=useState('')
  const [menu,drawer]=useState(false)
  const [mobile,screen]=useState('list')
  const [edit,choose]=useState(null)
  const [drafts,write]=useState({})
  const [notes,annotate]=useState({})
  const [attachments,attach]=useState({})
  const [busy,lock]=useState(false)
  const [emoji,showEmoji]=useState(false)
  const [past,prepend]=useState({})
  const [notice,tell]=useState('')
  const [now,tick]=useState(hour)
  const library=useRef(null),newArticle=useRef(null),kbTools=useRef(null)
  const [assistantPrompt,stagePrompt]=useState(null)
  const [writing,working]=useState('')
  const feed=useRef(null),input=useRef(null),file=useRef(null),find=useRef(null),stick=useRef(true)
  const list=useData('/desk/?'+new URLSearchParams(filter),rev,5500,warn)
  const overview=useData('/desk/overview/',rev,12000,warn)
  const lead=!!me.chief
  const first = lead?list?.results[0]?.id:0
  const [compact, setCompact] = useState(()=>window.matchMedia('(max-width:760px)').matches)
  useEffect(()=>{
    const media=window.matchMedia('(max-width:760px)')
    const update=()=>setCompact(media.matches)
    media.addEventListener('change',update)
    return ()=>media.removeEventListener('change',update)
  },[])
  useEffect(()=>{
    if(!compact && !selected && first && !filter.unread) {
      const handle=requestAnimationFrame(()=>pick(first))
      return ()=>cancelAnimationFrame(handle)
    }
  },[first,selected,compact,filter.unread])
  const id=compact && mobile==='list' ? 0 : selected
  const base='/chats/'+id+'/'
  const chatError=useCallback((message,status)=>{
    if(status===404||status===403){
      remember(0);pick(0);screen('list');refresh(v=>v+1)
    }else warn(message)
  },[])
  const chat=useData(id?base:null,rev,3000,chatError)
  const {team=[],categories=[],templates=[],tasks=[],stats}=overview||{}
  const closed=['closed','resolved'].includes(chat?.status)
  const draft=drafts[id]||'', note=notes[id]||'',upload=attachments[id]
  const older=past.id===id?past.rows:[]
  const mood=chat?.messages?.findLast(x=>x.role==="user")
  const rows=Array.from(new Map([...older,...(chat?.messages||[])].map(m=>[m.id,m])).values())
  const last=rows.at(-1)?.id
  const statusCount=list?.counts||{}
  const count=Object.values(statusCount).reduce((a,b)=>a+b,0)
  const lastTask=tasks.find(t=>!t.author__username)
  const taskId=lastTask?.id
  const taskTicket=lastTask?.ticket_id
  useEffect(()=>{
    if(!taskId)return
    const message='Менеджер нужен в обращении #'+taskTicket+' · См. «Задачи»'
    const timer=setTimeout(()=>tell(message),0)
    const end=setTimeout(()=>tell(current=>current===message?'':current),6000)
    return ()=>{clearTimeout(timer);clearTimeout(end)}
  },[taskId,taskTicket])
  const agent=u=>u.id===me.id?'Вы':u.name
  const title=filter.mine?'Мои обращения':filter.unread?'Непрочитанные':'Обращения'
  const [assistant,setAssistant]=useState(false)
  const {dock,grip}=useCopilotPosition(assistant)
  function modal(key=''){choose(null);open(key);drawer(false);showEmoji(false);stagePrompt(null)}
  function reload(){refresh(v=>v+1)}
  function info(text){tell(text);setTimeout(()=>tell(''),2500)}
  function select(next){
    if(busy)return
    pick(next);remember(next);screen('chat');modal();stick.current=true
  }
  function narrow(changes,reset=false){
    if(busy)return
    if(reset)search('')
    set(f=>({...reset?initial:f,page:1,...changes}))
    pick(0);remember(0);screen('list');modal();stick.current=true
  }
  useEffect(()=>{
    const t=setTimeout(()=>{if(query!==filter.q){set(f=>({...f,q:query,page:1}));pick(0);remember(0);screen('list')}},280)
    return ()=>clearTimeout(t)
  },[query,filter.q])
  useEffect(()=>{
    const t=setInterval(()=>tick(hour()),60000)
    const key=e=>{
      if(e.key==='Escape'&&!document.querySelector('dialog[open]')){open('');drawer(false);showEmoji(false);screen(s=>s==='info'?'chat':s)}
    }
    window.addEventListener('keydown',key)
    return ()=>{clearInterval(t);window.removeEventListener('keydown',key)}
  },[])
  useEffect(()=>{
    if(feed.current && stick.current)feed.current.scrollTop=feed.current.scrollHeight
  },[last,id,mobile])
  async function run(fn){
    if(busy)return
    lock(true);warn('')
    try{await fn();reload()}
    catch(e){warn(e.message)}
    finally{lock(false)}
  }
  function change(field,value,done){
    return run(async()=>{
      await post('/desk/'+id+'/change/',{field,value,done})
      if(field==='note')annotate(old=>({...old,[id]:''}))
      if(field==='assigned')info('Назначение обновлено')
      modal()
    })
  }
  function createManager(e){
    e.preventDefault()
    const values=Object.fromEntries(new FormData(e.currentTarget))
    run(async()=>{
      await post('/team/settings/',values)
      modal('team')
      info('Менеджер создан. При первом входе потребуется код из письма.')
    })
  }
  function setAI(){
    if(overview.enabled&&!window.confirm('Отключить автоответы во всех чатах? После включения ИИ будет отвечать в новых чатах.'))return
    run(async()=>{await post('/team/settings/',{enabled:!overview.enabled});modal()})
  }
  function sample(){
    assist('шаблон',async()=>{
      const data=await post('/desk/write/',{kind:'sample',text:'Первое обращение клиента'})
      choose({title:'Первый ответ',body:data.text})
    })
  }
  function claim(ticket){
    run(async()=>{
      try{await post('/claim/'+ticket+'/',{})}catch(e){reload();throw e}
      pick(ticket);remember(ticket);screen('chat');modal();stick.current=true
    })
  }
  const toneHint=draftTone(draft||'')
  function ai(){
    if(!chat||closed)return
    run(async()=>{await post(base+'route/',{mode:chat.ai?'manager':'ai'});modal()})
  }
  function insert(text){
    write(old=>({...old,[id]:((old[id]||'')+text).slice(0,3000)}))
    modal();screen('chat');input.current?.focus()
  }
  function assist(label,fn){
    run(async()=>{
      working(label)
      try{await fn()}finally{working('')}
    })
  }
  function suggest(comment){
    if(!chat||closed||busy)return
    if(draft)return info("Для готового текста используйте смягчение тона.")
    assist('ответ',async()=>{
      const data=await post('/desk/'+id+'/draft/',{comment})
      write(old=>old[id]?old:({...old,[id]:data.text.slice(0,3000)}))
      info(data.grounded?'Проверьте черновик перед отправкой':'В базе нет точного ответа. Вставлен нейтральный шаблон.')
      screen('chat')
    })
  }
  function teamDraft(mode,field){
    if(mode==='note' && note && !window.confirm('Заменить текст заметки?'))return
    assist(mode==='task'?'задачу':'заметку',async()=>{
      const data=await post('/desk/'+id+'/draft/',{mode})
      if(field && field.isConnected)field.value=data.text
      if(mode==='note')annotate(old=>({...old,[id]:data.text}))
    })
  }
  function templateDraft(form){
    const field=form.elements.body
    const text=field.value.trim()||form.elements.title.value.trim()
    if(text.length<3){warn('Впишите тему или тезисы ответа.');return}
    assist('шаблон',async()=>{
      const data=await post('/desk/write/',{kind:'template',text})
      if(field.isConnected && (!field.value || window.confirm('Применить этот вариант?\n\n'+data.text)))field.value=data.text
    })
  }
  function send(e){
    e.preventDefault()
    if(!chat||closed||(!draft.trim()&&!upload))return
    if(warning(draft)&&!confirm(warning(draft)+" Отправить оригинал?"))return
    run(async()=>{
      await post(base+'send/',{text:draft.trim()||'Вложение',file:upload})
      write(old=>({...old,[id]:''}));attach(old=>({...old,[id]:null}));stick.current=true;showEmoji(false)
    })
  }
  function loadFile(e){
    const f=e.target.files[0]
    e.target.value=''
    if(!f)return
    if(!f.size||f.size>1500000||!/[.](pdf|txt|png|jpe?g)$/i.test(f.name))return warn('Выберите PDF, TXT, PNG или JPEG до 1,5 МБ.')
    const reader=new FileReader()
    reader.onerror=()=>warn('Не удалось прочитать файл')
    reader.onload=()=>attach(old=>({...old,[id]:{name:f.name.replace(/[^a-zа-яё0-9_. ()-]/gi,'_').slice(-155).replace(/\.[^.]+$/,ext=>ext.toLowerCase()),data:reader.result.split(',')[1]}}))
    reader.readAsDataURL(f)
  }
  function more(){
    run(async()=>{
      const el=feed.current, height=el.scrollHeight
      const data=await api(base+'?before='+rows[0].id)
      prepend({id,rows:[...data.messages,...rows],more:data.more})
      requestAnimationFrame(()=>{el.scrollTop+=el.scrollHeight-height})
    })
  }
  function copy(text){
    navigator.clipboard.writeText(text).then(()=>info('Скопировано')).catch(()=>warn('Копирование недоступно'))
  }
  function catalog(e){
    e.preventDefault()
    const values=Object.fromEntries(new FormData(e.currentTarget))
    const url=panel==='templates'?'/reply-templates/':'/manage-categories/'
    run(async()=>{await api(url+(edit?.id?edit.id+'/':''),{method:edit?.id?'PATCH':'POST',body:JSON.stringify(values)});choose(null);info('Сохранено')})
  }
  function remove(item){
    if(!window.confirm('Удалить «'+(item.name||item.title)+'»?'))return
    run(async()=>{await api((panel==='templates'?'/reply-templates/':'/manage-categories/')+item.id+'/',{method:'DELETE'});choose(null)})
  }
  const statusPicker=chat&&<select aria-label="Статус" disabled={busy} className={'mx-status '+chat.status} value={chat.status} onChange={e=>change('status',e.target.value)}>
    {Object.entries(states).map(([k,label])=><option value={k} key={k}>{label}</option>)}
  </select>
  const agents=team.map(u=><option key={u.id} value={u.id}>{agent(u)}</option>)
  const cats=categories.map(c=><option key={c.id} value={c.id}>{c.name}</option>)
  const nav=[['all',MessageSquare,'Обращения',stats?.counts.new],['mine',Inbox,'Мои обращения',list?.mine],['team',Users,'Команда'],['categories',Layers,'Категории'],['templates',Copy,'Шаблоны ответов'],['stats',ChartColumn,'Аналитика'],['tasks',ListChecks,'Задачи',tasks.length]]
  function assistantNavigate(section,{prompt,value}={}){
    if (section==="all" || section==="mine"){
      narrow({mine:Number(section==="mine")},true)
    }else if (section==="search"){
      modal();focusSearch()
    }else if (section==="chatInfo"){
      if(chat){modal();screen("info");requestAnimationFrame(()=>document.querySelector(".mx-info")?.focus({preventScroll:true}))}
    }else if (section==="chatActions" && chat){
      modal("more")
    }else if (["knowledgeExample","knowledgeDraft","knowledgeSearch"].includes(section)){
      if(!lead)return false
      modal()
      return kbTools.current?.run(section,value)
    }else if (section==="knowledge" || section==="newArticle"){
      if(!lead)return
      modal();(section==="knowledge"?library:newArticle).current?.click()
    }else if (["profile","templates","tasks"].includes(section)||section==="task"&&chat||lead&&(["team","categories","stats","aiSettings","create"].includes(section)||["assign","tag"].includes(section)&&chat||Object.hasOwn(pages,section))){
      modal(section)
      if(section==="aiSettings" && typeof prompt==="string")stagePrompt(prompt)
    }
  }
  function focusSearch(){screen('list');drawer(false);setTimeout(()=>find.current?.focus(),50)}

  return <div className={'mx view-'+mobile+(lead?'':' operator')}>
    {menu&&<button className="mx-shade" aria-label="Закрыть меню" onClick={()=>drawer(false)}/>}
    <nav className={'mx-side '+(menu?'opened':'')}>
      <div className="mx-brand"><i>S</i><div>SupportDesk<small>Центр поддержки</small></div></div>
      {nav.filter(([k])=>lead||!['team','categories','stats'].includes(k)).map(([k,Icon,name,n])=><button key={k} className={'mx-nav '+((filter.mine?'mine':'all')===k?'active':'')}
        onClick={()=>k==='all'||k==='mine'?narrow({mine:Number(k==='mine')},true):modal(k)}>
        <Icon/>{name}{n!=null&&<em>{n}</em>}</button>)}
        {lead&&<button className="mx-nav" onClick={()=>{drawer(false);library.current?.click()}}><BookOpen/>База знаний</button>}
      {lead&&<button className="mx-nav" onClick={()=>modal('aiSettings')}><Sparkles/>Настройки ИИ</button>}
      {lead&&overview&&<button className="mx-nav" role="switch" aria-checked={overview.enabled} disabled={busy} onClick={setAI}><Sparkles/>ИИ · Автоответы <em className="aiPill">{overview.enabled?"Вкл":"Выкл"}</em></button>}
      {lead&&<details><summary className="mx-nav">Управление</summary><button className="mx-nav" onClick={()=>modal("securityJournal")}>Журнал безопасности</button>{Object.entries(pages).map(([k,title])=><button className="mx-nav" key={k} onClick={()=>modal(k)}>{title}</button>)}</details>}
      <div className="mx-art"/>
    </nav>
    <main className="mx-main">
      <div className="mx-banner">
        <Button icon={Menu} label="Меню чатов" onClick={()=>drawer(true)}/>
        <div className="mx-hello"><strong>{now<6?'Доброй ночи':now<12?'Доброе утро':now<18?'Добрый день':'Добрый вечер'}, {me.username} 👋</strong>
        {lead?<small>Новых обращений: {stats?.counts.new??'…'} · В работе: {stats?.counts.in_progress??'…'}</small>:<small>Свободные и мои обращения</small>}</div>
        {lead&&<button className="add-agent" onClick={()=>modal('create')}><UserRoundPlus/>Создать менеджера</button>}
        {lead&&<Knowledge request={api} trigger={library} newTrigger={newArticle} copilot={kbTools}/>}
        <Button icon={Search} label="Поиск по обращениям" onClick={focusSearch}/>
        <button className="mx-icon" aria-label="Уведомления" title="Непрочитанные" onClick={()=>narrow({unread:filter.unread?0:1},true)}><Bell/>{!!list?.unread&&<em>{list.unread}</em>}</button>
        <button className="mx-person" onClick={()=>modal('profile')}><Avatar name={me.username}/><span>{me.username}<small>{lead?'Главный менеджер':'Менеджер'}</small></span><ChevronDown/></button>
      </div>
        {lead&&<Metrics stats={stats} act={k=>k==='response'?modal('stats'):narrow({status:k},true)}/>}
      <div className="mx-grid">
        <section className="mx-box mx-inbox">
          <div className="mx-line"><h2>{title} ({count})</h2>
            <Button label="Фильтры" icon={Filter} onClick={()=>modal('filter')}/>
            <Button label={filter.old?'Сначала новые':'Сначала старые'} icon={ArrowDownUp} onClick={()=>narrow({old:1-filter.old})}/>
          </div>
          <div className="mx-tabs">{[['','Все'],['new','Новые'],['in_progress','В работе'],['closed','Закрытые']].map(([key,name])=>
            <button key={key} aria-pressed={filter.status===key} onClick={()=>narrow({status:key})}>{name}{(key===''||key==='new')&&<em>{key?statusCount[key]||0:count}</em>}</button>)}</div>
          <label className="mx-search"><Search/><input ref={find} placeholder="Поиск по обращениям…" type="search" value={query} onChange={e=>search(e.target.value)}/></label>
          {(filter.category||filter.agent||filter.unread||filter.status==='resolved'||!!filter.old)&&<button className="mx-reset" onClick={()=>narrow({},true)}>Сбросить фильтры <X/></button>}
          <div className="mx-list">
            {!list?<p>Загрузка…</p>:!list.count?<p>Нет обращений</p>:list.results.map(t=>
              <button className={'mx-row '+(id===t.id?'chosen':'')} key={t.id} disabled={busy} onClick={()=>!lead&&!t.assigned?claim(t.id):select(t.id)}>
                <Avatar name={t.name}/><div><div className="mx-line"><b>{t.name}</b><Badge value={t.tone} ai={t.toneAI}/><time>{time(t.at)}</time></div>
                <span>{t.last}{t.unread&&<i/>}</span>
                <div className="mx-badges"><em className={t.status}>{states[t.status]}</em><em>{t.category}</em>{t.ai&&<Sparkles/>}</div>{!t.assigned&&!t.ai&&t.status==='new'&&<strong className="mx-take" onClick={lead?e=>{e.stopPropagation();claim(t.id)}:undefined}>Взять в работу</strong>}</div>
              </button>)}
          </div>
          {(list?.next||list?.previous)&&<div className="mx-line mx-pages">
            <Button icon={ChevronLeft} disabled={!list.previous} label="Назад" onClick={()=>narrow({page:filter.page-1})}/>{filter.page}
            <Button icon={ChevronRight} disabled={!list.next} label="Дальше" onClick={()=>narrow({page:filter.page+1})}/>
          </div>}
        </section>

        <section className="mx-box mx-chat">
          {!chat?<div className="mx-empty"><Headphones/><h2>{id?'Загрузка диалога…':'Нет выбранного обращения'}</h2><button onClick={()=>narrow({},true)}>Все обращения</button></div>:<>
            <div className="mx-line mx-head">
              <Button icon={ArrowLeft} label="К списку" onClick={()=>screen('list')}/>
              <Avatar name={chat.owner}/><div className="mx-name"><b>{chat.owner}</b><Badge value={mood?.tone} ai={mood?.toneAI}/><small><i className={chat.online?'live':''}/>{chat.online?'Онлайн':'Не в сети'} · #{id}</small></div>
              <span className="mx-category"><Folder/>{categories.find(c=>c.id===chat.category)?.name}</span>
              {statusPicker}
              {lead&&!closed&&<button className="chatToggle" role="switch" aria-label="ИИ в этом чате" aria-checked={chat.ai} disabled={busy} onClick={ai} title="Автоответы в этом чате"><span className="aiPill">ИИ {chat.ai?"Вкл":"Выкл"}</span></button>}
              <Button icon={Info} label="Информация" onClick={()=>screen('info')}/>
              <Button icon={Ellipsis} label="Ещё" onClick={()=>modal('more')}/>
            </div>
            <div className="mx-feed" role="log" ref={feed} onScroll={e=>{const el=e.target;stick.current=el.scrollHeight-el.scrollTop-el.clientHeight<90}}>
              {(past.id===id?past.more:chat.more)&&<button onClick={more}>Показать предыдущие</button>}
              {!(past.id===id?past.more:chat.more)&&chat.description&&chat.description!==rows[0]?.text&&<p className="mx-original">{chat.description}</p>}
              {rows.map((m,i)=><div key={m.id}>
                {(!i||day(rows[i-1].at)!==day(m.at))&&<center><span>{day(m.at)}</span></center>}
                {m.role==='system'?<center>{m.text}</center>:<div className={'mx-msg '+m.role}>
                  {m.role==='user'&&<Avatar name={chat.owner}/>}
                  <div className="msgBody">{m.role==='ai'&&<b>ИИ-помощник</b>}{m.role==='manager'&&m.sender!==me.username&&<b>{m.sender}</b>}
                  {(!m.voice||m.text!=="Голосовое сообщение")&&<span>{m.text}</span>}
                  {m.voice&&<VoicePlayer id={id} m={m} warn={warn} at={time(m.at)} mine={m.role==="manager"}/>}
                  {m.file&&!m.voice&&<button onClick={()=>download(id,m.id).catch(e=>warn(e.message))}><Paperclip/>{m.file}</button>}
                  <Feedback id={id} m={m} refresh={reload} warn={warn}/>
                  <div className="mx-msgline">
                  {m.role==='user'&&!closed&&<button disabled={busy||Boolean(draft)} onClick={()=>suggest(m.id)}><Sparkles/>ИИ-ответ</button>}
                  {!m.voice&&<time>{time(m.at)} {m.role==='manager'&&(m.read?<CheckCheck/>:<Check/>)}</time>}</div></div>
                </div>}
              </div>)}
            </div>
            <div className="mx-tools">
              <button onClick={()=>modal('templates')}><Bookmark/>Шаблоны</button>
              <button disabled={busy||closed||Boolean(draft)} onClick={()=>suggest()}><Sparkles/>ИИ-ответ</button>
              <button disabled={busy} onClick={()=>change('status',closed?'in_progress':'closed')}><Check/>{closed?'Открыть':'Закрыть'}</button>
        {lead&&<button disabled={busy} onClick={()=>modal('assign')}><Users/>Передать</button>}
            </div>
            {!closed&&toneHint&&<small role="status" className={"draftMeter "+toneHint[0]} title={toneHint[2]+" Предварительно, по словам."}>Тон ответа · {toneHint[1]}</small>}
            {!closed&&warning(draft)&&<small role="status" className="riskDraft">{warning(draft)}</small>}
            {draft.trim().length>=3&&!closed&&<DraftTools key={id} ticket={id} text={draft} apply={v=>write(old=>({...old,[id]:v}))}/>}
            {upload&&<button className="mx-reset" onClick={()=>attach(old=>({...old,[id]:null}))}>{upload.name} <X/></button>}
            {emoji&&<div className="mx-emojis">{['🙂','👍','🙏','✅','❤️','👋','😊','🙌'].map(x=><button key={x} onClick={()=>insert(x)}>{x}</button>)}</div>}
            {!closed&&<form className="mx-compose" onSubmit={send}>
              <input hidden ref={file} type="file" accept=".txt,.pdf,.png,.jpg,.jpeg" onChange={loadFile}/>
              <Button icon={Paperclip} label="Прикрепить файл" onClick={()=>file.current?.click()}/>
              <textarea rows={1} placeholder="Введите сообщение…" aria-label="Сообщение" maxLength={3000} readOnly={busy} value={draft}
                onChange={e=>write({...drafts,[id]:e.target.value})}
                onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing&&matchMedia('(pointer:fine)').matches){e.preventDefault();e.currentTarget.form.requestSubmit()}}} ref={input}/>
              <Button icon={Smile} label="Эмодзи" onClick={()=>showEmoji(!emoji)}/>
              {draft.trim()||upload?<button className="mx-send" disabled={busy||(!draft.trim()&&!upload)} aria-label="Отправить"><Send/></button>
                :<Recorder key={id} id={id} warn={warn} disabled={busy} done={()=>{stick.current=true;reload()}}/>}
            </form>}
          </>}
        </section>
        <div className="mx-info" tabIndex={-1}>
          <section className="mx-box">
            <div className="mx-line"><h2>Информация об обращении</h2><Button label="К диалогу" icon={mobile==='info'?X:Info} onClick={()=>mobile==='info'?screen('chat'):modal('more')}/></div>
            {lead&&chat&&<details><summary>Клиент · история</summary><Control key={id} view="customer" customer={id} jump={key=>{select(key);screen("chat")}}/></details>}
            {chat?<><div className="mx-line mx-client"><Avatar name={chat.owner}/><div><b>{chat.owner}</b><small>{chat.email||'Почта не указана'}</small></div>
              <Button icon={Copy} label="Скопировать почту" disabled={!chat.email} onClick={()=>copy(chat.email)}/></div>
              <label><CircleDot/>Статус{statusPicker}</label>
              <label><Layers/>Категория<select aria-label="Категория" value={chat.category} disabled={busy} onChange={e=>change('category',e.target.value)}>{cats}</select></label>
              <label><UserRound/>Назначено<select aria-label="Назначено" value={chat.assigned||''} disabled={busy||!lead} onChange={e=>change('assigned',e.target.value)}><option value="">Никому</option>{agents}</select></label>
              <label><Calendar/>Создано<span>{stamp(chat.created)}</span></label>
              <label><RefreshCw/>Обновлено<span>{stamp(chat.updated)}</span></label>
              <div className="mx-tags">{chat.tags.map(t=><button key={t} onClick={()=>change('untag',t)}>{t}<X/></button>)}</div>
              <h3><StickyNote/>Заметка для команды</h3>
              <textarea readOnly={busy} aria-label="Внутренняя заметка" placeholder="Внутренняя заметка…" rows={2} value={note} maxLength={2000} onChange={e=>annotate({...notes,[id]:e.target.value})}/>
              <button disabled={busy} onClick={()=>teamDraft('note')}><Sparkles/>ИИ-заметка по вопросу</button>
              {note.trim()&&<button disabled={busy} onClick={()=>change('note',note)}>Сохранить заметку</button>}
              {chat.entries.map(entry=><div className="mx-note" key={entry.id}>
                <small>{entry.author__username||'ИИ-помощник'} · {stamp(entry.created)}</small>
                {entry.task&&<input type="checkbox" aria-label="Задача выполнена" checked={entry.done} disabled={busy} onChange={()=>change('complete',entry.id,!entry.done)}/>}
                {entry.done?<s>{entry.text}</s>:entry.text}</div>)}
            </>:<p>Выберите обращение</p>}
          </section>
          {chat&&<section className="mx-box mx-actions"><h3><Zap/>Быстрые действия</h3><Tone rows={rows}/><Brief key={id} chat={chat} lead={lead} closed={closed} warn={warn}/>
            <button onClick={()=>modal('task')}><ListChecks/>Создать задачу</button>
        {lead&&<button onClick={()=>modal('assign')}><UserRoundPlus/>Переназначить</button>}
        {lead&&<button onClick={()=>library.current?.click()}><BookOpen/>Открыть базу знаний</button>}
            <button onClick={()=>modal('tag')}><Tag/>Добавить тег</button>
          </section>}
        </div>
      </div>
    </main>
      {(lead||me.analytics)&&(assistant?
        <div key="assistant-window" ref={dock} className={"assistantDock"+(panel?" assistantBehindPanel":"")}>
          <AssistantChat back={()=>setAssistant(false)} onOpen={select} onRefresh={reload} onNavigate={assistantNavigate} currentTicket={id} grip={grip}/>
        </div>:
        <div key="assistant-launcher" className={"assistantDock"+(panel?" assistantBehindPanel":"")}>
          <button className="assistantLaunch" aria-label="Открыть ИИ-помощника" onClick={()=>setAssistant(true)}><Sparkles size={17}/> Помощник</button>
        </div>)}
    {panel&&<div className="mx-mask" onClick={e=>{if(e.target===e.currentTarget)modal()}}>
      <section className="mx-box mx-dialog" role="dialog" aria-label={sections[panel]}>
        <div className="mx-line"><h2>{sections[panel]}</h2><Button icon={X} label="Закрыть окно" onClick={()=>modal()}/></div>
        {lead&&panel==="demo"&&<Demo/>}
        {lead&&panel==="tokens"&&<Tokens/>}
        {lead&&panel==="agentlog"&&<AgentLog/>}
        {lead&&panel==="clients"&&<Clients/>}{lead&&panel==="aiquality"&&<Quality/>}{lead&&panel==="lab"&&<Lab/>}{lead&&panel==="studio"&&<Studio/>}
        {lead&&panel!=="demo"&&panel!=="tokens"&&!["agentlog","clients","aiquality","lab","studio"].includes(panel)&&Object.hasOwn(pages,panel)&&<Control key={panel} view={panel} jump={key=>{modal();select(key);screen("chat")}}/>}
        {panel==='aiSettings'&&lead&&overview&&<form onSubmit={e=>{
          e.preventDefault()
          const prompt=e.currentTarget.elements.stylePrompt.value
          run(async()=>{await post('/team/settings/',{prompt});modal()})
        }}><label>Инструкция для ИИ<textarea rows={7} name="stylePrompt" key={assistantPrompt===null?"saved":"draft"} defaultValue={assistantPrompt??overview.prompt??""} maxLength={2000} placeholder="Обращайся на Вы, отвечай короткими шагами."/></label>
        {assistantPrompt!==null&&<p role="status">Черновик Copilot: проверьте текст перед сохранением.</p>}
        <small>Стиль ответов по базе знаний. Правила безопасности, приветствия и передача специалисту остаются неизменными. Не добавляйте персональные данные. Текст отправляется модели Cloudflare.</small>
        <button disabled={busy}>Сохранить</button></form>}
        {lead&&['staffSecurity','securityJournal'].includes(panel)&&<StaffSecurityPanel key={panel} journal={panel==='securityJournal'}/>}
        {panel==='team'&&lead&&<button onClick={()=>modal('staffSecurity')}>Почта сотрудников</button>}
        {panel==='team'&&lead&&<button onClick={()=>modal('create')}><UserRoundPlus/>Создать менеджера</button>}
        {panel==='create'&&lead&&<form onSubmit={createManager}>
          <label>Имя сотрудника<input name="name" maxLength={150} required/></label>
          <label>Логин<input name="username" autoComplete="off" maxLength={150} required/></label>
          <label>Электронная почта<input type="email" name="email" autoComplete="off" maxLength={254} required/></label>
          <label>Пароль<input type="password" name="password" minLength={10} maxLength={128} autoComplete="new-password" placeholder="Не менее 10 символов" required/></label>
          <small>Сотрудник сможет брать обращения, но не создавать менеджеров и не менять настройки ИИ.</small>
          <button disabled={busy}>Создать</button>
        </form>}
        {panel==='team'&&team.map(u=><button key={u.id} onClick={()=>narrow({agent:u.id},true)}><Avatar name={u.name}/>{u.name} · {u.online?'онлайн':'не в сети'} · активных: {u.load}</button>)}
        {panel==='tasks'&&(!tasks.length?<p>Нет открытых задач</p>:tasks.map(t=><button key={t.id} onClick={()=>{select(t.ticket_id);screen('info')}}>#{t.ticket_id} · {t.text}</button>))}
        {panel==='profile'&&<><p>{lead?'Главный менеджер':'Менеджер'} · {me.username}</p>
          {lead&&<button onClick={()=>modal('create')}><UserRoundPlus/>Создать менеджера</button>}
          {lead&&overview&&<button disabled={busy} onClick={setAI}><Sparkles/>{overview.enabled?'Отключить':'Включить'} автоответы ИИ для пользователей</button>}<button onClick={leave}><LogOut/>Выйти</button></>}
        {panel==='more'&&chat&&<>
          <p>#{id} · {chat.title}</p>
          <button onClick={()=>copy(String(id))}><Copy/>Скопировать номер</button>
        {lead&&<button disabled={closed||busy} onClick={ai}><Sparkles/>{chat.ai?'Отключить':'Включить'} автоответы ИИ</button>}
          <button onClick={()=>change('status','resolved')}><Check/>Отметить решённым</button>
          <button onClick={()=>modal('task')}>Создать задачу</button>
        </>}
        {panel==='assign'&&<>{team.map(u=><button key={u.id} disabled={busy} onClick={()=>change('assigned',u.id)}><Avatar name={u.name}/>{agent(u)} · активных: {u.load}</button>)}<button onClick={()=>change('assigned',null)}>Снять назначение</button></>}
        {['task','tag'].includes(panel)&&<form onSubmit={e=>{e.preventDefault();change(panel,e.target.elements.value.value)}}>
          <input readOnly={busy} name="value" autoFocus required placeholder={panel==='task'?'Текст задачи':'Название тега'} maxLength={panel==='task'?2000:35}/>
          {panel==='task'&&<button type="button" disabled={busy} onClick={e=>teamDraft('task',e.currentTarget.form.elements.value)}><Sparkles/>Сформулировать задачу</button>}
          <button disabled={busy}>Добавить</button></form>}
        {panel==='filter'&&<form onSubmit={e=>{e.preventDefault();narrow(Object.fromEntries(new FormData(e.target)))}}>
          <label>Категория<select name="category" defaultValue={filter.category}><option value="">Все</option>{cats}</select></label>
          <label>Ответственный<select name="agent" defaultValue={filter.agent}><option value="">Все</option>{agents}</select></label>
          <label>Статус<select name="status" defaultValue={filter.status}><option value="">Все</option>{Object.entries(states).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
          <button><SlidersHorizontal/>Применить</button>
          <button type="button" onClick={()=>narrow({},true)}>Сбросить</button></form>}
        {['templates','categories'].includes(panel)&&<>
          {!edit?<>{lead&&<button onClick={()=>choose({})}><Plus/>{panel==='templates'?'Новый шаблон':'Новая категория'}</button>}
            {lead&&panel==='templates'&&<button disabled={busy} onClick={sample}><Sparkles/>Сгенерировать шаблон</button>}
            {(panel==='templates'?templates:categories).map(t=><div key={t.id} className="mx-line mx-item">
              <button disabled={!!t.body&&(!chat||closed)} onClick={()=>t.body?insert(t.body):narrow({category:t.id},true)}>
                <b>{t.title||t.name}</b><small>{t.body||('Обращений: '+t.total)}</small></button>
              {lead&&<><Button icon={Pencil} label="Изменить" onClick={()=>choose(t)}/><Button icon={Trash2} label="Удалить" onClick={()=>remove(t)}/></>}
            </div>)}</>:<form onSubmit={catalog}>
              {panel==='templates'?<><input placeholder="Название шаблона" name="title" required maxLength={100} defaultValue={edit.title}/>
              <textarea readOnly={busy} rows={6} name="body" required placeholder="Текст ответа" maxLength={3000} defaultValue={edit.body}/>
              <button type="button" disabled={busy} onClick={e=>templateDraft(e.currentTarget.form)}><Sparkles/>Сгенерировать шаблон</button>
              <small>По нажатию текст или тема отправится модели Cloudflare. Проверьте результат.</small></>:<input name="name" placeholder="Название категории" required defaultValue={edit.name} maxLength={100}/>}
              <button disabled={busy}>Сохранить</button><button type="button" onClick={()=>choose(null)}>Отмена</button>
            </form>}
        </>}
        {panel==='stats'&&stats&&<>
          <p>За 7 дней · Самарканд</p>
          <div className="pulse"><strong>Создано · {stats.new.reduce((a,b)=>a+b,0)}</strong>　<b>Решено · {stats.resolved.reduce((a,b)=>a+b,0)}</b>
          <div>{stats.days.map((d,i)=><section key={d}>
            {[stats.new[i],stats.resolved[i]].map((v,j)=><i key={j} style={{height:(v*100/Math.max(1,...stats.new,...stats.resolved))+'px'}}><span>{v}</span></i>)}
            <small>{day(d).split(' ')[0]}</small></section>)}</div></div>
          <table><thead><tr><th>Дата</th><th>Создано</th><th>Решено</th><th>Ответ</th></tr></thead>
          <tbody>{stats.days.map((d,i)=><tr key={d}><td>{day(d)}</td><td>{stats.new[i]}</td><td>{stats.resolved[i]}</td><td>{duration(stats.response[i])}</td></tr>)}</tbody></table>
          <small>Ответ — среднее время от создания обращения до первого ответа менеджера, без реплик ИИ. Прочерк означает отсутствие данных.</small>
          {categories.map(c=><button key={c.id} onClick={()=>narrow({category:c.id},true)}>{c.name} · {c.total}</button>)}
        </>}
      </section>
    </div>}
    {writing&&<span className="mx-toast" role="status">ИИ готовит {writing}…</span>}
    {!writing&&(error||notice)&&<button role="alert" className="mx-toast" onClick={()=>{warn('');tell('')}}>{error||notice}<X/></button>}
  </div>
}
