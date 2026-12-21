import Knowledge from './Knowledge'
import { useEffect, useState, useRef } from 'react'
import './App.css'

const API = '/api'

function App() {

    const [theme, setTheme] = useState(
    () => localStorage.getItem('supportdesk-theme') || 'dark'
  )

  useEffect(() => {
    localStorage.setItem('supportdesk-theme', theme)
  }, [theme])
  const [mode, setMode] = useState('user')
  const [authMode, setAuthMode] = useState('login')
  const [challenge, setChallenge] = useState('')
  const [code, setCode] = useState('')
  const [repeat, setRepeat] = useState('')

  function resetCode() {
    setChallenge('')
    setCode('')
    setRepeat('')
  }

  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')

  const [access, setAccess] = useState(
    localStorage.getItem('access') || ''
  )

  const [tickets, setTickets] = useState([])
  const [categories, setCategories] = useState([])

  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [category, setCategory] = useState('')

  const [selectedTicket, setSelectedTicket] = useState(null)
  const [comments, setComments] = useState([])
  const [commentText, setCommentText] = useState('')
  const [commentsLoading, setCommentsLoading] = useState(false)
  const messagesEndRef = useRef(null)
  useEffect(() => {
  messagesEndRef.current?.scrollIntoView({
    behavior: 'smooth',
    block: 'end'
  })
}, [comments.length, selectedTicket?.id])
 

  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [loading, setLoading] = useState(false)

  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState('all')
  const [showCreateForm, setShowCreateForm] = useState(false)

  const isManager = mode === 'manager'

  // ВОССТАНОВЛЕНИЕ ПРОФИЛЯ ПО JWT
    // ВОССТАНОВЛЕНИЕ ПРОФИЛЯ ПО JWT
useEffect(() => {
    if (!access) {
        setUsername('');
        setMode('user');
        return;
    }

    let cancelled = false;

    async function restoreProfile() {
        try {
            const profile = await request('/me/');

            if (cancelled) return;

            setUsername(profile.username || '');
            setMode(profile.role === 'manager' ? 'manager' : 'user');
        } catch (error) {
            if (!cancelled) {
                console.error('Ошибка восстановления профиля:', error);
            }
        }
    }

    restoreProfile();

    return () => {
        cancelled = true;
    };
}, [access]);
  // API REQUEST

  async function request(url, options = {}) {
    const makeRequest = (token) => {
      return fetch(`${API}${url}`, {
        ...options,
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
          ...(options.headers || {}),
        },
      })
    }

    const publicAuth = url === '/register/' || url === '/token/'
    const currentAccess = publicAuth ? null : localStorage.getItem('access')

    let response = await makeRequest(currentAccess)

    if (
      response.status === 401 &&
      url !== '/token/refresh/' &&
      !publicAuth
    ) {
      const refresh = localStorage.getItem('refresh')

      if (!refresh) {
        logout()
        throw new Error('Сессия истекла. Войдите снова.')
      }

      const refreshResponse = await fetch(`${API}/token/refresh/`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ refresh }),
      })

      const refreshData = await refreshResponse.json().catch(() => ({}))

      if (!refreshResponse.ok) {
        logout()
        throw new Error('Сессия истекла. Войдите снова.')
      }

      const newAccess = refreshData.access

      if (localStorage.getItem('refresh') !== refresh) throw new Error('Сессия изменилась.')
      response = await makeRequest(newAccess)
      if (response.status === 401) {
        logout()
        throw new Error('Войдите заново, чтобы подтвердить доступ.')
      }
      if (localStorage.getItem('refresh') !== refresh) throw new Error('Сессия изменилась.')
      localStorage.setItem('access', newAccess)
      setAccess(newAccess)

      if (refreshData.refresh) {
        localStorage.setItem('refresh', refreshData.refresh)
      }
    }

    const data = await response.json().catch(() => ({}))

    if (!response.ok) {
      throw new Error(
        data.detail ||
        Object.values(data).flat().join(' ') ||
        'Ошибка запроса'
      )
    }

    return data
  }

  // LOAD DATA

  async function loadTickets() {
    try {
      const data = await request('/tickets/')
      setTickets(data.results || data)
    } catch (err) {
      setError(err.message)
    }
  }

  async function loadCategories() {
  try {
    const data = await request('/categories/')
    const list = data.results || data



    setCategories(list)

    if (list.length) {
      setCategory(String(list[0].id))
    } else {
      setError('В базе данных пока нет категорий обращений.')
    }
  } catch (err) {
    console.error('Ошибка загрузки категорий:', err)
    setError(`Не удалось загрузить категории: ${err.message}`)
  }
}

  useEffect(() => {
    if (!access) return

    loadTickets()
    loadCategories()
    const timer = setInterval(loadTickets, 3000)
    return () => clearInterval(timer)
  }, [access])

  // AUTHORIZATION

  async function handleAuth(event) {
    event.preventDefault()
    if (loading) return

    setError('')
    setMessage('')
    setLoading(true)
    let registered = false

    try {
      let login = username.trim()
      if (authMode === 'register') {
        const account = await request('/register/', {
          method: 'POST',
          body: JSON.stringify({ username: login, email, password }),
        })
        registered = true
        login = account.username || login
        setUsername(login)
      }

      const data = await request('/token/', {
        method: 'POST',
        body: JSON.stringify({
          username: login, password,
          ...(challenge && { manager_code: code }),
          ...(challenge === 'setup' && { confirm_code: repeat }),
        }),
      })
      if (data.challenge) {
        setChallenge(data.challenge)
        return
      }
      resetCode()
      if (!data.access || !data.refresh) {
        throw new Error('Не удалось начать сессию.')
      }

      localStorage.setItem('refresh', data.refresh)
      localStorage.setItem('access', data.access)
      setPassword('')
      setMode(data.role === 'manager' ? 'manager' : 'user')
      setAccess(data.access)
    } catch (err) {
      if (registered) {
        setAuthMode('login')
        setError('Аккаунт создан, но автоматический вход не удался. Повторите вход.')
      } else {
        setError(err.message)
      }
    } finally {
      setLoading(false)
    }
  }

  // CREATE TICKET

  async function createTicket(event) {
    event.preventDefault()
    setError('')





    try {
      await request('/tickets/', {
        method: 'POST',
        body: JSON.stringify({
          title,
          description,
          category: Number(category),
        }),
      })

      setTitle('')
      setDescription('')
      setShowCreateForm(false)

      await loadTickets()

      setMessage('Заявка создана')
    } catch (err) {
      setError(err.message)
    }
  }

  // CHANGE TICKET STATUS

  async function changeStatus(ticket, status) {
    setError('')

    try {
      await request(`/tickets/${ticket.id}/`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      })

      await loadTickets()

      if (selectedTicket?.id === ticket.id) {
        setSelectedTicket({
          ...selectedTicket,
          status,
        })
      }
    } catch (err) {
      setError(err.message)
    }
  }

  async function toggleAI(ticket) {
  const newValue = !ticket.ai_enabled

  try {
    const updatedTicket = await request(`/tickets/${ticket.id}/`, {
      method: 'PATCH',
      body: JSON.stringify({ ai_enabled: newValue }),
    })

    setSelectedTicket(updatedTicket)

    setTickets(prev =>
      prev.map(item =>
        item.id === updatedTicket.id ? updatedTicket : item
      )
    )
  } catch (err) {
    setError(err.message)
  }
}

  // COMMENTS

  async function loadComments(ticket, silent = false) {
    if (!silent) setCommentsLoading(true)
    setError('')

    try {
      const data = await request(
        `/tickets/${ticket.id}/comments/`
      )

      const newComments = data.results || data


      setComments(prev => {
        if (JSON.stringify(prev) === JSON.stringify(newComments)) {
          return prev
        }

        return newComments
      })
          } catch (err) {
            setError(err.message)
          } finally {
          if (!silent) setCommentsLoading(false)
          }
          }
        

  useEffect(() => {
    if (!access || !selectedTicket) return

    const timer = setInterval(() => {
      loadComments(selectedTicket, true)
    }, 1500)

    return () => clearInterval(timer)
  }, [access, selectedTicket])

  async function openTicket(ticket) {
    setSelectedTicket(ticket)
    setComments([])
    setCommentText('')
    setError('')

    if (isManager && ticket.status === 'new') {
        try {
            const updatedTicket = await request(`/tickets/${ticket.id}/`, {
                method: 'PATCH',
                body: JSON.stringify({
                    status: 'in_progress'
                })
            })

            setSelectedTicket(updatedTicket)
            await loadTickets()
            await loadComments(updatedTicket)
            return

        } catch (error) {
            setError(error.message)
            return
        }
    }

    await loadComments(ticket)
}

async function closeTicket() {
  if (!selectedTicket || selectedTicket.status === 'closed') {
    return
  }

  try {
    const response = await fetch(`${API}/tickets/${selectedTicket.id}/`, {
      method: 'PATCH',
      headers: {
        Authorization: `Bearer ${localStorage.getItem('access')}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ status: 'closed' }),
    })

    if (!response.ok) {
      throw new Error('Не удалось закрыть обращение')
    }

    const updatedTicket = await response.json()

    setSelectedTicket(updatedTicket)
    await loadTickets()
    await loadComments(updatedTicket)
  } catch (err) {
    setError(err.message)
  }
}

  async function sendComment(event) {
    event.preventDefault()

    if (selectedTicket?.status === 'closed') {
      setError('Обращение закрыто. Отправка сообщений недоступна.')
        return
    }

    if (!selectedTicket || !commentText.trim()) {
      return
    }

    setError('')

    try {
      await request(
        `/tickets/${selectedTicket.id}/comments/`,
        {
          method: 'POST',
          body: JSON.stringify({
            text: commentText.trim(),
          }),
        }
      )

      setCommentText('')

      await loadComments(selectedTicket)
      await loadTickets()
    } catch (err) {
      setError(err.message)
    }
  }

  // LOGOUT

  function logout() {
    localStorage.removeItem('access')
    localStorage.removeItem('refresh')
    

    resetCode()
    setAccess('')
    setAuthMode('login')
    setMessage('')
    setError('')
    setTickets([])
    setUsername('')
    setMode('user')
    setSelectedTicket(null)
    setComments([])
    setCommentText('')
  }

  // HELPERS

  function getStatusLabel(status) {
    const statuses = {
    new: 'Не просмотрено',
    in_progress: 'В работе',
    resolved: 'Решена',
    closed: 'Закрыто',
}

    return statuses[status] || status
  }

  const filteredTickets = tickets.filter(ticket => {
    const query = search.toLowerCase()

    const matchesSearch =
        String(ticket.id).includes(query) ||
        ticket.title?.toLowerCase().includes(query) ||
        ticket.description?.toLowerCase().includes(query)

    const matchesStatus =
        statusFilter === 'all' || ticket.status === statusFilter

    return matchesSearch && matchesStatus
})

  const selectedTicketFromList = selectedTicket
    ? tickets.find(ticket => ticket.id === selectedTicket.id) || selectedTicket
    : null

  // LOGIN SCREEN

  if (!access) {
    return (
      <main className="auth-page">
        <section className="auth-card">

          <div className="auth-brand">
            <div className="auth-brand-icon">S</div>

            <div>
              <h1>
                Support<span>Desk</span>
              </h1>
              <p>HELP CENTER</p>
            </div>
          </div>

          <div className="auth-heading">
            <span className="welcome-label">
              SUPPORT SYSTEM
            </span>

            <h2>{challenge ? 'Код менеджера' : authMode === 'login' ? 'Вход' : 'Регистрация'}</h2>
            <p>{challenge ? username : 'Система обработки обращений'}</p>
          </div>

          <form className="auth-form" onSubmit={handleAuth}>
            {challenge ? <>
              <p className="code-help">{challenge === 'setup'
                ? 'Создайте личный код из 8 цифр. Он понадобится при каждом входе. Сохраните его в надёжном месте.'
                : 'Введите личный код из 8 цифр.'}</p>
              <label>{challenge === 'setup' ? 'Новый код' : 'Код'}
                <input type="password" inputMode="numeric" pattern="[0-9]{8}" maxLength={8}
                  autoComplete="off" value={code} onChange={e => setCode(e.target.value)} required/>
              </label>
              {challenge === 'setup' && <label>Повторите код
                <input type="password" inputMode="numeric" pattern="[0-9]{8}" maxLength={8}
                  autoComplete="off" value={repeat} onChange={e => setRepeat(e.target.value)} required/>
              </label>}
            </> : <>
              <label>Имя пользователя
                <input autoComplete="username" value={username} onChange={e => setUsername(e.target.value)}
                  placeholder="Введите логин" required/>
              </label>
              {authMode === 'register' && <label>Email
                <input type="email" autoComplete="email" value={email} onChange={e => setEmail(e.target.value)}
                  placeholder="name@example.com" required/>
              </label>}
              <label>Пароль
                <input type="password" autoComplete={authMode === 'register' ? 'new-password' : 'current-password'}
                  value={password} onChange={e => setPassword(e.target.value)} placeholder="Введите пароль"
                  minLength={authMode === 'register' ? 8 : undefined} required/>
              </label>
            </>}

            {error && (
              <p className="auth-error">{error}</p>
            )}

            {message && (
              <p className="auth-message">{message}</p>
            )}

            <button
              className="submit-button"
              disabled={loading}
            >
              {loading
                ? 'Подождите...'
                : authMode === 'register'
                  ? 'Создать аккаунт и войти →'
                  : 'Войти →'}
            </button>
          </form>
            
          <div className="auth-bottom-switch">
            {!challenge && (authMode === 'login' ? 'Нет аккаунта?' : 'Уже есть аккаунт?')}
            <button type="button" disabled={loading} onClick={() => {
              if (challenge) resetCode()
              else setAuthMode(authMode === 'login' ? 'register' : 'login')
              setPassword('')
              setError('')
              setMessage('')
            }}>
              {challenge ? 'Назад к входу' : authMode === 'login' ? 'Зарегистрироваться' : 'Войти'}
            </button>
          </div>
          <div className="auth-footer">
            <span className="secure-dot" />
            Доступ защищён авторизацией
          </div>
        </section>

        <div className="page-footer">
          © 2026 SupportDesk
        </div>
      </main>
    )
  }
  // MAIN WORKSPACE

  return (
    <main className={`workspace ${isManager ? 'manager-workspace' : 'user-workspace'} theme-${theme}`}>

      {/* HEADER */}

      <header className="workspace-header">

        <div className="workspace-brand">
          <div className="workspace-logo">S</div>

          <div>
            <h1>
              Support<span>Desk</span>
            </h1>

            <p>
              {isManager
                ? 'Панель менеджера'
                : 'Центр поддержки'}
            </p>
          </div>
        </div>

        <div className="header-right">
          {isManager && <Knowledge request={request} />}
          <div className="account-info">
            <div className="account-avatar">
              {username ? username.charAt(0).toUpperCase() : 'U'}
            </div>

            <div>
              <strong>{username || 'Пользователь'}</strong>
              <span>{isManager ? 'Менеджер' : 'Пользователь'}</span>
            </div>
          </div>
          
          <button
            type="button"
            className="theme-toggle"
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          >
            {theme === 'dark' ? '☀️ ' : '🌙 '}
          </button>

          <button
            className="logout-button"
            onClick={logout}
          >
            Выйти
          </button>
        </div>

      </header>

      {/* NOTIFICATIONS */}

      {(error || message) && (
        <div className={`workspace-notice ${error ? 'error' : ''}`}>
          <span>{error || message}</span>

          <button
            onClick={() => {
              setError('')
              setMessage('')
            }}
          >
            ×
          </button>
        </div>
      )}

      {/* THREE COLUMN LAYOUT */}

      <div className="workspace-layout">

        {/* LEFT SIDEBAR */}

        <aside className="tickets-sidebar">

          <div className="sidebar-heading">
            <div>
              <span className="section-eyebrow">
                WORKSPACE
              </span>

              <h2>Обращения</h2>
            </div>

            <span className="ticket-count">
              {tickets.length}
            </span>
          </div>

          {!isManager && (
            <button
              className="new-ticket-button"
              onClick={() => setShowCreateForm(!showCreateForm)}
            >
              <span>＋</span>
              Новое обращение
            </button>
          )}

          {!isManager && showCreateForm && (
            <form
              className="create-ticket-panel"
              onSubmit={createTicket}
            >
              <h3>Новое обращение</h3>

              <input
                value={title}
                onChange={e => setTitle(e.target.value)}
                placeholder="Тема обращения"
                required
              />

              <textarea
                value={description}
                onChange={e => setDescription(e.target.value)}
                placeholder="Опишите проблему"
                required
                rows={4}
              />

              <select
                value={category}
                onChange={e => setCategory(e.target.value)}
                required
              >
                <option value="">Выберите тему обращения</option>

                {categories.map(item => (
                  <option key={item.id} value={item.id}>
                    {item.name}
                  </option>
                ))}
              </select>

              <button
                className="submit-button"
                disabled={!categories.length}
              >
                Создать заявку
              </button>
            </form>
          )}

          <div className="ticket-search">
            <span>⌕</span>

            <input
              value={search}
              onChange={e => setSearch(e.target.value)}
              placeholder="Поиск обращений..."
            />
          </div>

          <div className="tickets-list-heading">
    <span>ОБРАЩЕНИЯ</span>

    <select
        value={statusFilter}
        onChange={(e) => setStatusFilter(e.target.value)}
        className="status-filter"
    >
        <option value="all">Все обращения</option>
        <option value="new">Не просмотрено</option>
        <option value="in_progress">В работе</option>
        <option value="resolved">Решённые</option>
        <option value="closed">Закрытые</option>
    </select>

    <button onClick={loadTickets}>
        ↻
    </button>
</div>

          <div className="tickets-list">

            {filteredTickets.length === 0 ? (
              <div className="sidebar-empty">
                <span>◇</span>
                <p>Обращений пока нет</p>
              </div>
            ) : (
              filteredTickets.map(ticket => (
                <button
                  type="button"
                  key={ticket.id}
                  className={`ticket-list-item ${
                    selectedTicket?.id === ticket.id ? 'selected' : ''
                  }`}
                  onClick={() => openTicket(ticket)}
                >
                  <div className="ticket-item-top">
                    <span className="ticket-id">
                      #{ticket.id}
                    </span>

                    <span className={`status-dot ${ticket.status}`} />
                  </div>

                  <strong>{ticket.title}</strong>

                  <p>
                    {ticket.description?.slice(0, 75)}
                    {ticket.description?.length > 75 ? '…' : ''}
                  </p>

                  <div className="ticket-item-bottom">
                    <span className={`status-label ${ticket.status}`}>
                      {getStatusLabel(ticket.status)}
                    </span>
                  </div>
                </button>
              ))
            )}

          </div>

          <div className="sidebar-footer">
            <span className="secure-dot" />
            SupportDesk Workspace
          </div>

        </aside>

        {/* CENTER CHAT */}

        <section className="chat-workspace">

          {!selectedTicket ? (
            <div className="chat-empty-state">

              <div className="empty-icon">
                <span>✉</span>
              </div>

              <span className="section-eyebrow">
                SUPPORT CENTER
              </span>

              <h2>Выберите обращение</h2>

              <p>
                Выберите заявку из списка слева,
                чтобы открыть переписку.
              </p>

            </div>
          ) : (
            <>
              <div className="conversation-header">

                <div className="conversation-title">
                  <span className="section-eyebrow">
                    CONVERSATION · #{selectedTicket.id}
                  </span>

                  <h2>{selectedTicket.title}</h2>

                  <div className="conversation-subtitle">
                    <span className={`status-dot ${selectedTicket.status}`} />
                    {getStatusLabel(selectedTicket.status)}
                  </div>
                </div>

                {isManager && selectedTicket.status !== 'closed' && (
                  <button
                    className="close-conversation"
                    onClick={closeTicket}
                  >
                    Закрыть обращение
                    
                  </button>
              )}

              </div>

              <div className="conversation-messages">

                <div className="conversation-date">
                  <span>История переписки</span>
                </div>

                {commentsLoading && comments.length === 0 ? (
                  <div className="messages-loading">
                    Загрузка сообщений...
                  </div>
                ) : comments.length === 0 ? (
                  <div className="messages-empty">
                    <div>✉</div>
                    <p>Сообщений пока нет</p>
                    <span>Начните переписку, отправив сообщение.</span>
                  </div>
                ) : (
                  comments.map(comment => (
                    <article
                      className="message-row"
                      key={comment.id}
                    >
                      <div className="message-avatar">
                        ?
                      </div>

                      <div className="message-content">
                        <div className="message-meta">
                          <strong>{comment.author_name || 'Пользователь'}</strong>
                          <span>
                            {comment.created_at
                              ? new Date(comment.created_at).toLocaleString(
                                  'ru-RU',
                                  {
                                    day: '2-digit',
                                    month: 'short',
                                    hour: '2-digit',
                                    minute: '2-digit',
                                  }
                                )
                              : ''}
                          </span>
                        </div>

                        <div className="message-bubble">
                          {comment.text}
                        </div>
                      </div>
                    </article>
                  ))
                )}
              
              <div ref={messagesEndRef} />
              </div>

               {selectedTicket.status !== 'closed' && (
                <form 
                className="message-composer"
                onSubmit={sendComment}
              >
                <textarea
                  value={commentText}
                  onChange={e => setCommentText(e.target.value)}
                  placeholder="Напишите сообщение..."
                  rows={2}
                  required
                />

                <div className="composer-bottom">
                  <span>Enter — отправить сообщение</span>

                  <button
                    className="send-message-button"
                    disabled={!commentText.trim()}
                  >
                    Отправить
                    <span>↗</span>
                  </button>
                </div>
              </form>
              )}
             </>
             )}

        </section>

        {/* RIGHT DETAILS PANEL */}

        <aside className="details-sidebar">

          <div className="details-heading">
            <span className="section-eyebrow">
              INFORMATION
            </span>

            <h2>Информация</h2>
          </div>

          {!selectedTicketFromList ? (
            <div className="details-empty">
              <div>◇</div>
              <p>Нет выбранного обращения</p>
              <span>Здесь появится информация о заявке.</span>
            </div>
          ) : (
            <>

              <div className="details-card">

                <span className="details-label">
                  НОМЕР ОБРАЩЕНИЯ
                </span>

                <strong className="details-ticket-number">
                  #{selectedTicketFromList.id}
                </strong>

                <div className="details-divider" />

                <span className="details-label">
                  ТЕМА
                </span>

                <p className="details-value">
                  {selectedTicketFromList.title}
                </p>

                <span className="details-label">
                  ОПИСАНИЕ
                </span>

                <p className="details-description">
                  {selectedTicketFromList.description || 'Описание отсутствует'}
                </p>

                <span className="details-label">
                  СТАТУС
                </span>

                <span className={`details-status ${selectedTicketFromList.status}`}>
                  {getStatusLabel(selectedTicketFromList.status)}
                </span>

              </div>

              {isManager && (
                <>
                <div className="details-card status-control-card">
                  <span className="details-label">
                    УПРАВЛЕНИЕ ЗАЯВКОЙ
                  </span>

                  <h3>Изменить статус</h3>

                  <select
                    value={selectedTicketFromList.status}
                    onChange={e =>
                      changeStatus(
                        selectedTicketFromList,
                        e.target.value
                      )
                    }
                  >
                    <option value="new">Новая</option>
                    <option value="in_progress">В работе</option>
                    <option value="resolved">Решена</option>
                  </select>
                </div>

                 <div className="details-card ai-control-card">
                  <div>
    <span className="details-label">AI ASSISTANT</span>
    <h3>ИИ-помощник</h3>
    <p className="ai-description">
      Автоматические ответы клиентам
    </p>
  </div>

  <button
    type="button"
    className={`ai-toggle ${selectedTicketFromList.ai_enabled ? 'active' : ''}`}
    onClick={() => toggleAI(selectedTicketFromList)}
    role="switch"
    aria-checked={!!selectedTicketFromList.ai_enabled}
  >
    <span />
  </button>
</div>
                </>
              )}

              <div className="manager-card">

                <div className="manager-avatar">
                  S
                </div>

                <div className="manager-info">
                  <span className="details-label">
                    SUPPORT TEAM
                  </span>

                  <strong>Служба поддержки</strong>

                  <span className="manager-status">
                    Статус менеджера не определён
                  </span>
                </div>

              </div>

              <div className="details-help">
                <span>ⓘ</span>

                <p>
                  Все сообщения по обращению
                  сохраняются в истории переписки.
                </p>
              </div>

            </>
          )}

        </aside>

      </div>

      <footer className="workspace-footer">
        <span>© 2026 SupportDesk</span>
        <span>Система обработки обращений</span>
      </footer>

    </main>
  )
}

export default App