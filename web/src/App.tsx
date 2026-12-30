import { useEffect, useRef, useState } from 'react'
import { getMe, logout, type Me } from './api.ts'
import Chat from './components/Chat.tsx'

// Our own words for each code the server can send back in ?login=CODE.
// A Map, so that a code like "toString" finds nothing.
const PROBLEMS = new Map([
  ['expired', 'That login attempt expired. Please try again.'],
  ['cancelled', 'You cancelled the login.'],
  ['failed', 'GitHub did not confirm the login. Please try again.'],
  ['not-allowed', "Your GitHub account isn't on the list for this course."],
])

export default function App() {
  const [me, setMe] = useState<Me | null>(null) // null: still asking
  const [logoutFailed, setLogoutFailed] = useState(false)
  const request = useRef<Promise<Me>>(null)

  useEffect(() => {
    // StrictMode runs effects twice in development; the ref keeps it to one request
    request.current ??= getMe()
    request.current.then(setMe)
  }, [])

  async function logOut() {
    try {
      await logout()
      setLogoutFailed(false)
      setMe({ kind: 'out' })
    } catch {
      setLogoutFailed(true) // still logged in, so don't pretend otherwise
    }
  }

  if (me === null) return null

  if (me.kind === 'unreachable') {
    return (
      <main className="welcome">
        <h1>CourseMate</h1>
        <p role="alert">Can't reach the server. Is it running? Reload to try again.</p>
      </main>
    )
  }

  if (me.kind === 'out') {
    const problem = PROBLEMS.get(new URLSearchParams(window.location.search).get('login') ?? '')
    return (
      <main className="welcome">
        <h1>CourseMate</h1>
        {problem && (
          <p className="error" role="alert">
            {problem}
          </p>
        )}
        {/* a real link, not fetch: the whole browser has to go to github.com */}
        <a href="/auth/login">Log in with GitHub</a>
      </main>
    )
  }

  return (
    <div className="app">
      {me.login && (
        <header className="account">
          {logoutFailed && (
            <p className="error" role="alert">
              Could not log out.
            </p>
          )}
          <span>{me.user}</span>
          <button type="button" onClick={logOut}>
            Log out
          </button>
        </header>
      )}
      <Chat />
    </div>
  )
}
