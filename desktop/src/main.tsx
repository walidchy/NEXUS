import '@/styles/app.css'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { Overlay } from './overlay/Overlay'

const overlay = new URLSearchParams(location.search).has('overlay')
createRoot(document.getElementById('root')!).render(<StrictMode>{overlay ? <Overlay /> : <App />}</StrictMode>)
