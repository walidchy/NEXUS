import '@/styles/app.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { Overlay, Ring } from './overlay/Overlay'

const page = new URLSearchParams(location.search)
const small = page.has('ring') ? <Ring /> : page.has('overlay') ? <Overlay /> : null
// Of a small window only what it draws is seen, from its first picture on.
document.documentElement.classList.toggle('clear', small !== null)
createRoot(document.getElementById('root')!).render(<StrictMode>{small ?? <App />}</StrictMode>)
