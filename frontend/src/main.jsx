import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App.jsx';
import './styles.css';
// Put the one-page app inside the root element from index.html.
createRoot(document.getElementById('root')).render(<StrictMode><App /></StrictMode>);
