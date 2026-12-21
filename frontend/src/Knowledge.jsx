import { useState, useRef, useEffect } from 'react'
import './knowledge.css'

const empty = { title: '', body: '', published: false }

export default function Knowledge({ request }) {
  const modal = useRef(null)
  const version = useRef(0)
  const [list, setList] = useState({ results: [], count: 0 })
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [article, setArticle] = useState(null)
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [question, setQuestion] = useState('')
  const [matches, setMatches] = useState(null)
  const [dirty, setDirty] = useState(false)
  const dialogTitle = article ? (article.id ? 'Изменить статью' : 'Новая статья') : 'База знаний'

  useEffect(() => () => { version.current++ }, [])

  async function load(next = 1, query = search) {
    const id = ++version.current
    setBusy(true)
    try {
      const data = await request('/knowledge/?search=' + encodeURIComponent(query) + '&page=' + next)
      if (id === version.current) {
        setList(data)
        setPage(next)
      }
    } catch (err) {
      setNotice(err.message)
    } finally {
      setBusy(false)
    }
  }

  function edit(item) {
    setArticle(item)
    setDirty(false)
    setNotice('')
    setMatches(null)
  }

  function back() {
    if (busy || (dirty && !window.confirm('Закрыть без сохранения?'))) return
    if (article) edit(null)
    else modal.current.close()
  }

  async function save(remove = false) {
    if (remove && !window.confirm('Удалить статью «' + article.title + '»?')) return
    setBusy(true)
    setNotice('')
    try {
      const { id, title, body, published } = article
      await request(id ? '/knowledge/' + id + '/' : '/knowledge/', {
        method: remove ? 'DELETE' : id ? 'PUT' : 'POST',
        body: remove ? undefined : JSON.stringify({ title, body, published }),
      })
      edit(null)
      setSearch('')
      setNotice(remove ? 'Статья удалена' : published ? 'Статья опубликована' : 'Черновик сохранён')
      await load(1, '')
    } catch (err) {
      setNotice(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function preview(e) {
    e.preventDefault()
    setBusy(true)
    setNotice('')
    setMatches(null)
    try {
      setMatches(await request('/knowledge/preview/', {
        method: 'POST', body: JSON.stringify({ question }),
      }))
    } catch (err) {
      setNotice(err.message)
    } finally {
      setBusy(false)
    }
  }

  function change(fields) {
    setArticle({ ...article, ...fields })
    setDirty(true)
  }

  return <>
    <button className="kb-open" onClick={() => {
      edit(null)
      setSearch('')
      setQuestion('')
      modal.current.showModal()
      load(1, '')
    }}>База знаний</button>
    <dialog ref={modal} className="kb" aria-labelledby="kb-title"
      onCancel={e => { e.preventDefault(); back() }}>
      <header>
        <h2 id="kb-title">{dialogTitle}</h2>
        <button disabled={busy} onClick={back}>{article ? 'Назад' : 'Закрыть'}</button>
      </header>
      {notice && <p role="status">{notice}</p>}
      {article ? <form onSubmit={e => { e.preventDefault(); save() }}>
        <label>Заголовок
          <input required maxLength={180} placeholder="Как вернуть товар" value={article.title}
            onChange={e => change({ title: e.target.value })}/>
        </label>
        <label>Текст статьи
          <textarea required rows={10} maxLength={30000} value={article.body}
            placeholder="Опишите правила и шаги. Разделяйте темы пустой строкой."
            onChange={e => change({ body: e.target.value })}/>
        </label>
        <label className="kb-line"><input type="checkbox" checked={article.published}
          onChange={e => change({ published: e.target.checked })}/>Опубликовать для ИИ</label>
        <p>Фрагменты опубликованных статей могут передаваться модели Cloudflare и попадать в ответы клиентам. Не добавляйте секреты и персональные данные.</p>
        <div className="kb-line">
          <button className="primary" disabled={busy}>{article.published ? 'Сохранить и опубликовать' : 'Сохранить черновик'}</button>
          {article.id && <button type="button" className="danger" disabled={busy} onClick={() => save(true)}>Удалить</button>}
        </div>
      </form> : <>
        <p>ИИ использует только опубликованные статьи в обращениях, где включён помощник.</p>
        <details>
          <summary>Проверить поиск для ИИ</summary>
          <form className="kb-line" onSubmit={preview}>
            <input required placeholder="Введите вопрос клиента" aria-label="Вопрос клиента"
              value={question} maxLength={1500} onChange={e => { setQuestion(e.target.value); setMatches(null) }}/>
            <button disabled={busy}>Проверить</button>
          </form>
          {matches?.length === 0 && <p>Подходящих фрагментов нет.</p>}
          {matches?.map((m,i) => <p key={i}><b>{m.title}</b><br/>{m.text}</p>)}
        </details>
        <form className="kb-line" onSubmit={e => { e.preventDefault(); setNotice(''); load() }}>
          <input type="search" placeholder="Поиск по статьям" aria-label="Поиск по статьям" value={search} onChange={e => setSearch(e.target.value)}/>
          <button disabled={busy}>Найти</button>
        </form>
        <div className="kb-line"><b>Статьи · {list.count}</b>
          <button className="primary" disabled={busy} onClick={() => edit(empty)}>+ Новая статья</button>
        </div>
        {busy ? <p>Загрузка…</p> : list.results.map(item =>
          <button key={item.id} className="kb-row" onClick={() => edit(item)}>
            <span>{item.title}</span><small>{item.published ? 'Для ИИ' : 'Черновик'}</small>
          </button>)}
        {(list.previous || list.next) && <div className="kb-line">
          <button disabled={!list.previous || busy} onClick={() => load(page - 1)}>← Назад</button>
          <span>{page}</span>
          <button disabled={!list.next || busy} onClick={() => load(page + 1)}>Далее →</button>
        </div>}
      </>}
    </dialog>
  </>
}
