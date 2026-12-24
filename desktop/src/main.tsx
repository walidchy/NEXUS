import '@/styles/app.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { Overlay, Ring } from './overlay/Overlay'

const page = new URLSearchParams(location.search)
createRoot(document.getElementById('root')!).render(<StrictMode>{page.has('ring') ? <Ring /> : page.has('overlay') ? <Overlay /> : <App />}</StrictMode>)
